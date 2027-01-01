from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from seahub.base import decorators


class RepoPasswordRequiredTest(TestCase):
    def test_encrypted_file_requires_password_until_unlocked(self):
        repo_id = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        file_path = '/notes.md'
        request = Mock()
        request.user.username = 'user@example.com'
        request.get_full_path.return_value = f'/lib/{repo_id}/file{file_path}?mode=viewer'

        for version in (1, 2, 3, 4):
            with self.subTest(version=version):
                repo = SimpleNamespace(encrypted=True, enc_version=version)
                file_view = Mock()
                view = decorators.repo_passwd_set_required(file_view)
                with patch.object(decorators, 'get_repo', return_value=repo), \
                        patch.object(decorators, 'render') as render, \
                        patch.object(decorators.seafile_api, 'is_password_set', return_value=False) as is_password_set:
                    self.assertIs(view(request, repo_id=repo_id, path=file_path), render.return_value)
                    is_password_set.assert_called_once_with(repo_id, request.user.username)
                    render.assert_called_once_with(request, 'decrypt_repo_form.html', {
                        'repo': repo,
                        'next': request.get_full_path(),
                    })
                    file_view.assert_not_called()

                    is_password_set.return_value = True
                    self.assertIs(view(request, repo_id=repo_id, path=file_path), file_view.return_value)
                    file_view.assert_called_once_with(request, repo_id=repo_id, path=file_path)
                    render.assert_called_once()
