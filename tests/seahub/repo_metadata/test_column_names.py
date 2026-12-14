from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from seafevents.repo_metadata.constants import FACES_TABLE, METADATA_TABLE, PrivatePropertyKeys
from seahub.repo_metadata import apis
from seahub.repo_metadata.metadata_server_api import InvalidMetadataColumnName, list_metadata_view_records


class MetadataColumnNameTests(TestCase):
    @patch.object(apis, 'MetadataServerAPI')
    def test_create_and_rename_reject_backtick(self, api_class):
        view = apis.MetadataColumns()
        for method, data in (
            (view.post, {'column_name': 'Draft`notes'}),
            (view.put, {'column_key': 'draft', 'name': 'Draft`notes'}),
        ):
            with self.subTest(method=method.__name__):
                response = method(SimpleNamespace(data=data), 'repo')
                self.assertEqual(response.status_code, 400)
        api_class.assert_not_called()

    @patch('seafevents.repo_metadata.utils.gen_view_data_sql', return_value=('SELECT * FROM Table1', []))
    @patch('seahub.repo_metadata.metadata_server_api.MetadataServerAPI')
    def test_view_checks_unreferenced_column_names(self, api_class, _gen_sql):
        api = api_class.return_value
        api.list_columns.return_value = {'columns': [{'name': '_id'}, {'name': 'Draft`notes'}]}

        with self.assertRaises(InvalidMetadataColumnName):
            list_metadata_view_records('repo', 'user', {}, False)
        api.query_rows.assert_not_called()

        api.list_columns.return_value = {'columns': [
            {'name': '_id'},
            {'name': '拍摄时间 (UTC)'},
            {'name': METADATA_TABLE.columns.face_vectors.name},
        ]}
        list_metadata_view_records('repo', 'user', {}, False)
        api.query_rows.assert_called_once_with('SELECT `_id`, `拍摄时间 (UTC)` FROM Table1', [])

    @patch.object(apis, 'can_read_metadata', return_value=True)
    @patch.object(apis, 'seafile_api')
    @patch.object(apis.RepoMetadataViews.objects, 'get_view', return_value={'sorts': []})
    @patch.object(apis.RepoMetadata.objects, 'filter')
    @patch.object(apis, 'MetadataServerAPI')
    def test_people_photos_rejects_invalid_capture_time_column(self, api_class, repo_metadata, *_):
        repo_metadata.return_value.first.return_value = SimpleNamespace(enabled=True, face_recognition_enabled=True)
        api = api_class.return_value
        api.query_rows.return_value = {'results': [{FACES_TABLE.columns.photo_links.name: [{'row_id': 'photo'}]}]}
        api.list_columns.return_value = {'columns': [
            {'key': PrivatePropertyKeys.CAPTURE_TIME, 'name': 'Capture`time'},
        ]}
        request = SimpleNamespace(GET={}, user=SimpleNamespace(username='user'))

        response = apis.PeoplePhotos().get(request, 'repo', 'person')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(api.query_rows.call_count, 1)  # Only the initial face lookup.
