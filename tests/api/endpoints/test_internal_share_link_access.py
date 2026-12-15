import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from seahub.api2.endpoints import internal_api


class InternalShareLinkAccessTest(unittest.TestCase):
    def test_file_download_permission_and_preview_exception(self):
        request = SimpleNamespace(META={}, data={'token': 'token'})
        repo = SimpleNamespace(encrypted=False)

        with patch.object(internal_api, 'is_valid_internal_jwt', return_value=True), \
                patch.object(internal_api, 'check_share_link_access_by_scope', return_value=True), \
                patch.object(internal_api, 'UploadLinkShare') as upload_links, \
                patch.object(internal_api, 'FileShare') as file_shares, \
                patch.object(internal_api, 'seafile_api') as api, \
                patch.object(internal_api, 'send_file_access_msg') as audit, \
                patch('seahub.utils.config', SimpleNamespace(TEXT_PREVIEW_EXT='')):
            upload_links.objects.filter.return_value.first.return_value = None
            api.get_repo.return_value = repo

            for filename, can_download, expected in (
                    ('archive.zip', False, 403),
                    ('archive.zip', True, 200),
                    ('document.pdf', False, 200),
                    ('clip.mp4', False, 200),
                    ('notes.md', False, 200)):
                with self.subTest(filename=filename, can_download=can_download):
                    audit.reset_mock()
                    share = Mock(repo_id='repo', path='/' + filename, s_type='f')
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
