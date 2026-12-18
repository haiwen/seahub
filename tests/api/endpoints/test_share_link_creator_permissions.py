import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from seahub.api2.endpoints import share_links
from seahub.constants import PERMISSION_INVISIBLE
from seahub.share import utils as share_utils


class FolderShareLinkCreatorPermissionsTest(unittest.TestCase):
    def setUp(self):
        self.request = SimpleNamespace(GET={'path': '/nested/'}, user=SimpleNamespace(is_authenticated=False))
        self.link = Mock(repo_id='repo', path='/shared/', s_type='d', username='creator')
        self.link.is_encrypted.return_value = False
        self.link.is_dir_share_link.return_value = True
        self.link.get_permissions.return_value = {'can_upload': True}
        self.lookup = self.enterContext(patch.object(share_links.FileShare.objects, 'get_valid_dir_link_by_token'))
        self.lookup.return_value = self.link
        self.api = self.enterContext(patch.object(share_links, 'seafile_api'))
        self.enterContext(patch.object(share_utils, 'seafile_api', self.api))
        self.enterContext(patch.object(share_links, 'SHARE_LINK_LOGIN_REQUIRED', False))
        self.enterContext(patch.object(share_links, 'check_share_link_access_by_scope', return_value=True))

    def test_dirents_require_current_visibility(self):
        view = share_links.ShareLinkDirents()
        for permission in (None, PERMISSION_INVISIBLE, 'r'):
            with self.subTest(permission=permission):
                self.api.reset_mock()
                self.api.check_permission_by_path.return_value = permission
                self.api.list_dir_by_path.return_value = []
                with patch.object(share_links, 'get_files_tags_in_dir', return_value={}):
                    response = view.get(self.request, 'token')
                self.api.check_permission_by_path.assert_called_once_with('repo', '/shared/nested/', 'creator')
                if permission == 'r':
                    self.assertEqual(response.status_code, 200)
                    self.api.list_dir_by_path.assert_called_once_with('repo', '/shared/nested/')
                else:
                    self.assertEqual(response.status_code, 403)
                    self.api.list_dir_by_path.assert_not_called()

    def test_upload_token_requires_current_write_permission(self):
        view = share_links.ShareLinkUpload()
        for permission in (None, 'r', 'rw'):
            with self.subTest(permission=permission):
                self.api.reset_mock()
                self.api.check_permission_by_path.return_value = permission
                self.api.get_fileserver_access_token.return_value = 'upload-token'
                with patch.object(share_links, 'is_pro_version', return_value=False), \
                        patch.object(share_links, 'gen_file_upload_url', return_value='upload-url'):
                    response = view.get(self.request, 'token')
                self.api.check_permission_by_path.assert_called_once_with('repo', '/shared/nested/', 'creator')
                if permission == 'rw':
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data, {'upload_link': 'upload-url'})
                    self.api.get_fileserver_access_token.assert_called_once()
                else:
                    self.assertEqual(response.status_code, 403)
                    self.api.get_fileserver_access_token.assert_not_called()

    def test_missing_or_expired_link_returns_not_found(self):
        self.lookup.return_value = None
        for view in (share_links.ShareLinkDirents(), share_links.ShareLinkUpload()):
            with self.subTest(view=type(view).__name__):
                self.assertEqual(view.get(self.request, 'token').status_code, 404)
        self.api.check_permission_by_path.assert_not_called()
