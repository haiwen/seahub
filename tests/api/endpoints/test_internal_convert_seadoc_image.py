import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import jwt

from seahub.api2.endpoints import internal_api


class InternalConvertSeadocImageTest(TestCase):
    key = 'test-signing-key-for-image-conversion'
    doc_uuid = '11111111-1111-4111-8111-111111111111'
    source_id = '22222222-2222-4222-8222-222222222222'
    service_url = 'https://seafile.example.test/seafile'
    username = 'member@example.test'
    image_dir = '/images/auto-upload'

    def setUp(self):
        self.view = internal_api.InternalConvertSeadocImage()
        self.api = Mock()
        self.api.get_repo_status.return_value = 0
        self.api.get_file_id_by_path.return_value = 'file-id'
        self.maps = Mock()
        self.maps.objects.get_fileuuidmap_by_uuid.side_effect = {
            self.doc_uuid: SimpleNamespace(repo_id='destination', parent_path='/', filename='out.sdoc', is_dir=False),
            self.source_id: SimpleNamespace(repo_id='source', parent_path='/docs', filename='source.sdoc', is_dir=False),
        }.get
        self.permissions = {('destination', '/out.sdoc', self.username): 'rw'}
        self.api.check_permission_by_path.side_effect = lambda *args: self.permissions.get(args)
        self.enterContext(patch.multiple(internal_api, FileUUIDMap=self.maps, seafile_api=self.api,
                                        SEADOC_PRIVATE_KEY=self.key, SERVICE_URL=self.service_url))
        self.mkdir = self.enterContext(patch.object(internal_api, 'gen_seadoc_image_parent_path',
                                                    return_value='/destination-assets/'))
        self.enterContext(patch.object(internal_api, 'get_file_type_and_ext', return_value=(internal_api.IMAGE, 'png')))

    def call(self, url=None, **overrides):
        claims = dict(is_internal=True, purpose='convert-seadoc-image', file_uuid=self.doc_uuid,
                      username=self.username, exp=int(time.time()) + 60)
        claims.update(overrides)
        token = jwt.encode(claims, self.key, algorithm='HS256')
        url = url or f'{self.service_url}/lib/{self.source_id}/file{self.image_dir}/image.png?raw=1'
        request = SimpleNamespace(headers={'authorization': f'Token {token}'},
                                  data={'image_name_url_map': {'output.png': url}})
        return self.view.post(request, self.doc_uuid)

    def test_missing_user_or_wrong_document_is_rejected(self):
        self.assertEqual(self.call(username='').status_code, 403)
        self.assertEqual(self.call(file_uuid=self.source_id).status_code, 403)
        self.api.copy_file.assert_not_called()

    def test_destination_needs_edit_permission(self):
        self.permissions[('destination', '/out.sdoc', self.username)] = 'r'
        self.assertEqual(self.call().status_code, 403)
        self.mkdir.assert_not_called()

    def test_markdown_image_requires_source_read_permission(self):
        self.assertEqual(self.call().status_code, 200)
        self.api.copy_file.assert_not_called()
        self.permissions[(self.source_id, self.image_dir + '/image.png', self.username)] = 'r'
        self.assertEqual(self.call().status_code, 200)
        self.api.copy_file.assert_called_once_with(
            self.source_id, self.image_dir, '["image.png"]', 'destination',
            '/destination-assets/', '["output.png"]', self.username, 0, synchronous=1)

    def test_seadoc_image_also_requires_access_to_source_document(self):
        url = f'{self.service_url}/api/v2.1/seadoc/download-image/{self.source_id}/image.png'
        self.permissions[('source', f'/images/sdoc/{self.source_id}/image.png', self.username)] = 'r'
        self.call(url)
        self.api.copy_file.assert_not_called()
        self.permissions[('source', '/docs/source.sdoc', self.username)] = 'r'
        self.call(url)
        self.api.copy_file.assert_called_once()

    def test_only_regular_files_in_markdown_asset_directory_are_copied(self):
        self.permissions[(self.source_id, '/another-folder/image.png', self.username)] = 'r'
        self.call(f'{self.service_url}/lib/{self.source_id}/file/another-folder/image.png')
        self.api.copy_file.assert_not_called()

        self.permissions[(self.source_id, self.image_dir + '/image.png', self.username)] = 'r'
        self.api.get_file_id_by_path.return_value = None
        self.call()
        self.api.copy_file.assert_not_called()

    def test_other_origin_goes_to_external_handler(self):
        url = 'https://images.example.test/image.png'
        with patch.object(self.view, '_handle_outer_image') as external:
            self.assertEqual(self.call(url).status_code, 200)
        external.assert_called_once_with('destination', self.doc_uuid, url, 'output.png')
        self.api.copy_file.assert_not_called()
