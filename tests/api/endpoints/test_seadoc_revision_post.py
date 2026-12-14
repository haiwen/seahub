from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.seadoc import apis as endpoint


class SeadocRevisionPostTest(TestCase):
    repo_id = 'library'
    revision_uuid = 'revision'
    origin_uuid = 'original'
    revision_dir = endpoint.SDOC_REVISIONS_DIR.rstrip('/')
    origin_dir = '/team/documents'

    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = SimpleNamespace(username='editor@example.com', is_authenticated=True)
        for view in (endpoint.SeadocStartRevise, endpoint.SeadocPublishRevision):
            self.start_patch(patch.object(view, 'throttle_classes', ()))
        self.start_patch(patch('seahub.utils.repo.is_pro_version', return_value=True))
        self.start_patch(patch('seahub.utils.get_conf_text_ext', return_value=[]))
        for name in ('FileUUIDMap', 'SeadocRevision', 'seafile_api', 'SdocServerAPI',
                     'check_folder_permission', 'get_seadoc_file_uuid'):
            setattr(self, name, self.start_patch(patch.object(endpoint, name)))

        self.repo = SimpleNamespace(is_virtual=False)
        self.origin = SimpleNamespace(uuid=self.origin_uuid, repo_id=self.repo_id,
                                      parent_path=self.origin_dir, filename='original.sdoc')
        self.revision = SimpleNamespace(uuid=self.revision_uuid, repo_id=self.repo_id,
                                        parent_path=self.revision_dir, filename='revision.sdoc')
        self.FileUUIDMap.objects.get_fileuuidmap_by_uuid.side_effect = {
            self.origin_uuid: self.origin, self.revision_uuid: self.revision,
        }.get
        self.SeadocRevision.objects.get_by_doc_uuid.return_value = SimpleNamespace(
            repo_id=self.repo_id, origin_doc_uuid=self.origin_uuid, is_published=False,
            to_dict=lambda: {'published': True})
        self.seafile_api.get_repo.return_value = self.repo
        self.seafile_api.get_dir_id_by_path.side_effect = (
            lambda repo_id, path: 'directory' if path in self.existing_dirs else None)
        self.existing_dirs = {'/', '/_Internal', self.revision_dir, self.origin_dir}
        self.permissions = {}
        self.check_folder_permission.side_effect = (
            lambda request, repo_id, path: self.permissions.get(path, 'rw'))

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def post(self, view, data, **kwargs):
        request = self.factory.post('/revision/', data, format='json')
        force_authenticate(request, user=self.user)
        return view.as_view()(request, **kwargs)

    def start_revision(self, path='/team/documents/original.sdoc'):
        return self.post(endpoint.SeadocStartRevise, {'repo_id': self.repo_id, 'p': path})

    def publish(self):
        return self.post(endpoint.SeadocPublishRevision, {}, file_uuid=self.revision_uuid)

    def assert_no_revision_writes(self):
        self.seafile_api.mkdir_with_parents.assert_not_called()
        self.seafile_api.copy_file.assert_not_called()
        self.seafile_api.move_file.assert_not_called()
        self.SeadocRevision.objects.add.assert_not_called()
        self.SeadocRevision.objects.publish.assert_not_called()
        self.SdocServerAPI.assert_not_called()

    def test_start_requires_edit_on_original_directory(self):
        self.permissions[self.origin_dir] = 'r'
        self.assertEqual(self.start_revision().status_code, 403)
        self.assert_no_revision_writes()

    def test_publish_requires_edit_on_original_directory(self):
        self.permissions[self.origin_dir] = 'r'
        self.assertEqual(self.publish().status_code, 403)
        self.assert_no_revision_writes()

    def test_publish_requires_root_edit_when_destination_falls_back_to_root(self):
        self.existing_dirs.remove(self.origin_dir)
        self.permissions['/'] = 'r'
        self.assertEqual(self.publish().status_code, 403)
        self.assert_no_revision_writes()

    def test_publish_uses_virtual_library_relative_destination(self):
        self.repo = self.seafile_api.get_repo.return_value = SimpleNamespace(
            is_virtual=True, origin_repo_id='origin-library', origin_path='/shared')
        self.origin.repo_id = self.repo.origin_repo_id
        self.origin.parent_path = self.repo.origin_path + self.origin_dir
        self.seafile_api.get_file_id_by_path.return_value = 'published-version'

        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(self.seafile_api.move_file.call_args.args[3:5],
                         (self.repo_id, self.origin_dir))
        self.seafile_api.get_file_id_by_path.assert_called_once_with(
            self.repo_id, self.origin_dir + '/original.sdoc')
