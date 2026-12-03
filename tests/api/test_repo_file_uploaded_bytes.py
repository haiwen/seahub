from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.test import RequestFactory
from django.utils import timezone

from seahub.api2.endpoints import repo_file_uploaded_bytes as endpoint


class RepoFileUploadedBytesTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.repo_id = '00000000-0000-0000-0000-000000000000'
        patcher = patch.object(endpoint, 'seafile_api')
        self.api = patcher.start()
        self.addCleanup(patcher.stop)
        folder_api = patch('seahub.views.seafile_api', self.api)
        folder_api.start()
        self.addCleanup(folder_api.stop)
        self.api.get_repo.return_value = SimpleNamespace(encrypted=False)
        self.api.get_repo_status.return_value = 0
        self.api.check_permission_by_path.return_value = 'rw'
        self.api.get_upload_tmp_file_offset.return_value = 1024
        self.params = {'parent_dir': '/folder', 'file_name': 'file.txt'}
        self.user = SimpleNamespace(username='uploader@example.com', id=1,
                                    is_authenticated=True, is_active=True)
        self.link_token = 'abcdef123456'
        self.share_links = self.enterContext(patch.object(endpoint.FileShare.objects, 'filter'))
        self.upload_links = self.enterContext(patch.object(endpoint.UploadLinkShare.objects, 'filter'))
        self.share_links.return_value.first.return_value = None
        self.upload_links.return_value.first.return_value = None

    def get_response(self, params=None, *, anonymous=False, session=None, repo_id=None, **headers):
        request = self.factory.get('/file-uploaded-bytes/', params or self.params, **headers)
        request.user = AnonymousUser() if anonymous else self.user
        request.session = session if session is not None else SessionStore()
        return endpoint.RepoFileUploadedBytesView.as_view(throttle_classes=())(request, repo_id or self.repo_id)

    def assert_zero_offset(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'uploadedBytes': 0})

    def test_anonymous_request_without_link_gets_zero_offset(self):
        response = self.get_response(anonymous=True)
        self.assert_zero_offset(response)
        self.assertIn('no-store', response['Cache-Control'])
        self.api.get_repo.assert_not_called()
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_user_token_with_upload_permission(self):
        with patch.object(endpoint.TokenAuthentication, 'authenticate_v2', return_value=(self.user, object())) as auth:
            response = self.get_response(anonymous=True, HTTP_AUTHORIZATION='Token user-token')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(auth.call_args.args[1], 'user-token')
        self.assertIn('no-store', response['Cache-Control'])
        self.api.check_permission_by_path.assert_called_once_with(self.repo_id, '/folder', self.user.username)

    def test_invalid_user_token_gets_zero_offset(self):
        with patch.object(endpoint.TokenAuthentication, 'authenticate_v1', side_effect=endpoint.TokenAuthenticationFailed()):
            with patch.object(endpoint.TokenAuthentication, 'authenticate_v2', return_value=None):
                response = self.get_response(HTTP_AUTHORIZATION='Token invalid')
        self.assert_zero_offset(response)
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_remote_wipe_still_returns_an_authentication_error(self):
        error = endpoint.DeviceRemoteWipedException('Device set to be remote wiped')
        with patch.object(endpoint.TokenAuthentication, 'authenticate_v2', side_effect=error):
            response = self.get_response(HTTP_AUTHORIZATION='Token wiped-device')
        self.assertIn(response.status_code, (401, 403))
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_read_only_user_cannot_query_offset(self):
        self.api.check_permission_by_path.return_value = 'r'
        self.assert_zero_offset(self.get_response())
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_cannot_query_offset_in_non_writable_subfolder(self):
        self.api.check_permission_by_path.side_effect = lambda repo, path, user: 'rw' if path == '/folder' else 'r'
        response = self.get_response(dict(self.params, file_name='/folder/private/file.txt'))
        self.assert_zero_offset(response)
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_folder_upload_can_resume_before_subfolder_exists(self):
        self.api.get_dir_id_by_path.side_effect = lambda repo, path: 'folder-id' if path == '/folder' else None
        response = self.get_response(dict(self.params, file_name='/folder/new/sub/file.txt'))
        self.assertEqual(response.status_code, 200)
        self.api.get_upload_tmp_file_offset.assert_called_once_with(self.repo_id, '/folder/new/sub/file.txt', 0)

    def test_invalid_link_token_does_not_fall_back_to_current_user(self):
        for token in ('', 'unknown', self.link_token, [self.link_token, self.link_token]):
            with self.subTest(token=token):
                self.assert_zero_offset(self.get_response(dict(self.params, token=token)))
        self.api.get_repo.assert_not_called()
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_public_upload_link_token_without_session_remains_scoped(self):
        link = endpoint.UploadLinkShare(repo_id=self.repo_id, path='/folder/', token=self.link_token,
                                        username='owner@example.com')
        self.upload_links.side_effect = lambda **filters: SimpleNamespace(
            first=lambda: link if filters == {'token': link.token, 'repo_id': link.repo_id} else None)
        params = dict(self.params, token=link.token)
        response = self.get_response(params, anonymous=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'uploadedBytes': 1024})
        self.api.get_upload_tmp_file_offset.reset_mock()

        for changes in ({'parent_dir': '/folder-other'}, {'file_name': '/other/file.txt'}):
            with self.subTest(changes=changes):
                self.assert_zero_offset(self.get_response(dict(params, **changes), anonymous=True))
        for file_name in ('../other/file.txt', '..\\other\\file.txt'):
            with self.subTest(file_name=file_name):
                response = self.get_response(dict(params, file_name=file_name), anonymous=True)
                self.assertEqual(response.status_code, 400)

        response = self.get_response(params, anonymous=True, repo_id='ffffffff-ffff-ffff-ffff-ffffffffffff')
        self.assert_zero_offset(response)
        self.api.check_permission_by_path.return_value = 'r'
        self.assert_zero_offset(self.get_response(params, anonymous=True))
        self.api.check_permission_by_path.return_value = 'rw'
        link.expire_date = timezone.now()
        self.assert_zero_offset(self.get_response(params, anonymous=True))
        self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_protected_links_require_existing_password_session(self):
        from seahub.share.models import set_share_link_access

        links = (
            endpoint.FileShare(s_type='d', permission=endpoint.FileShare.PERM_VIEW_DL_UPLOAD),
            endpoint.UploadLinkShare(),
        )
        for link in links:
            with self.subTest(link_type=type(link).__name__):
                link.repo_id = self.repo_id
                link.path = '/folder/'
                link.token = self.link_token
                link.username = 'owner@example.com'
                link.password = 'first-password-hash'
                is_upload_link = isinstance(link, endpoint.UploadLinkShare)
                self.share_links.return_value.first.return_value = None if is_upload_link else link
                self.upload_links.return_value.first.return_value = link if is_upload_link else None
                params = dict(self.params, token=link.token)
                session = SessionStore()

                with patch.object(endpoint, 'SHARE_LINK_LOGIN_REQUIRED', False):
                    self.assert_zero_offset(self.get_response(params, anonymous=True, session=session))
                    set_share_link_access(SimpleNamespace(session=session), link.token, is_upload_link=is_upload_link)
                    response = self.get_response(params, anonymous=True, session=session)
                    self.assertEqual(response.data, {'uploadedBytes': 1024})
                    link.password = 'new-password-hash'
                    self.assert_zero_offset(self.get_response(params, anonymous=True, session=session))

    def test_public_share_link_still_requires_scope_and_upload_permission(self):
        link = endpoint.FileShare(repo_id=self.repo_id, path='/folder/', token=self.link_token,
                                  username='owner@example.com', s_type='d',
                                  permission=endpoint.FileShare.PERM_VIEW_DL_UPLOAD)
        self.share_links.return_value.first.return_value = link
        params = dict(self.params, token=link.token)
        with patch.object(endpoint, 'SHARE_LINK_LOGIN_REQUIRED', False):
            self.assertEqual(self.get_response(params, anonymous=True).data, {'uploadedBytes': 1024})
            self.api.get_upload_tmp_file_offset.reset_mock()

            with patch.object(endpoint, 'SHARE_LINK_LOGIN_REQUIRED', True):
                self.assert_zero_offset(self.get_response(params, anonymous=True))
            link.user_scope = 'specific_emails'
            self.assert_zero_offset(self.get_response(params, anonymous=True))
            link.user_scope = 'all_users'
            link.permission = endpoint.FileShare.PERM_VIEW_DL
            self.assert_zero_offset(self.get_response(params, anonymous=True))
            self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_converts_file_mtime_to_unix_seconds(self):
        for file_mtime, timestamp in (
                ('2024-07-30T18:18:25+08:00', 1722334705),
                ('2024-07-30T06:18:25-04:00', 1722334705),
                ('2024-07-30T10:18:25Z', 1722334705),
                ('2024-07-30T10:18:25.987Z', 1722334705),
                ('1970-01-01T00:00:00+00:00', 0)):
            with self.subTest(file_mtime=file_mtime):
                response = self.get_response(dict(self.params, file_mtime=file_mtime))

                self.api.get_upload_tmp_file_offset.assert_called_with(
                    self.repo_id, '/folder/file.txt', timestamp)
                self.assertIsInstance(self.api.get_upload_tmp_file_offset.call_args.args[2], int)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, {'uploadedBytes': 1024})

    def test_uses_zero_mtime_when_missing_or_empty(self):
        for params in (self.params, dict(self.params, file_mtime='')):
            with self.subTest(params=params):
                response = self.get_response(params)

                self.api.get_upload_tmp_file_offset.assert_called_with(
                    self.repo_id, '/folder/file.txt', 0)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, {'uploadedBytes': 1024})

    def test_rejects_invalid_file_mtime_before_rpc(self):
        for file_mtime in (
                'invalid',
                '2024-07-30',
                '2024-07-30T18:18:25',
                '2024-02-30T18:18:25+08:00',
                '2024-07-30T18:18:25+25:00'):
            with self.subTest(file_mtime=file_mtime):
                response = self.get_response(dict(self.params, file_mtime=file_mtime))

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data, {
                    'error_msg': 'file_mtime invalid, should be ISO 8601 format with timezone.',
                })
                self.api.get_repo.assert_not_called()
                self.api.get_upload_tmp_file_offset.assert_not_called()

    def test_returns_server_error_when_rpc_fails(self):
        self.api.get_upload_tmp_file_offset.side_effect = RuntimeError('RPC unavailable')

        with self.assertLogs(endpoint.logger, level='ERROR'):
            response = self.get_response(dict(
                self.params, file_mtime='2024-07-30T18:18:25+08:00'))

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data, {'error_msg': 'Internal Server Error'})
