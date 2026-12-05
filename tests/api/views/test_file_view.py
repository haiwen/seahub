import json
import unicodedata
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
    """Verify consistent 400/403/404 handling across api2 file endpoints."""

    MISSING_PATHS = (
        '/nothing.bin',
        '/nodir/nothing.bin',
        '/nodir/sub/nothing.bin',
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

    def _call_get(self, path=None):
        params = {} if path is None else {'p': path}
        request = self.factory.get('/api2/repos/%s/file/' % self.repo_id, params)
        force_authenticate(request, user=self.user)
        return self.file_view(request, repo_id=self.repo_id)

    def _call_delete(self, path=None):
        url = '/api2/repos/%s/file/' % self.repo_id
        if path is not None:
            request = self.factory.delete(url, QUERY_STRING='p=%s' % path)
        else:
            request = self.factory.delete(url)
        force_authenticate(request, user=self.user)
        return self.file_view(request, repo_id=self.repo_id)

    def _call_detail(self, path=None, commit_id=None):
        params = {}
        if path is not None:
            params['p'] = path
        if commit_id is not None:
            params['commit_id'] = commit_id
        request = self.factory.get('/api2/repos/%s/file/detail/' % self.repo_id, params)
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

    def test_invalid_or_missing_path_returns_400_before_repo_and_perm_checks(self):
        for repo_value in (None, self.repo):
            for repo_perm in (None, 'rw'):
                with (
                    patch('seahub.api2.views.get_repo', return_value=repo_value) as mock_get_repo,
                    patch('seahub.api2.views.check_permission', return_value=repo_perm) as mock_check_perm,
                    patch('seahub.api2.views.seafile_api') as mock_seafile_api,
                ):
                    mock_seafile_api.get_repo.return_value = repo_value

                    for bad_path in (None, '', '/', '///'):
                        with self.subTest(repo=bool(repo_value), perm=repo_perm, path=bad_path):
                            self.assertEqual(self._call_get(bad_path).status_code, 400)
                            self.assertEqual(self._call_delete(bad_path).status_code, 400)
                            self.assertEqual(self._call_detail(bad_path).status_code, 400)

                    mock_get_repo.assert_not_called()
                    mock_seafile_api.get_repo.assert_not_called()
                    mock_check_perm.assert_not_called()
                    mock_seafile_api.get_file_id_by_path.assert_not_called()
                    mock_seafile_api.del_file.assert_not_called()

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

    def test_delete_normalizes_nfd_unicode_path_to_nfc(self):
        nfc_dir = unicodedata.normalize('NFC', '/d\u00e9j\u00e0')
        nfc_name = unicodedata.normalize('NFC', 'caf\u00e9.txt')
        nfc_path = '%s/%s' % (nfc_dir, nfc_name)
        nfd_path = unicodedata.normalize('NFD', nfc_path)
        self.assertNotEqual(nfc_path, nfd_path)

        stored_files = {nfc_path: 'c' * 40}

        with (
            patch('seahub.api2.views.get_repo', return_value=self.repo),
            patch('seahub.api2.views.check_permission', return_value='rw'),
            patch('seahub.api2.views.check_folder_permission', return_value='rw') as mock_folder_perm,
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
            patch('seahub.api2.views.reloaddir_if_necessary', return_value=Response('success')),
        ):
            # Simulate seafile_get_file_id_by_path matching raw UTF-8 bytes without NFC conversion.
            mock_seafile_api.get_file_id_by_path.side_effect = lambda _repo_id, p: stored_files.get(p)

            request = self.factory.delete('/api2/repos/%s/file/' % self.repo_id)
            request.GET = request.GET.copy()
            request.GET['p'] = nfd_path
            force_authenticate(request, user=self.user)
            resp = self.file_view(request, repo_id=self.repo_id)

            self.assertEqual(resp.status_code, 200)
            mock_seafile_api.get_file_id_by_path.assert_called_once_with(self.repo_id, nfc_path)
            self.assertEqual(mock_folder_perm.call_args[0][2], nfc_dir)
            mock_seafile_api.del_file.assert_called_once_with(
                self.repo_id, nfc_dir, json.dumps([nfc_name]), self.user.username)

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

    def test_file_detail_commit_id_handling(self):
        # Malformed commit_id returns 400 before touching repo or permissions.
        with (
            patch('seahub.api2.views.check_permission') as mock_check_perm,
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
        ):
            for bad_commit in ('not-a-sha', '1234', 'A' * 40):
                with self.subTest(bad_commit=bad_commit):
                    resp = self._call_detail('/doc.txt', commit_id=bad_commit)
                    self.assertEqual(resp.status_code, 400)

            mock_seafile_api.get_repo.assert_not_called()
            mock_check_perm.assert_not_called()

        valid_commit = 'a' * 40
        with (
            patch('seahub.api2.views.check_permission', return_value='rw'),
            patch('seahub.api2.views.seafile_api') as mock_seafile_api,
        ):
            mock_seafile_api.get_repo.return_value = self.repo

            # Known commit with missing file returns 404.
            mock_seafile_api.get_file_id_by_commit_and_path.return_value = None
            resp = self._call_detail('/nothing.bin', commit_id=valid_commit)
            self.assertEqual(resp.status_code, 404)

            # Unknown commit returns 404 instead of 500.
            mock_seafile_api.get_file_id_by_commit_and_path.side_effect = SearpcError('bad commit id')
            resp = self._call_detail('/nothing.bin', commit_id=valid_commit)
            self.assertEqual(resp.status_code, 404)

            # Genuine RPC failure still returns 500.
            mock_seafile_api.get_file_id_by_commit_and_path.side_effect = SearpcError('rpc error')
            resp = self._call_detail('/nothing.bin', commit_id=valid_commit)
            self.assertEqual(resp.status_code, 500)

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
