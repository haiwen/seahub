from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.test import SimpleTestCase
from pysearpc import SearpcError
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.api2.views import FileDetailView, FileView, HTTP_520_OPERATION_FAILED
from seahub.constants import PERMISSION_INVISIBLE


class Api2FileNotFoundTest(SimpleTestCase):
    """Verify consistent 404/403 handling across api2 file endpoints."""

    MISSING_PATHS = (
        '/nothing.bin',
        '/nodir/nothing.bin',
        '/nodir/sub/nothing.bin',
        '/',
    )

    def setUp(self):
        self.factory = APIRequestFactory()
        self.repo_id = str(uuid4())
        self.user = SimpleNamespace(
            id=1,
            username='alice@example.com',
            is_authenticated=True,
            is_active=True,
        )
        self.repo = SimpleNamespace(
            id=self.repo_id,
            repo_id=self.repo_id,
            version=1,
            is_virtual=False,
            origin_repo_id=None,
            origin_path=None,
        )
        self.file_view = FileView.as_view()
        self.detail_view = FileDetailView.as_view()

    def _call_get(self, path):
        request = self.factory.get('/api2/repos/%s/file/' % self.repo_id, {'p': path})
        force_authenticate(request, user=self.user)
        return self.file_view(request, repo_id=self.repo_id)

    def _call_delete(self, path):
        request = self.factory.delete('/api2/repos/%s/file/?p=%s' % (self.repo_id, path))
        force_authenticate(request, user=self.user)
        return self.file_view(request, repo_id=self.repo_id)

    def _call_detail(self, path):
        request = self.factory.get('/api2/repos/%s/file/detail/' % self.repo_id, {'p': path})
        force_authenticate(request, user=self.user)
        return self.detail_view(request, repo_id=self.repo_id)

    @staticmethod
    def _pro_check_permission_by_path(_repo_id, path, _username):
        # Simulate Seafile Pro: '/' exists, 1-level missing returns None,
        # 2+-level missing raises SearpcError.
        if path == '/':
            return 'rw'
        if path == '/nodir':
            return None
        raise SearpcError('Path does not exists /nodir')

    def test_missing_paths_return_404_for_ce_and_pro(self):
        backends = (
            ('ce', lambda _repo_id, _path, _user: 'rw'),
            ('pro', self._pro_check_permission_by_path),
        )
        for edition, perm_by_path in backends:
            with (
                patch('seahub.api2.views.get_repo', return_value=self.repo),
                patch('seahub.api2.views.check_permission', return_value='rw'),
                patch('seahub.api2.views.seafile_api') as mock_seafile_api,
                patch('seahub.views.seafile_api') as mock_views_seafile_api,
            ):
                mock_seafile_api.get_repo.return_value = self.repo
                mock_seafile_api.get_file_id_by_path.return_value = None
                mock_views_seafile_api.check_permission_by_path.side_effect = perm_by_path
                mock_views_seafile_api.get_repo_status.return_value = 0

                for path in self.MISSING_PATHS:
                    with self.subTest(edition=edition, method='GET', path=path):
                        resp = self._call_get(path)
                        self.assertEqual(resp.status_code, 404)

                    with self.subTest(edition=edition, method='DELETE', path=path):
                        resp = self._call_delete(path)
                        self.assertEqual(resp.status_code, 404)

                    with self.subTest(edition=edition, method='DETAIL', path=path):
                        resp = self._call_detail(path)
                        self.assertEqual(resp.status_code, 404)

                mock_seafile_api.del_file.assert_not_called()
                mock_views_seafile_api.check_permission_by_path.assert_not_called()

    def test_unauthorized_user_gets_403_without_probing_path(self):
        for repo_perm in (None, PERMISSION_INVISIBLE):
            with (
                patch('seahub.api2.views.get_repo', return_value=self.repo),
                patch('seahub.api2.views.check_permission', return_value=repo_perm),
                patch('seahub.api2.views.seafile_api') as mock_seafile_api,
            ):
                mock_seafile_api.get_repo.return_value = self.repo

                for path in ('/nothing.bin', '/nodir/nothing.bin', '/nodir/sub/nothing.bin', '/secret.bin'):
                    with self.subTest(repo_perm=repo_perm, path=path):
                        self.assertEqual(self._call_get(path).status_code, 403)
                        self.assertEqual(self._call_delete(path).status_code, 403)
                        self.assertEqual(self._call_detail(path).status_code, 403)

                mock_seafile_api.get_file_id_by_path.assert_not_called()
                mock_seafile_api.del_file.assert_not_called()

    def test_existing_file_respects_folder_permission(self):
        # Repo-level 'r' with subfolder-level 'rw' (Pro subfolder elevation) can delete.
        with (
            patch('seahub.api2.views.get_repo', return_value=self.repo),
            patch('seahub.api2.views.check_permission', return_value='r'),
            patch('seahub.api2.views.check_folder_permission', return_value='rw') as mock_folder_perm,
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
            patch('seahub.api2.views.reloaddir_if_necessary', return_value=Response('success')),
        ):
            mock_seafile_api.get_file_id_by_path.return_value = 'a' * 40

            resp = self._call_delete('/sub/doc.txt')

            self.assertEqual(resp.status_code, 200)
            mock_folder_perm.assert_called_once()
            self.assertEqual(mock_folder_perm.call_args[0][2], '/sub')
            mock_seafile_api.del_file.assert_called_once_with(
                self.repo_id, '/sub', '["doc.txt"]', self.user.username)

        # Read-only folder permission blocks DELETE with 403, allows GET.
        with (
            patch('seahub.api2.views.get_repo', return_value=self.repo),
            patch('seahub.api2.views.check_permission', return_value='r'),
            patch('seahub.api2.views.check_folder_permission', return_value='r'),
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
            patch('seahub.api2.views.send_file_access_msg'),
            patch('seahub.api2.views.get_repo_file', return_value=Response('http://download-url')),
        ):
            mock_seafile_api.get_file_id_by_path.return_value = 'a' * 40

            self.assertEqual(self._call_delete('/sub/doc.txt').status_code, 403)
            mock_seafile_api.del_file.assert_not_called()
            self.assertEqual(self._call_get('/sub/doc.txt').status_code, 200)

        # Invisible subfolder (check_folder_permission returns None) blocks GET/DELETE/DETAIL with 403.
        with (
            patch('seahub.api2.views.get_repo', return_value=self.repo),
            patch('seahub.api2.views.check_permission', return_value='rw'),
            patch('seahub.api2.views.check_folder_permission', return_value=None),
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
        ):
            mock_seafile_api.get_repo.return_value = self.repo
            mock_seafile_api.get_file_id_by_path.return_value = 'a' * 40

            self.assertEqual(self._call_get('/secret/doc.txt').status_code, 403)
            self.assertEqual(self._call_delete('/secret/doc.txt').status_code, 403)
            self.assertEqual(self._call_detail('/secret/doc.txt').status_code, 403)
            mock_seafile_api.del_file.assert_not_called()

    def test_existing_file_detail_succeeds(self):
        dirent = SimpleNamespace(mtime=1700000000, modifier='alice@example.com')
        comments_qs = MagicMock()
        comments_qs.count.return_value = 0

        with (
            patch('seahub.api2.views.check_permission', return_value='rw'),
            patch('seahub.api2.views.check_folder_permission', return_value='rw'),
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
            patch('seahub.api2.views.get_file_size', return_value=123),
            patch('seahub.api2.views.UserStarredFiles.objects.filter', return_value=[]),
            patch('seahub.api2.views.FileComment.objects.get_by_file_path', return_value=comments_qs),
            patch('seahub.api2.views.email2nickname', return_value='Alice'),
            patch('seahub.api2.views.email2contact_email', return_value='alice@example.com'),
            patch('seahub.api2.views.api_avatar_url', return_value=('/avatar.png', True, None)),
            patch('seahub.api2.views.get_file_type_and_ext', return_value=('Text', 'txt')),
            patch('seahub.api2.views.can_edit_file', return_value=(True, '')),
        ):
            mock_seafile_api.get_repo.return_value = self.repo
            mock_seafile_api.get_file_id_by_path.return_value = 'b' * 40
            mock_seafile_api.get_dirent_by_path.return_value = dirent

            resp = self._call_detail('/sub/doc.txt')

            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data['id'], 'b' * 40)
            self.assertEqual(resp.data['name'], 'doc.txt')

    def test_get_file_id_searpc_error_handled(self):
        with (
            patch('seahub.api2.views.get_repo', return_value=self.repo),
            patch('seahub.api2.views.check_permission', return_value='rw'),
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
        ):
            mock_seafile_api.get_repo.return_value = self.repo
            mock_seafile_api.get_file_id_by_path.side_effect = SearpcError('rpc error')

            self.assertEqual(self._call_get('/doc.txt').status_code, HTTP_520_OPERATION_FAILED)
            self.assertEqual(self._call_delete('/doc.txt').status_code, HTTP_520_OPERATION_FAILED)
            self.assertEqual(self._call_detail('/doc.txt').status_code, 500)
