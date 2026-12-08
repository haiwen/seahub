from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from seafevents.repo_metadata.constants import FACES_TABLE, METADATA_TABLE, TAGS_TABLE
from seafevents.repo_metadata.view_data_sql import SQLGeneratorOptionInvalidError

from seahub.api2.endpoints import via_repo_token
from seahub.repo_metadata import apis
from seahub.repo_metadata.metadata_server_api import list_metadata_view_records


class MetadataViewQueryTests(TestCase):
    @patch('seafevents.repo_metadata.utils.gen_view_data_sql')
    @patch('seahub.repo_metadata.metadata_server_api.MetadataServerAPI')
    def test_list_view_records_preserves_parameters_and_later_asterisks(self, api_class, gen_sql):
        api = api_class.return_value
        api.list_columns.return_value = {'columns': [
            {'name': '_id'},
            {'name': METADATA_TABLE.columns.face_vectors.name},
        ]}
        sql = 'SELECT * FROM records WHERE name = ? AND note = \'*\''
        params = ['A "quoted" name']
        gen_sql.return_value = (sql, params)

        result = list_metadata_view_records('repo', 'user', {}, False)

        api.query_rows.assert_called_once_with(sql.replace('SELECT *', 'SELECT `_id`'), params)
        self.assertIs(result, api.query_rows.return_value)

    @patch('seafevents.repo_metadata.utils.gen_view_data_sql')
    @patch('seahub.repo_metadata.metadata_server_api.MetadataServerAPI')
    def test_list_view_records_accepts_legacy_sql_string(self, api_class, gen_sql):
        api = api_class.return_value
        api.list_columns.return_value = {'columns': [{'name': '_id'}]}
        gen_sql.return_value = 'SELECT * FROM records'

        list_metadata_view_records('repo', 'user', {}, False)

        api.query_rows.assert_called_once_with('SELECT `_id` FROM records', [])


