import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from seahub.api2.endpoints import internal_api
from seahub.constants import PERMISSION_INVISIBLE, PERMISSION_PREVIEW
from seahub.share import utils as share_utils


class InternalShareLinkAccessTest(unittest.TestCase):
    def test_file_download_permission_and_preview_exception(self):
        request = SimpleNamespace(META={}, data={'token': 'token'})
        repo = SimpleNamespace(encrypted=False)

        with patch.object(internal_api, 'is_valid_internal_jwt', return_value=True), \
                patch.object(internal_api, 'check_share_link_access_by_scope', return_value=True), \
                patch.object(internal_api, 'UploadLinkShare') as upload_links, \
                patch.object(internal_api, 'FileShare') as file_shares, \
                patch.object(internal_api, 'seafile_api') as api, \
                patch.object(share_utils, 'seafile_api', api), \
                patch.object(internal_api, 'send_file_access_msg') as audit, \
                patch('seahub.utils.repo.is_pro_version', return_value=True), \
                patch('seahub.utils.config', SimpleNamespace(TEXT_PREVIEW_EXT='')):
            upload_links.objects.filter.return_value.first.return_value = None
            api.get_repo.return_value = repo

            for filename, can_download, permission, expected in (
                    ('archive.zip', False, 'rw', 403),
                    ('archive.zip', True, 'r', 200),
                    ('archive.zip', True, None, 403),
                    ('archive.zip', True, PERMISSION_INVISIBLE, 403),
                    ('document.pdf', True, PERMISSION_PREVIEW, 403),
                    ('document.pdf', False, PERMISSION_PREVIEW, 200),
                    ('document.pdf', False, None, 403),
                    ('clip.mp4', False, 'rw', 200),
                    ('notes.md', False, 'rw', 200)):
                with self.subTest(filename=filename, can_download=can_download, permission=permission):
                    audit.reset_mock()
                    api.check_permission_by_path.return_value = permission
                    share = Mock(repo_id='repo', path='/' + filename, s_type='f', username='creator')
                    share.is_expired.return_value = False
                    share.is_encrypted.return_value = False
                    share.get_permissions.return_value = {'can_download': can_download}
                    file_shares.objects.filter.return_value.first.return_value = share
                    response = internal_api.InternalCheckShareLinkAccess().post(request)

                    self.assertEqual(response.status_code, expected)
                    if expected == 403:
                        audit.assert_not_called()
                    else:
                        self.assertEqual(response.data['file_path'], share.path)


class ShareLinkThumbnailAccessTest(unittest.TestCase):
    def setUp(self):
        self.link = Mock(repo_id='repo', path='/shared/', s_type='d', username='creator')
        self.link.is_expired.return_value = False
        self.link.is_encrypted.return_value = False
        shares = self.enterContext(patch.object(internal_api, 'FileShare'))
        shares.objects.filter.return_value.first.return_value = self.link
        self.enterContext(patch.object(internal_api, 'is_valid_internal_jwt', return_value=True))
        self.enterContext(patch.object(internal_api, 'SHARE_LINK_LOGIN_REQUIRED', False))
        self.enterContext(patch.object(internal_api, 'check_share_link_access_by_scope', return_value=True))
        self.api = self.enterContext(patch.object(share_utils, 'seafile_api'))

    def request(self, **data):
        return internal_api.CheckShareLinkThumbnailAccess().post(
            SimpleNamespace(META={}, data={'token': 'token', **data}))

    def test_directory_thumbnail_checks_requested_file_on_each_call(self):
        self.api.check_permission_by_path.side_effect = ['r', PERMISSION_INVISIBLE]
        response = self.request(path='/nested/photo.png')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['file_path'], '/shared/nested/photo.png')
        self.api.check_permission_by_path.assert_called_once_with('repo', '/shared/nested/photo.png', 'creator')
        self.assertEqual(self.request(path='/nested/photo.png').status_code, 403)

    def test_directory_thumbnail_requires_path_within_share(self):
        self.assertEqual(self.request().status_code, 400)
        self.assertEqual(self.request(path='/').status_code, 400)
        self.assertEqual(self.request(path='/nested/../..').status_code, 400)
        self.api.check_permission_by_path.assert_not_called()

    def test_file_thumbnail_checks_the_linked_file(self):
        self.link.s_type = 'f'
        self.link.path = '/shared/photo.png'
        self.api.check_permission_by_path.return_value = None
        self.assertEqual(self.request(path='/other.png').status_code, 403)
        self.api.check_permission_by_path.assert_called_once_with('repo', '/shared/photo.png', 'creator')
