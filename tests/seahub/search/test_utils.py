from types import SimpleNamespace
from unittest.mock import patch

from seahub.test_utils import BaseTestCase
from seahub.search.utils import is_invisible_path, search_files


REPO = 'repo-1'


def _paths(*paths):
    return {REPO: set(paths)}


class IsInvisiblePathTest(BaseTestCase):

    def test_file_inside_invisible_folder_is_blocked(self):
        assert is_invisible_path(_paths('/HR/'), REPO, '/HR/secret.txt') is True

    def test_file_inside_invisible_folder_no_trailing_slash_in_stored_path(self):
        assert is_invisible_path(_paths('/HR'), REPO, '/HR/secret.txt') is True

    def test_nested_file_inside_invisible_folder_is_blocked(self):
        assert is_invisible_path(_paths('/HR/'), REPO, '/HR/sub/deeper.txt') is True

    def test_file_outside_invisible_folder_is_visible(self):
        assert is_invisible_path(_paths('/HR/'), REPO, '/Public/doc.txt') is False

    def test_sibling_prefix_folder_is_not_invisible_when_stored_with_slash(self):
        assert is_invisible_path(_paths('/HR/'), REPO, '/HRbackup/data.txt') is False

    def test_sibling_prefix_folder_is_not_invisible_when_stored_without_slash(self):
        assert is_invisible_path(_paths('/HR'), REPO, '/HRbackup/data.txt') is False

    def test_sibling_prefix_file_at_root_is_not_invisible(self):
        assert is_invisible_path(_paths('/HR'), REPO, '/HRfile.txt') is False

    def test_path_equal_to_invisible_folder_is_blocked(self):
        assert is_invisible_path(_paths('/HR/'), REPO, '/HR') is True
        assert is_invisible_path(_paths('/HR'), REPO, '/HR') is True

    def test_multiple_invisible_paths_match_independently(self):
        paths = _paths('/HR/', '/Legal/')
        assert is_invisible_path(paths, REPO, '/HR/x.txt') is True
        assert is_invisible_path(paths, REPO, '/Legal/y.txt') is True
        assert is_invisible_path(paths, REPO, '/Public/z.txt') is False

    def test_unknown_repo_returns_false(self):
        assert is_invisible_path(_paths('/HR/'), 'some-other-repo', '/HR/x.txt') is False

    def test_empty_invisible_set_returns_false(self):
        assert is_invisible_path({REPO: set()}, REPO, '/HR/x.txt') is False


class SearchFilesTest(BaseTestCase):

    @patch('seahub.search.utils.es_search', create=True)
    def test_empty_repos_map_returns_empty_without_calling_es(self, mock_es_search):
        results, total = search_files({}, None, 'secret', {}, 0, 10)
        assert results == []
        assert total == 0
        mock_es_search.assert_not_called()

    @patch('seahub.search.utils.es_search', create=True)
    def test_none_repos_map_returns_empty_without_calling_es(self, mock_es_search):
        results, total = search_files(None, None, 'secret', {}, 0, 10)
        assert results == []
        assert total == 0
        mock_es_search.assert_not_called()

    @patch('seahub.search.utils.es_search', create=True)
    def test_invalid_repos_map_returns_empty_without_calling_es(self, mock_es_search):
        invalid_map = {
            'repo-none': None,
            'repo-invalid': object(),
        }
        results, total = search_files(invalid_map, '/sub', 'secret', {}, 0, 10)
        assert results == []
        assert total == 0
        mock_es_search.assert_not_called()

    @patch('seahub.search.utils.es_search', create=True)
    def test_filters_invalid_entries_before_calling_es(self, mock_es_search):
        mock_es_search.return_value = ([], 0)
        valid_repo = SimpleNamespace(id=REPO, origin_repo_id=None)
        repos_map = {REPO: valid_repo, 'bad-repo': None}

        results, total = search_files(repos_map, '/docs', 'keyword', {}, 0, 10)

        assert results == []
        assert total == 0
        # Caller dict is not mutated, and search_path is preserved for single valid repo
        assert 'bad-repo' in repos_map
        mock_es_search.assert_called_once_with(
            {REPO: valid_repo}, '/docs', 'keyword', {}, 0, 10, False
        )