class MetadataQueryTests(TestCase):
    def setUp(self):
        super().setUp()
        self.repo_id = 'repo'
        self.quoted_id = 'id with "double" and \'single\' quotes'
        self.request = SimpleNamespace(user=SimpleNamespace(username='user'), data={}, GET={})
        self.api = self.start_patch(patch.object(apis, 'MetadataServerAPI')).return_value
        self.api.query_rows.return_value = {'results': []}
        self.start_patch(patch.object(apis.RepoMetadata.objects, 'filter')).return_value.first.return_value = (
            SimpleNamespace(enabled=True, tags_enabled=True, face_recognition_enabled=True)
        )
        views_filter = self.start_patch(patch.object(apis.RepoMetadataViews.objects, 'filter'))
        views_filter.return_value.first.return_value = SimpleNamespace(views_ids=['view'])
        self.start_patch(patch.object(apis.RepoMetadataViews.objects, 'get_view', return_value={'sorts': []}))
        self.start_patch(patch.object(apis.seafile_api, 'get_repo', return_value=object(), create=True))
        self.start_patch(patch.object(apis, 'can_read_metadata', return_value=True))
        self.start_patch(patch.object(apis, 'is_repo_admin', return_value=True))
        self.start_patch(patch.object(apis, 'get_table_by_name', return_value={'id': 'table'}))

    def start_patch(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def assert_queries(self, *expected):
        calls = self.api.query_rows.call_args_list
        self.assertEqual(len(calls), len(expected))
        for query_call, (predicate, params) in zip(calls, expected):
            sql, query_params = query_call.args
            self.assertIn(predicate, sql)
            self.assertEqual(sql.count('?'), len(params))
            self.assertEqual(query_params, params)
            for param in params:
                self.assertNotIn(param, sql)

    def test_face_and_cover_photo_record_ids_are_bound(self):
        self.request.data = {'name': 'Person', 'record_id': self.quoted_id}
        for view, args in ((apis.FacesRecord(), ()), (apis.PeopleCoverPhoto(), ('person',))):
            with self.subTest(view=type(view).__name__):
                self.api.query_rows.reset_mock()
                response = view.put(self.request, self.repo_id, *args)
                self.assertEqual(response.status_code, 404)
                self.assert_queries(('WHERE `_id` = ?', [self.quoted_id]))

    def test_people_photos_binds_person_and_linked_record_ids(self):
        record_ids = [self.quoted_id, 'another-record']
        self.api.query_rows.side_effect = [
            {'results': [{FACES_TABLE.columns.photo_links.name: [{'row_id': item} for item in record_ids]}]},
            {'results': []},
        ]
        self.api.list_columns.return_value = {'columns': []}

        response = apis.PeoplePhotos().get(self.request, self.repo_id, self.quoted_id)

        self.assertEqual(response.status_code, 200)
        self.assert_queries(('WHERE `_id` = ?', [self.quoted_id]), ('IN (?, ?)', record_ids))

    def test_delete_people_photos_binds_person_id(self):
        self.request.data = {'record_ids': ['record']}
        apis.PeoplePhotos().delete(self.request, self.repo_id, self.quoted_id)
        self.assert_queries(('WHERE `_id` = ?', [self.quoted_id]))

    def test_create_tags_binds_names_and_inserted_ids(self):
        tag_names = ['A "quoted" name', 'Another name']
        self.request.data = {'tags_data': [{TAGS_TABLE.columns.name.name: name} for name in tag_names]}
        self.api.insert_rows.return_value = {'row_ids': [self.quoted_id]}

        response = apis.MetadataTags().post(self.request, self.repo_id)

        self.assertEqual(response.status_code, 200)
        self.assert_queries(('in (?, ?)', tag_names), ('in (?)', [self.quoted_id]))

    def test_create_tags_skips_lookup_when_no_ids_are_inserted(self):
        tag_name = 'A "quoted" name'
        self.request.data = {'tags_data': [{TAGS_TABLE.columns.name.name: tag_name}]}
        self.api.insert_rows.return_value = {'row_ids': []}

        response = apis.MetadataTags().post(self.request, self.repo_id)

        self.assertEqual(response.data, {'tags': []})
        self.assert_queries(('in (?)', [tag_name]))

    def test_tag_files_bind_tag_and_linked_row_ids(self):
        get_view = apis.MetadataTagFiles()
        post_view = apis.MetadataTagsFiles()
        tag_ids = [self.quoted_id, 'another-tag']
        self.request.data = {'tags_ids': tag_ids}
        linked_rows = [{}, {'row_id': self.quoted_id}, {'row_id': 'another-record'}]
        view_methods = (
            (get_view.get, (self.quoted_id,), ('WHERE `_id` = ?', [self.quoted_id]), {'metadata': [], 'results': []}),
            (post_view.post, (), ('in (?, ?)', tag_ids), []),
        )
        for method, args, tag_query, empty_response in view_methods:
            for rows in (linked_rows, [{}]):
                with self.subTest(method=method.__name__, rows=rows):
                    self.api.query_rows.reset_mock()
                    self.api.query_rows.side_effect = [
                        {'results': [{TAGS_TABLE.columns.file_links.name: rows}]},
                        {'results': []},
                    ]

                    response = method(self.request, self.repo_id, *args)

                    self.assertEqual(response.status_code, 200)
                    if rows == linked_rows:
                        self.assert_queries(tag_query, ('IN (?, ?)', [self.quoted_id, 'another-record']))
                    else:
                        self.assertEqual(response.data, empty_response)
                        self.assert_queries(tag_query)

    def test_tag_files_get_accepts_null_file_links(self):
        self.api.query_rows.return_value = {'results': [{TAGS_TABLE.columns.file_links.name: None}]}

        response = apis.MetadataTagFiles().get(self.request, self.repo_id, self.quoted_id)

        self.assertEqual(response.data, {'metadata': [], 'results': []})
        self.assert_queries(('WHERE `_id` = ?', [self.quoted_id]))

    def test_merge_and_export_tags_bind_tag_ids(self):
        self.api.get_metadata.return_value = {'tables': [{'id': 'tags', 'name': TAGS_TABLE.name}]}
        self.request.data = {'target_tag_id': 'target-tag', 'merged_tags_ids': [self.quoted_id]}
        apis.MetadataMergeTags().post(self.request, self.repo_id)
        self.assert_queries(('in (?, ?)', ['target-tag', self.quoted_id]))

        self.api.query_rows.reset_mock()
        self.request.data = {'tags_ids': [self.quoted_id, 'another-tag']}
        response = apis.MetadataExportTags().post(self.request, self.repo_id)
        self.assertEqual(response.status_code, 200)
        self.assert_queries(('in (?, ?)', self.request.data['tags_ids']))

    def test_import_tags_binds_quoted_names_and_skips_empty_lists(self):
        view = apis.MetadataImportTags()
        tag_names = ['A "quoted" name', 'Another name']

        self.assertEqual(view._get_existing_tags(self.api, [], TAGS_TABLE), [])
        self.api.query_rows.assert_not_called()
        view._get_existing_tags(self.api, tag_names, TAGS_TABLE)
        self.assert_queries(('in (?, ?)', tag_names))

    def test_tag_handlers_reject_empty_and_non_list_inputs(self):
        cases = (
            (apis.MetadataTags(), 'tags_data'),
            (apis.MetadataTagsFiles(), 'tags_ids'),
            (apis.MetadataMergeTags(), 'merged_tags_ids'),
            (apis.MetadataExportTags(), 'tags_ids'),
        )
        for view, key in cases:
            for value in ([], 'not a list'):
                with self.subTest(view=type(view).__name__, value=value):
                    self.request.data = {'target_tag_id': 'target-tag', key: value}
                    self.assertEqual(view.post(self.request, self.repo_id).status_code, 400)
        self.api.query_rows.assert_not_called()

    def test_create_and_update_views_reject_invalid_filter_conjunction(self):
        view = apis.MetadataViews()
        for method, key in ((view.post, 'data'), (view.put, 'view_data')):
            for value in ('invalid', ' ', 1, None):
                with self.subTest(method=method.__name__, value=value):
                    self.request.data = {'name': 'View', 'view_id': 'view', key: {'filter_conjunction': value}}
                    response = method(self.request, self.repo_id)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.data, {'error_msg': 'filter_conjunction invalid.'})

    @patch.object(apis, 'check_folder_permission', return_value='rw')
    def test_create_and_update_views_accept_valid_filter_conjunction(self, _permission):
        view = apis.MetadataViews()
        view_data = {'filter_conjunction': ' Or '}
        manager = apis.RepoMetadataViews.objects
        with patch.object(manager, 'add_view', return_value=view_data) as add_view:
            self.request.data = {'name': 'View', 'data': view_data}
            self.assertEqual(view.post(self.request, self.repo_id).status_code, 200)
            add_view.assert_called_once_with(self.repo_id, 'View', 'table', view_data, None)
        with patch.object(manager, 'update_view') as update_view:
            self.request.data = {'view_id': 'view', 'view_data': view_data}
            self.assertEqual(view.put(self.request, self.repo_id).status_code, 200)
            update_view.assert_called_once_with(self.repo_id, 'view', view_data)

    @patch.object(apis, 'list_metadata_view_records', side_effect=SQLGeneratorOptionInvalidError('Invalid filter'))
    def test_list_records_returns_400_for_invalid_query_options(self, _list_records):
        self.request.GET = {'view_id': 'view'}

        response = apis.MetadataRecords().get(self.request, self.repo_id)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {'error_msg': 'Invalid filter'})

    @patch.object(via_repo_token, 'list_metadata_view_records', side_effect=SQLGeneratorOptionInvalidError('Invalid filter'))
    def test_list_records_with_repo_token_returns_400_for_invalid_query_options(self, _list_records):
        self.request.GET = {'view_id': 'view'}
        self.request.repo_api_token_obj = SimpleNamespace(repo_id=self.repo_id, generated_by='user')

        response = via_repo_token.ViaRepoMetadataRecords().get(self.request)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {'error_msg': 'Invalid filter'})
