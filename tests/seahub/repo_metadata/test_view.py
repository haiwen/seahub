import os
import json
import time
from unittest.mock import patch

from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from seahub.repo_metadata.models import RepoMetadata, RepoMetadataViews
from seahub.test_utils import BaseTestCase

from seaserv import seafile_api


class MetadataManagerTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None))
        self.repo_id = self.repo.id
        self.management_url = reverse('api-v2.1-metadata', args=[self.repo_id])

    def test_get_metadata_manage(self):
        resp = self.client.get(self.management_url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertFalse(json_resp['enabled'])
        self.assertNotIn('tags_lang', json_resp)
    
    def test_put_metadata_manage(self):
        resp = self.client.put(self.management_url)
        self.assertEqual(200, resp.status_code)

        metadata = RepoMetadata.objects.get(repo_id=self.repo_id)
        self.assertTrue(metadata.enabled)

    def test_delete_metadata_manage(self):
        self.client.put(self.management_url)
        resp = self.client.delete(self.management_url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

        metadata = RepoMetadata.objects.get(repo_id=self.repo_id)
        self.assertFalse(metadata.enabled)

    # Face recognition has been removed. Keep the related tests below commented
    # out until legacy metadata cleanup needs to be tested again.
    # def test_face_recognition_is_not_exposed(self):
    #     self.client.put(self.management_url)
    #     metadata = RepoMetadata.objects.get(repo_id=self.repo_id)
    #     metadata.face_recognition_enabled = True
    #     metadata.save(update_fields=['face_recognition_enabled'])
    #     metadata_views = RepoMetadataViews.objects.get(repo_id=self.repo_id)
    #     view_details = json.loads(metadata_views.details)
    #     view_details['views'].append({
    #         '_id': '_legacy_face_recognition',
    #         'name': 'People',
    #         'type': 'face_recognition',
    #     })
    #     view_details['navigation'].append({
    #         '_id': '_legacy_face_recognition',
    #         'type': 'view',
    #     })
    #     metadata_views.details = json.dumps(view_details)
    #     metadata_views.save(update_fields=['details'])

    #     resp = self.client.get(self.management_url)
    #     self.assertEqual(200, resp.status_code)
    #     json_resp = json.loads(resp.content)
    #     self.assertFalse(json_resp['face_recognition_enabled'])

    #     with self.assertRaises(NoReverseMatch):
    #         reverse('api-v2.1-metadata-face-recognition', args=[self.repo_id])

    #     views_url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
    #     resp = self.client.get(views_url)
    #     json_resp = json.loads(resp.content)
    #     self.assertNotIn('_legacy_face_recognition', [view['_id'] for view in json_resp['views']])
    #     self.assertNotIn('_legacy_face_recognition', [item['_id'] for item in json_resp['navigation']])

    #     resp = self.client.post(views_url, {
    #         'name': 'People',
    #         'type': 'face_recognition',
    #     })
    #     self.assertEqual(400, resp.status_code)


class EncryptedRepoMetadataTest(BaseTestCase):

    read_endpoints = (
        ('get', 'api-v2.1-metadata'),
        ('get', 'api-v2.1-metadata-records'),
        ('get', 'api-v2.1-metadata-views'),
        ('get', 'api-v2.1-metadata-tags'),
        ('post', 'api-v2.1-metadata-tags'),
        ('get', 'api-v2.1-metadata-statistics'),
    )
    write_endpoints = (
        ('put', 'api-v2.1-metadata'),
        ('put', 'api-v2.1-metadata-details-settings'),
        ('put', 'api-v2.1-metadata-global-hidden-columns'),
        ('put', 'api-v2.1-metadata-tags-status'),
        ('post', 'api-v2.1-metadata-summary-status'),
        ('put', 'api-v2.1-metadata-records'),
        ('post', 'api-v2.1-metadata-columns'),
        ('post', 'api-v2.1-metadata-views'),
        ('delete', 'api-v2.1-metadata-views'),
        ('post', 'api-v2.1-metadata-migrate-tags'),
    )

    def setUp(self):
        self.repo_id = self.create_repo(
            name='test-encrypted-metadata', desc='',
            username=self.admin.username, passwd='test-password',
        )
        self.management_url = reverse('api-v2.1-metadata', args=[self.repo_id])

    def tearDown(self):
        self.remove_repo(self.repo_id)

    def assert_metadata_forbidden(self, endpoints, error_msg):
        for method, name in endpoints:
            with self.subTest(method=method, endpoint=name):
                url = reverse(name, args=[self.repo_id])
                response = getattr(self.client, method)(url)

                self.assertEqual(403, response.status_code)
                self.assertEqual({'error_msg': error_msg}, response.json())

    def test_encrypted_repo_rejects_metadata_requests_from_owner(self):
        self.login_as(self.admin)
        self.assert_metadata_forbidden(
            self.read_endpoints + self.write_endpoints,
            'Encrypted library does not support metadata.',
        )

    def test_user_without_repo_access_gets_permission_denied(self):
        self.login_as(self.user)
        self.assert_metadata_forbidden(
            self.read_endpoints + self.write_endpoints,
            'Permission denied.',
        )

    def test_read_only_user_can_only_reach_encrypted_check_for_read_endpoints(self):
        seafile_api.share_repo(self.repo_id, self.admin.username, self.user.username, 'r')
        self.login_as(self.user)
        self.assert_metadata_forbidden(
            self.read_endpoints,
            'Encrypted library does not support metadata.',
        )
        self.assert_metadata_forbidden(self.write_endpoints, 'Permission denied.')

    def test_unauthenticated_request_fails_before_encrypted_repo_check(self):
        with patch('seahub.repo_metadata.apis.seafile_api.get_repo') as get_repo:
            response = self.client.get(self.management_url)

        self.assertEqual(403, response.status_code)
        self.assertIn('detail', response.json())
        get_repo.assert_not_called()

    @patch('seahub.repo_metadata.apis.MetadataServerAPI')
    def test_encrypted_repo_allows_only_repo_admin_to_delete_legacy_metadata(self, metadata_server_api):
        metadata = RepoMetadata.objects.create(
            repo_id=self.repo_id, enabled=True, tags_enabled=True,
            face_recognition_enabled=False, summary_enabled=False, ocr_enabled=False,
        )
        RepoMetadataViews.objects.add_view(self.repo_id, 'All files', 'table')
        seafile_api.share_repo(self.repo_id, self.admin.username, self.user.username, 'r')

        self.login_as(self.user)
        response = self.client.put(self.management_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual({'error_msg': 'Permission denied.'}, response.json())

        response = self.client.delete(self.management_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual({'error_msg': 'Permission denied.'}, response.json())
        metadata_server_api.assert_not_called()

        self.logout()
        self.login_as(self.admin)
        response = self.client.put(self.management_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual({'error_msg': 'Encrypted library does not support metadata.'}, response.json())

        response = self.client.delete(self.management_url)

        self.assertEqual(200, response.status_code)
        metadata_server_api.return_value.delete_base.assert_called_once_with()
        metadata.refresh_from_db()
        self.assertFalse(metadata.enabled)
        self.assertFalse(metadata.tags_enabled)
        self.assertFalse(RepoMetadataViews.objects.filter(repo_id=self.repo_id).exists())


class MetadataAISummaryStatusTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo_id = self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None,
        )
        self.url = reverse('api-v2.1-metadata-summary-status', args=[self.repo_id])
        self.metadata = RepoMetadata.objects.enable_metadata_and_tags(self.repo_id)
        self.metadata.summary_enabled = True
        self.metadata.ai_summary_indexed_at = timezone.now()
        self.metadata.save(update_fields=['summary_enabled', 'ai_summary_indexed_at'])

    @patch('seahub.repo_metadata.apis.EMBEDDING_MODEL_CONFIGURED', True)
    @patch('seahub.repo_metadata.apis.HAS_FILE_SEASEARCH', True)
    @patch('seahub.repo_metadata.apis.MetadataServerAPI')
    def test_get_ai_summary_status(self, mock_metadata_server_api, mock_has_file_seasearch, mock_embedding_model_configured):
        status_cases = {
            '': ('pending', 'completed'),
            'in_summary': ('crawling', 'pending'),
            'indexing': ('completed', 'crawling'),
            'summary_failed': ('failed', 'pending'),
            'index_failed': ('completed', 'failed'),
        }

        for processing_status, expected_statuses in status_cases.items():
            self.metadata.ai_processing_status = processing_status
            self.metadata.save(update_fields=['ai_processing_status'])
            mock_metadata_server_api.return_value.query_rows.side_effect = [
                {'results': [{'_suffix': 'PDF', 'count': 5}, {'_suffix': 'xlsx', 'count': 2}]},
                {'results': [{'_suffix': 'PDF', 'count': 4}, {'_suffix': 'xlsx', 'count': 2}]},
                {'results': [{'_suffix': 'PDF', 'count': 3}, {'_suffix': 'xlsx', 'count': 2}]},
            ]

            response = self.client.get(self.url)
            self.assertEqual(200, response.status_code)
            result = json.loads(response.content)
            self.assertTrue(result['enabled'])
            self.assertTrue(result['index_enabled'])
            self.assertEqual(5, result['total_files'])
            self.assertEqual(4, result['summary']['processed_count'])
            self.assertEqual(3, result['index']['indexed_count'])
            self.assertEqual(expected_statuses[0], result['summary']['status'])
            self.assertEqual(expected_statuses[1], result['index']['status'])
            self.assertTrue(result['latest_index_time'].endswith(('Z', '+00:00')))

        first_query = mock_metadata_server_api.return_value.query_rows.call_args_list[0].args[0]
        self.assertIn('GROUP BY `_suffix`', first_query)
        self.assertNotIn('LOWER(', first_query)

    @patch('seahub.repo_metadata.apis.EMBEDDING_MODEL_CONFIGURED', False)
    @patch('seahub.repo_metadata.apis.HAS_FILE_SEASEARCH', True)
    @patch('seahub.repo_metadata.apis.MetadataServerAPI')
    def test_get_ai_summary_status_without_index(self, mock_metadata_server_api, mock_has_file_seasearch, mock_embedding_model_configured):
        mock_metadata_server_api.return_value.query_rows.side_effect = [
            {'results': [{'_suffix': 'pdf', 'count': 5}]},
            {'results': [{'_suffix': 'pdf', 'count': 4}]},
        ]

        response = self.client.get(self.url)

        self.assertEqual(200, response.status_code)
        result = json.loads(response.content)
        self.assertFalse(result['index_enabled'])
        self.assertNotIn('index', result)

    def test_get_ai_summary_status_when_disabled(self):
        self.metadata.summary_enabled = False
        self.metadata.save(update_fields=['summary_enabled'])

        response = self.client.get(self.url)

        self.assertEqual(409, response.status_code)
        self.assertEqual(
            'The AI summary feature is not enabled for this library.',
            json.loads(response.content)['error_msg'],
        )


class MetadataDetailSettingsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
    
    def test_put_details_settings(self):
        url = reverse('api-v2.1-metadata-details-settings', args=[self.repo_id])
        settings = {'test_key': 'test_value'}
        resp = self.client.put(url, {
            'settings': settings
        }, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

        metadata = RepoMetadata.objects.get(repo_id=self.repo_id)
        saved_settings = json.loads(metadata.details_settings)
        self.assertEqual(saved_settings['test_key'], 'test_value')


class MetadataRecordsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        
        resp = self.client.get(reverse('api-v2.1-metadata-views', args=[self.repo_id]))
        self.view_id = json.loads(resp.content)['navigation'][0]['_id']

    def test_get_records(self):
        url = reverse('api-v2.1-metadata-records', args=[self.repo_id])
        resp = self.client.get(url + f'?view_id={self.view_id}')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('results', json_resp)
        self.assertIn('metadata', json_resp)

    def test_put_records(self):
        url = reverse('api-v2.1-metadata-records', args=[self.repo_id])
        records_data = {
            'records_data': [{
                'record_id': 'test_id',
                'record': {'test_field': 'test_value'}
            }]
        }
        resp = self.client.put(url, records_data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataRecordTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        file_path = self.create_file(repo_id=self.repo_id, parent_dir='/',
            filename='test.txt', username=self.user.username)
        self.file_name = os.path.basename(file_path)

        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        time.sleep(0.2)
    
    def test_get_record(self):
        url = reverse('api-v2.1-metadata-record-info', args=[self.repo_id])
        resp = self.client.get(url + f'?parent_dir=/&file_name={self.file_name}')
        self.assertEqual(200, resp.status_code)
   
    def test_put_record(self):
        url = reverse('api-v2.1-metadata-record-info', args=[self.repo_id])
        data = {
            'parent_dir': '/',
            'file_name': self.file_name,
            'data': {'test_field': 'test_value'}
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataColumnsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        file_path = self.create_file(repo_id=self.repo_id, parent_dir='/',
                            filename='test.txt', username=self.user.username)
        self.file_name = os.path.basename(file_path)
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        time.sleep(0.2)

    def test_post_column(self):
        url = reverse('api-v2.1-metadata-columns', args=[self.repo_id])
        data = {
            'column_name': 'test_column',
            'column_type': 'text'
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('column', json_resp)

    def test_put_column(self):
        url = reverse('api-v2.1-metadata-columns', args=[self.repo_id])
        self.client.post(url, {
            'column_name': 'test_column',
            'column_type': 'text',
            'column_key': 'test_key',
        }, 'application/json')

        data = {
            'column_key': 'test_key',
            'name': 'new_name'
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('column', json_resp)

    def test_delete_column(self):
        url = reverse('api-v2.1-metadata-columns', args=[self.repo_id])
        resp = self.client.post(url, {
            'column_name': 'test_column',
            'column_type': 'text'
        }, 'application/json')
        column_key = json.loads(resp.content)['column']['key']
        
        resp = self.client.delete(url, {
            'column_key': column_key
        }, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataViewsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)

    def test_get_views(self):
        url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('navigation', json_resp)
        self.assertTrue(len(json_resp['navigation']) > 0)

    def test_create_view(self):
        url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        data = {
            'name': 'test_view',
            'type': 'table'
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('view', json_resp)
        self.assertEqual(json_resp['view']['name'], 'test_view')
    
    def test_get_view_detail(self):
        url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.post(url, {
            'name': 'test_view',
            'type': 'table'
        }, 'application/json')
        view_id = json.loads(resp.content)['view']['_id']

        url = reverse('api-v2.1-metadata-views-detail', args=[self.repo_id, view_id])
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual(json_resp['view']['_id'], view_id)

    # def test_get_legacy_face_recognition_view_detail(self):
    #     metadata_views = RepoMetadataViews.objects.get(repo_id=self.repo_id)
    #     view_details = json.loads(metadata_views.details)
    #     view_details['views'].append({
    #         '_id': '_legacy_face_recognition',
    #         'name': 'People',
    #         'type': 'face_recognition',
    #     })
    #     view_details['navigation'].append({
    #         '_id': '_legacy_face_recognition',
    #         'type': 'view',
    #     })
    #     metadata_views.details = json.dumps(view_details)
    #     metadata_views.save(update_fields=['details'])

    #     url = reverse('api-v2.1-metadata-views-detail', args=[self.repo_id, '_legacy_face_recognition'])
    #     resp = self.client.get(url)
    #     self.assertEqual(404, resp.status_code)

    def test_put_view(self):
        url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.post(url, {
            'name': 'test_view',
            'type': 'table'
        }, 'application/json')
        view_id = json.loads(resp.content)['view']['_id']
        
        data = {
            'view_id': view_id,
            'view_data': {'name': 'new_name'}
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

    # def test_put_rejects_face_recognition_view(self):
    #     url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
    #     resp = self.client.post(url, {
    #         'name': 'test_view',
    #         'type': 'table'
    #     }, 'application/json')
    #     view_id = json.loads(resp.content)['view']['_id']

    #     resp = self.client.put(url, {
    #         'view_id': view_id,
    #         'view_data': {'type': 'face_recognition'}
    #     }, 'application/json')
    #     self.assertEqual(400, resp.status_code)

    def test_delete_view(self):
        url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.post(url, {
            'name': 'test_view',
            'type': 'table'
        }, 'application/json')
        view_id = json.loads(resp.content)['view']['_id']
        
        resp = self.client.delete(url, {
            'view_id': view_id
        }, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataViewsDuplicateViewTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        
        views_url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.post(views_url, {
            'name': 'test_view',
            'type': 'table'
        }, 'application/json')
        self.view_id = json.loads(resp.content)['view']['_id']

    def test_duplicate_view(self):
        url = reverse('api-v2.1-metadata-view-duplicate', args=[self.repo_id])
        data = {
            'view_id': self.view_id
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('view', json_resp)
        self.assertNotEqual(json_resp['view']['_id'], self.view_id)
        self.assertTrue(json_resp['view']['name'].startswith('test_view'))

    # def test_duplicate_face_recognition_view(self):
    #     metadata_views = RepoMetadataViews.objects.get(repo_id=self.repo_id)
    #     view_details = json.loads(metadata_views.details)
    #     view_details['views'].append({
    #         '_id': '_legacy_face_recognition',
    #         'name': 'People',
    #         'type': 'face_recognition',
    #     })
    #     view_details['navigation'].append({
    #         '_id': '_legacy_face_recognition',
    #         'type': 'view',
    #     })
    #     metadata_views.details = json.dumps(view_details)
    #     metadata_views.save(update_fields=['details'])

    #     url = reverse('api-v2.1-metadata-view-duplicate', args=[self.repo_id])
    #     resp = self.client.post(url, {'view_id': '_legacy_face_recognition'}, 'application/json')
    #     self.assertEqual(400, resp.status_code)


class MetadataViewsMoveViewTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id

        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        
        views_url = reverse('api-v2.1-metadata-views', args=[self.repo_id])
        resp = self.client.post(views_url, {
            'name': 'source_view',
            'type': 'table'
        }, 'application/json')
        self.source_view_id = json.loads(resp.content)['view']['_id']
        
        resp = self.client.post(views_url, {
            'name': 'target_view',
            'type': 'table'
        }, 'application/json')
        self.target_view_id = json.loads(resp.content)['view']['_id']

    def test_move_view(self):
        url = reverse('api-v2.1-metadata-views-move', args=[self.repo_id])
        data = {
            'source_view_id': self.source_view_id,
            'target_view_id': self.target_view_id
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('navigation', json_resp)


class MetadataExtractFileDetailsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        self.file_name = 'test.txt'
        self.create_file(repo_id=self.repo_id,
                        parent_dir='/',
                        filename=self.file_name,
                        username=self.user.username)
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        time.sleep(0.2)

    def test_extract_file_details(self):
        url = reverse('api-v2.1-metadata-extract-file-details', args=[self.repo_id])
        
        resp = self.client.get(reverse('api-v2.1-metadata-record-info', args=[self.repo_id]) + 
                             f'?parent_dir=/&file_name={self.file_name}')
        obj_id = json.loads(resp.content)['results'][0]['_obj_id']
        
        data = {
            'obj_ids': [obj_id]
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('details', json_resp)

    def test_extract_file_details_with_invalid_obj_ids(self):
        url = reverse('api-v2.1-metadata-extract-file-details', args=[self.repo_id])
        data = {
            'obj_ids': []
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(400, resp.status_code)


class MetadataFoldersTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)

    def test_create_metadata_folders(self):
        url = reverse('api-v2.1-metadata-folders', args=[self.repo_id])
        data = {'name': 'test_folder'}
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('folder', json_resp)

    def test_put_folder(self):
        url = reverse('api-v2.1-metadata-folders', args=[self.repo_id])
        resp = self.client.post(url, {'name': 'test_folder'}, 'application/json')
        folder_id = json.loads(resp.content)['folder']['_id']
        
        data = {
            'folder_id': folder_id,
            'folder_data': {'name': 'new_name'}
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

    def test_delete_folder(self):
        url = reverse('api-v2.1-metadata-folders', args=[self.repo_id])
        resp = self.client.post(url, {'name': 'test_folder'}, 'application/json')
        folder_id = json.loads(resp.content)['folder']['_id']

        data = {'folder_id': folder_id}
        resp = self.client.delete(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataTagsStatusManageTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)

    def test_enable_tags(self):
        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])
        metadata = RepoMetadata.objects.filter(repo_id=self.repo_id).first()
        self.assertEqual(1, metadata.tags_enabled)

    def test_disable_tags(self):
        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)
        
        resp = self.client.delete(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])
        metadata = RepoMetadata.objects.filter(repo_id=self.repo_id).first()
        self.assertEqual(0, metadata.tags_enabled)


class MetadataTagsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)

    def test_create_and_get_tags(self):
        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        tag_name = 'test_tag'
        data = {
                "tags_data": [
                    {
                        "_tag_color": "#FFFCB5",
                        "_tag_name": tag_name
                    }
                ]
            }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertIn('tags', json_resp)
        self.assertEqual(tag_name, json_resp['tags'][0].get('_tag_name'))

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual(1, len(json_resp['results']))

    def test_update_and_delete_tags(self):
        # add tag
        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        tag_name = 'test_tag'
        data = {
                "tags_data": [
                    {
                        "_tag_color": "#FFFCB5",
                        "_tag_name": tag_name
                    }
                ]
            }
        resp = self.client.post(url, data, 'application/json')
        json_resp = json.loads(resp.content)

        # update tag
        tag_id = json_resp['tags'][0].get('_id')
        data = {
                "tags_data": [
                    {
                        "tag_id": tag_id,
                        "tag": {
                            "_tag_color": "#FFFCB5",
                            "_tag_name": "new_tag"
                        }
                    }
                ]
            }
        resp = self.client.put(url, data, 'application/json')
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

        # delete tag
        data = {
            "tag_ids": [
                tag_id
            ]
        }
        resp = self.client.delete(url, data, 'application/json')
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataTagsLinksTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        
        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        data = {
            "tags_data": [
                {
                    "_tag_color": "#FFFCB5",
                    "_tag_name": "parent_tag"
                },
                {
                    "_tag_color": "#FFFCB5", 
                    "_tag_name": "child_tag"
                }
            ]
        }
        resp = self.client.post(url, data, 'application/json')
        tags = json.loads(resp.content)['tags']
        self.parent_tag_id = tags[0]['_id']
        self.child_tag_id = tags[1]['_id']

    def test_create_parent_child_link(self):
        url = reverse('api-v2.1-metadata-tags-links', args=[self.repo_id])
        data = {
            'link_column_key': '_tag_sub_links',
            'row_id_map': {
                self.parent_tag_id: [self.child_tag_id]
            }
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])
    
    def test_update_parent_child_link(self):
        url = reverse('api-v2.1-metadata-tags-links', args=[self.repo_id])
        
        data = {
            'link_column_key': '_tag_sub_links',
            'row_id_map': {
                self.parent_tag_id: [self.child_tag_id]
            }
        }
        self.client.post(url, data, 'application/json')
        
        data = {
            'link_column_key': '_tag_sub_links',
            'row_id_map': {
                self.parent_tag_id: [] 
            }
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])
    
    def test_delete_parent_child_link(self):
        url = reverse('api-v2.1-metadata-tags-links', args=[self.repo_id])
        data = {
            'link_column_key': '_tag_sub_links',
            'row_id_map': {
                self.parent_tag_id: [self.child_tag_id]
            }
        }
        self.client.post(url, data, 'application/json')
        data = {
            'link_column_key': '_tag_sub_links',
            'row_id_map': {
                self.parent_tag_id: [self.child_tag_id]
            }
        }
        resp = self.client.delete(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])


class MetadataFileTagsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id

        self.file_name = 'test.txt'
        self.create_file(repo_id=self.repo_id,
                        parent_dir='/',
                        filename=self.file_name,
                        username=self.user.username)
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        time.sleep(0.2)

        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        data = {
            "tags_data": [
                {
                    "_tag_color": "#FFFCB5",
                    "_tag_name": "test_tag"
                }
            ]
        }
        resp = self.client.post(url, data, 'application/json')
        self.tag = json.loads(resp.content)['tags'][0]

        resp = self.client.get(reverse('api-v2.1-metadata-record-info', args=[self.repo_id]) + 
                             f'?parent_dir=/&file_name={self.file_name}')
        self.record_id = json.loads(resp.content)['results'][0]['_id']

    def test_update_file_tags(self):
        url = reverse('api-v2.1-metadata-file-tags', args=[self.repo_id])
        data = {
            'file_tags_data': [{
                'record_id': self.record_id,
                'tags': [self.tag['_id']]
            }]
        }
        resp = self.client.put(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual([self.record_id], json_resp['success'])
        self.assertEqual([], json_resp['fail'])


class MetadataTagFilesTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        self.file_name = 'test.txt'
        self.create_file(repo_id=self.repo_id,
                        parent_dir='/',
                        filename=self.file_name,
                        username=self.user.username)
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)
        
        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        data = {
            "tags_data": [
                {
                    "_tag_color": "#FFFCB5",
                    "_tag_name": "test_tag"
                }
            ]
        }
        resp = self.client.post(url, data, 'application/json')
        self.tag = json.loads(resp.content)['tags'][0]
        resp = self.client.get(reverse('api-v2.1-metadata-record-info', args=[self.repo_id]) + 
                             f'?parent_dir=/&file_name={self.file_name}')
        if resp.status_code != 200:
            time.sleep(0.2)
            resp = self.client.get(reverse('api-v2.1-metadata-record-info', args=[self.repo_id]) + 
                             f'?parent_dir=/&file_name={self.file_name}')
        self.record_id = json.loads(resp.content)['results'][0]['_id']
        
        url = reverse('api-v2.1-metadata-file-tags', args=[self.repo_id])
        data = {
            'file_tags_data': [{
                'record_id': self.record_id,
                'tags': [self.tag['_id']]
            }]
        }
        self.client.put(url, data, 'application/json')

    def test_get_tag_files(self):
        url = reverse('api-v2.1-metadata-tag-files', args=[self.repo_id, self.tag['_id']])
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual(1, len(json_resp['results']))
        self.assertEqual(self.file_name, json_resp['results'][0]['_name'])
    

class MetadataMergeTagsTest(BaseTestCase):
    def setUp(self):
        self.login_as(self.user)
        self.repo = seafile_api.get_repo(self.create_repo(
            name='test-repo',
            desc='',
            username=self.user.username,
            passwd=None
        ))
        self.repo_id = self.repo.id
        
        url = reverse('api-v2.1-metadata', args=[self.repo_id])
        self.client.put(url)

        url = reverse('api-v2.1-metadata-tags-status', args=[self.repo_id])
        self.client.put(url)

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        data = {
            "tags_data": [
                {
                    "_tag_color": "#FFFCB5",
                    "_tag_name": "target_tag"
                },
                {
                    "_tag_color": "#FFFCB5",
                    "_tag_name": "merge_tag"
                }
            ]
        }
        resp = self.client.post(url, data, 'application/json')
        tags = json.loads(resp.content)['tags']
        self.target_tag_id = tags[0]['_id']
        self.merge_tag_id = tags[1]['_id']

    def test_merge_tags(self):
        url = reverse('api-v2.1-metadata-merge-tags', args=[self.repo_id])
        data = {
            'target_tag_id': self.target_tag_id,
            'merged_tags_ids': [self.merge_tag_id]
        }
        resp = self.client.post(url, data, 'application/json')
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertTrue(json_resp['success'])

        url = reverse('api-v2.1-metadata-tags', args=[self.repo_id])
        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        tag_ids = [tag['_id'] for tag in json_resp['results']]
        self.assertIn(self.target_tag_id, tag_ids)
        self.assertNotIn(self.merge_tag_id, tag_ids)
