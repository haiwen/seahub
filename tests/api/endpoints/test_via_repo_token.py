from _sha1 import sha1

import hmac
import os

import json
import uuid
from unittest.mock import Mock, patch

from django.urls import reverse
from seaserv import seafile_api

from seahub.api2.models import Token, TokenV2
from seahub.ocm.models import OCMShare
from seahub.repo_api_tokens.models import RepoAPITokens
# Face recognition has been removed. Keep the related tests below commented out
# until legacy metadata cleanup needs to be tested again.
# from seahub.repo_metadata.models import RepoMetadataViews
from seahub.test_utils import BaseTestCase


class ViaRepoDirTest(BaseTestCase):

    def _create_repo_api_token_obj(self, app_name, permission):
        username = self.user.username
        return RepoAPITokens.objects.create_token(app_name, self.repo_id, username, permission=permission)

    def setUp(self):
        self.login_as(self.user)

        self.repo_id = self.repo.id

        self.file_path = self.file
        self.file_name = os.path.basename(self.file_path.rstrip('/'))

        self.folder_path = self.folder
        self.folder_name = os.path.basename(self.folder_path)

        self.r_app_name, permission = 'app_name', 'r'
        self.repo_r_api_token_obj = self._create_repo_api_token_obj(self.r_app_name, permission)
        self.rw_app_name, permission = 'rw_app_name', 'rw'
        self.repo_rw_api_token_obj = self._create_repo_api_token_obj(self.rw_app_name, permission)

        self.url = reverse('via-repo-dir')
        self.logout()

    def tearDown(self):
        RepoAPITokens.objects.filter(repo_id=self.repo_id).delete()
        self.remove_repo(self.repo_id)

    def test_read_repo_from_valid_token(self):
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        resp = self.client.get(self.url, **headers)
        json_resp = json.loads(resp.content)

        self.assertEqual(200, resp.status_code)
        assert len(json_resp['dirent_list']) == 2
        assert self.folder_name == json_resp['dirent_list'][0]['name']
        assert self.file_name == json_resp['dirent_list'][1]['name']
        assert len(json_resp['dirent_list'][1]['modifier_name']) > 0
        assert len(json_resp['dirent_list'][1]['modifier_contact_email']) > 0

    def test_read_repo_from_invalid_token(self):
        unique = str(uuid.uuid4())
        token = hmac.new(unique.encode('utf-8'), digestmod=sha1).hexdigest()
        headers = {'HTTP_AUTHORIZATION': 'token ' + token}
        resp = self.client.get(self.url, **headers)
        self.assertEqual(401, resp.status_code)
        self.assertEqual({'detail': 'Token inactive or deleted'}, resp.json())

    def test_dir_listing_includes_repo_fields_and_integer_mtime(self):
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        for recursive in ('0', '1'):
            with self.subTest(recursive=recursive):
                response = self.client.get(self.url, {'recursive': recursive}, **headers)

                self.assertEqual(200, response.status_code)
                result = response.json()
                self.assertEqual(self.repo_id, result['repo_id'])
                self.assertEqual(self.repo.repo_name, result['repo_name'])
                self.assertFalse(result['encrypted'])
                self.assertEqual(
                    {self.folder_name, self.file_name},
                    {entry['name'] for entry in result['dirent_list']},
                )
                for entry in result['dirent_list']:
                    self.assertIs(type(entry['mtime']), int)

    def test_repo_info_includes_encrypted(self):
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        response = self.client.get(reverse('via-fetch-repo'), **headers)

        self.assertEqual(200, response.status_code)
        self.assertFalse(response.json()['encrypted'])

    @patch('seahub.api2.authentication.ENABLE_OCM', True)
    def test_ocm_directory_preserves_legacy_response_for_encrypted_repo(self):
        repo = self.enc_repo
        self.addCleanup(self.remove_repo, repo.id)
        share = OCMShare.objects.add(
            str(uuid.uuid4()), self.user.username, 'partner@example.com',
            'https://peer.example.com', repo.id, repo.repo_name, 'r')
        headers = {'HTTP_AUTHORIZATION': 'token ' + share.shared_secret}

        for recursive in ('0', '1'):
            with self.subTest(recursive=recursive):
                response = self.client.get(self.url, {'recursive': recursive}, **headers)

                self.assertEqual(200, response.status_code)
                result = response.json()
                self.assertNotIn('repo_id', result)
                self.assertNotIn('encrypted', result)
                self.assertTrue(result['dirent_list'])
                self.assertTrue(all(isinstance(entry['mtime'], str) for entry in result['dirent_list']))

    def test_repo_token_rejected_by_account_api(self):
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        response = self.client.get('/api2/account/info/', **headers)

        self.assertEqual(401, response.status_code)
        self.assertEqual(
            {'detail': 'Repo API token cannot be used for account API. Please use /api/v2.1/via-repo-token/ endpoints.'},
            response.json(),
        )

    def test_account_tokens_rejected_by_repo_api(self):
        tokens = (
            Token.objects.get_or_create(user=self.user.username)[0],
            TokenV2.objects.create(user=self.user.username, platform='linux', device_id='test-device'),
        )
        for token in tokens:
            with self.subTest(token_type=type(token).__name__):
                response = self.client.get(self.url, HTTP_AUTHORIZATION='Token ' + token.key)

                self.assertEqual(401, response.status_code)
                self.assertEqual(
                    {'detail': 'Account token cannot be used for via-repo-token API. Please use a repo API token.'},
                    response.json(),
                )

    def test_legacy_token_for_encrypted_repo_still_works(self):
        token = RepoAPITokens.objects.create_token(
            'legacy-app', self.enc_repo.id, self.user.username, permission='rw')
        self.addCleanup(self.remove_repo, self.enc_repo.id)
        headers = {'HTTP_AUTHORIZATION': 'token ' + token.token}
        response = self.client.get(reverse('via-fetch-repo'), **headers)
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.enc_repo.id, response.json()['repo_id'])
        self.assertTrue(response.json()['encrypted'])

    @patch('seahub.api2.endpoints.internal_api.is_valid_internal_jwt', return_value=True)
    def test_internal_file_access_accepts_legacy_token_for_encrypted_repo(self, _):
        token = RepoAPITokens.objects.create_token(
            'legacy-app', self.enc_repo.id, self.user.username, permission='rw')
        self.addCleanup(self.remove_repo, self.enc_repo.id)
        url = reverse('api-v2.1-internal-check-file-op-access', args=[self.enc_repo.id])

        response = self.client.post(url, {'path': '/test.txt', 'op': 'download', 'token': token.token})

        self.assertEqual(200, response.status_code)
        self.assertEqual({'user': token.app_name}, response.json())

    def test_mkdir_repo_from_valid_r_token(self):
        data = {
            'operation': 'mkdir',
        }
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        url = self.url + '?path=/new'
        resp = self.client.post(url, data=data, **headers)
        self.assertEqual(403, resp.status_code)

    def test_mkdir_repo_from_valid_rw_token(self):
        data = {
            'operation': 'mkdir',
        }
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_rw_api_token_obj.token}
        url = self.url + '?path=/new'
        resp = self.client.post(url, data=data, **headers)
        self.assertEqual(200, resp.status_code)


class ViaRepoBatchTest(BaseTestCase):

    def _create_repo_api_token_obj(self, app_name, permission):
        return RepoAPITokens.objects.create_token(
            app_name, self.repo_id, self.user.username, permission=permission)

    def setUp(self):
        self.login_as(self.user)
        self.repo_id = self.repo.id

        self.file_name = os.path.basename(self.file)
        self.folder_path = self.folder
        self.folder_name = os.path.basename(self.folder_path)
        self.nested_file_name = 'nested.txt'
        self.nested_file_path = self.create_file(
            repo_id=self.repo_id,
            parent_dir=self.folder_path + '/',
            filename=self.nested_file_name,
            username=self.user.username)

        self.dst_folder_path = self.create_folder(
            repo_id=self.repo_id,
            parent_dir='/',
            dirname='dst',
            username=self.user.username)

        self.read_token = self._create_repo_api_token_obj('read-app', 'r')
        self.write_token = self._create_repo_api_token_obj('write-app', 'rw')
        self.logout()

    def tearDown(self):
        RepoAPITokens.objects.filter(repo_id=self.repo_id).delete()
        self.remove_repo(self.repo_id)

    @staticmethod
    def _auth_header(token):
        return {'HTTP_AUTHORIZATION': 'token ' + token.token}

    def test_batch_move_rejects_read_only_token(self):
        data = {
            'src_parent_dir': '/',
            'src_dirents': [self.file_name],
            'dst_parent_dir': self.dst_folder_path,
        }

        resp = self.client.post(
            reverse('via-repo-token-move'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.read_token))

        self.assertEqual(403, resp.status_code)
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNone(seafile_api.get_file_id_by_path(
            self.repo_id, self.dst_folder_path + '/' + self.file_name))

    def test_batch_move_allows_read_write_token(self):
        data = {
            'src_parent_dir': '/',
            'src_dirents': [self.file_name],
            'dst_parent_dir': self.dst_folder_path,
        }

        resp = self.client.post(
            reverse('via-repo-token-move'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.write_token))

        self.assertEqual(200, resp.status_code)
        self.assertIsNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNotNone(seafile_api.get_file_id_by_path(
            self.repo_id, self.dst_folder_path + '/' + self.file_name))

    def test_batch_move_rejects_read_write_token_on_read_only_repo(self):
        seafile_api.set_repo_status(self.repo_id, 1)
        data = {
            'src_parent_dir': '/',
            'src_dirents': [self.file_name],
            'dst_parent_dir': self.dst_folder_path,
        }

        resp = self.client.post(
            reverse('via-repo-token-move'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.write_token))

        self.assertEqual(403, resp.status_code)
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNone(seafile_api.get_file_id_by_path(
            self.repo_id, self.dst_folder_path + '/' + self.file_name))

    def test_batch_copy_rejects_read_only_token(self):
        data = {
            'src_parent_dir': '/',
            'src_dirents': [self.file_name],
            'dst_parent_dir': self.dst_folder_path,
        }

        resp = self.client.post(
            reverse('via-repo-token-copy'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.read_token))

        self.assertEqual(403, resp.status_code)
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNone(seafile_api.get_file_id_by_path(
            self.repo_id, self.dst_folder_path + '/' + self.file_name))

    def test_batch_copy_allows_read_write_token(self):
        data = {
            'src_parent_dir': '/',
            'src_dirents': [self.file_name],
            'dst_parent_dir': self.dst_folder_path,
        }

        resp = self.client.post(
            reverse('via-repo-token-copy'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.write_token))

        self.assertEqual(200, resp.status_code)
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNotNone(seafile_api.get_file_id_by_path(
            self.repo_id, self.dst_folder_path + '/' + self.file_name))

    def test_batch_delete_rejects_read_only_token(self):
        data = {
            'parent_dir': '/',
            'dirents': [self.file_name, self.folder_name],
        }

        resp = self.client.delete(
            reverse('via-repo-token-delete'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.read_token))

        self.assertEqual(403, resp.status_code)
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNotNone(
            seafile_api.get_dir_id_by_path(self.repo_id, self.folder_path))
        self.assertIsNotNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.nested_file_path))

    def test_batch_delete_allows_read_write_token(self):
        data = {
            'parent_dir': '/',
            'dirents': [self.file_name, self.folder_name],
        }

        resp = self.client.delete(
            reverse('via-repo-token-delete'),
            json.dumps(data),
            'application/json',
            **self._auth_header(self.write_token))

        self.assertEqual(200, resp.status_code)
        self.assertIsNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.file))
        self.assertIsNone(
            seafile_api.get_dir_id_by_path(self.repo_id, self.folder_path))
        self.assertIsNone(
            seafile_api.get_file_id_by_path(self.repo_id, self.nested_file_path))


class ViaUploadLinkTest(BaseTestCase):

    def _create_repo_api_token_obj(self, app_name, permission):
        username = self.user.username
        return RepoAPITokens.objects.create_token(app_name, self.repo_id, username, permission=permission)

    def setUp(self):
        self.login_as(self.user)
        repo_id = self.create_repo(name='test-repo',
                                   desc='',
                                   username=self.user.username,
                                   passwd=None)

        self.repo_id = repo_id
        self.folder_name = os.path.basename(self.create_folder(repo_id=self.repo_id,
                                                               parent_dir='/',
                                                               dirname='folder',
                                                               username='test@test.com'))
        self.file_name = os.path.basename(self.create_file(repo_id=self.repo_id,
                                                           parent_dir='/',
                                                           filename='test.txt',
                                                           username='test@test.com'))

        self.r_app_name, permission = 'app_name', 'r'
        self.repo_r_api_token_obj = self._create_repo_api_token_obj(self.r_app_name, permission)
        self.rw_app_name, permission = 'rw_app_name', 'rw'
        self.repo_rw_api_token_obj = self._create_repo_api_token_obj(self.rw_app_name, permission)

        self.url = reverse('via-upload-link')
        self.logout()

    def tearDown(self):
        RepoAPITokens.objects.filter(repo_id=self.repo_id).delete()
        self.remove_repo(self.repo_id)

    def test_get_upload_link_from_r_token(self):
        data = {
            'path': '/',
        }
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_r_api_token_obj.token}
        resp = self.client.get(self.url, data=data, **headers)
        self.assertEqual(403, resp.status_code)

    def test_get_upload_link_from_rw_token(self):
        data = {
            'path': '/',
        }
        headers = {'HTTP_AUTHORIZATION': 'token ' + self.repo_rw_api_token_obj.token}
        resp = self.client.get(self.url, data=data, **headers)
        self.assertEqual(200, resp.status_code)
        assert resp.content

    def test_encrypted_repo_rejects_upload_link_from_rw_repo_token(self):
        repo_id = self.enc_repo.id
        self.addCleanup(self.remove_repo, repo_id)
        token = RepoAPITokens.objects.create_token('upload-app', repo_id, self.user.username, permission='rw')

        response = self.client.get(self.url, {'path': '/'}, HTTP_AUTHORIZATION='Token ' + token.token)

        self.assertEqual(403, response.status_code)
        self.assertEqual(
            {'error_msg': 'Cannot get an upload link for an encrypted library using a repo API token.'},
            response.json(),
        )

    @patch('seahub.api2.authentication.ENABLE_OCM', True)
    def test_encrypted_repo_preserves_upload_link_from_rw_ocm_share(self):
        repo = self.enc_repo
        self.addCleanup(self.remove_repo, repo.id)
        share = OCMShare.objects.add(
            str(uuid.uuid4()), self.user.username, 'partner@example.com',
            'https://peer.example.com', repo.id, repo.repo_name, 'rw')

        response = self.client.get(self.url, {'path': '/', 'from': 'web'},
                                   HTTP_AUTHORIZATION='Token ' + share.shared_secret)

        self.assertEqual(200, response.status_code)
        self.assertTrue(response.json())


class ViaRepoSdocToMarkdownTest(BaseTestCase):

    def setUp(self):
        self.repo_id = self.repo.id
        self.file_path = self.create_file(
            repo_id=self.repo_id,
            parent_dir='/',
            filename='document.sdoc',
            username=self.user.username,
        )
        self.read_token = RepoAPITokens.objects.create_token(
            'sdoc-app', self.repo_id, self.user.username, permission='r')
        self.url = reverse('via-sdoc-to-markdown')
        self.logout()

    def tearDown(self):
        RepoAPITokens.objects.filter(repo_id=self.repo_id).delete()
        self.remove_repo(self.repo_id)

    def _auth_header(self, token=None):
        token = token or self.read_token
        return {'HTTP_AUTHORIZATION': 'token ' + token.token}

    @patch('seahub.api2.endpoints.via_repo_token.sdoc_export_to_md')
    @patch('seahub.api2.endpoints.via_repo_token.convert_file_token', return_value='file-token')
    @patch('seahub.api2.endpoints.via_repo_token.get_seadoc_file_uuid', return_value='doc-uuid')
    def test_get_converts_sdoc_to_markdown(self, get_doc_uuid, convert_token, export):
        export.return_value = Mock(ok=True, content=b'# Markdown', text='')
        resp = self.client.get(
            self.url,
            {'path': self.file_path},
            HTTP_ACCEPT='text/markdown',
            **self._auth_header(),
        )

        self.assertEqual(200, resp.status_code)
        self.assertEqual(b'# Markdown', resp.content)
        self.assertEqual('text/markdown; charset=utf-8', resp['Content-Type'])
        get_doc_uuid.assert_called_once()
        convert_token.assert_called_once()
        export.assert_called_once_with(self.file_path, 'doc-uuid', 'file-token', 'sdoc', 'md')

    def test_get_rejects_missing_path(self):
        resp = self.client.get(self.url, **self._auth_header())

        self.assertEqual(400, resp.status_code)

    def test_get_rejects_non_sdoc_path(self):
        resp = self.client.get(
            self.url,
            {'path': '/document.txt'},
            HTTP_ACCEPT='text/markdown',
            **self._auth_header(),
        )

        self.assertEqual(400, resp.status_code)
        self.assertEqual('application/json', resp['Content-Type'].split(';')[0])

    def test_get_requires_repo_read_permission(self):
        no_permission_token = RepoAPITokens.objects.create_token(
            'no-permission-app', self.repo_id, self.user.username, permission='')
        resp = self.client.get(
            self.url, {'path': self.file_path}, **self._auth_header(no_permission_token))

        self.assertEqual(403, resp.status_code)

    @patch('seahub.api2.endpoints.via_repo_token.sdoc_export_to_md')
    @patch('seahub.api2.endpoints.via_repo_token.convert_file_token', return_value='file-token')
    @patch('seahub.api2.endpoints.via_repo_token.get_seadoc_file_uuid', return_value='doc-uuid')
    def test_get_returns_error_when_conversion_fails(self, get_doc_uuid, convert_token, export):
        export.return_value = Mock(ok=False, content=b'', text='conversion failed')
        resp = self.client.get(self.url, {'path': self.file_path}, **self._auth_header())

        self.assertEqual(500, resp.status_code)


# class ViaRepoMetadataViewsTest(BaseTestCase):
#
#     def setUp(self):
#         self.login_as(self.user)
#         self.repo_id = self.create_repo(
#             name='test-repo',
#             desc='',
#             username=self.user.username,
#             passwd=None,
#         )
#         self.client.put(reverse('api-v2.1-metadata', args=[self.repo_id]))
#
#         metadata_views = RepoMetadataViews.objects.get(repo_id=self.repo_id)
#         view_details = json.loads(metadata_views.details)
#         view_details['views'].append({
#             '_id': '_legacy_face_recognition',
#             'name': 'People',
#             'type': 'face_recognition',
#         })
#         view_details['navigation'].append({
#             '_id': '_legacy_face_recognition',
#             'type': 'view',
#         })
#         metadata_views.details = json.dumps(view_details)
#         metadata_views.save(update_fields=['details'])
#
#         self.read_token = RepoAPITokens.objects.create_token(
#             'read-app', self.repo_id, self.user.username, permission='r')
#         self.write_token = RepoAPITokens.objects.create_token(
#             'write-app', self.repo_id, self.user.username, permission='rw')
#         self.url = reverse('via-repo-token-metadata-views')
#         self.logout()
#
#     def tearDown(self):
#         RepoAPITokens.objects.filter(repo_id=self.repo_id).delete()
#         self.remove_repo(self.repo_id)
#
#     def test_get_hides_legacy_face_recognition_view(self):
#         headers = {'HTTP_AUTHORIZATION': 'token ' + self.read_token.token}
#         resp = self.client.get(self.url, **headers)
#         self.assertEqual(200, resp.status_code)
#
#         result = json.loads(resp.content)
#         self.assertNotIn('_legacy_face_recognition', [view['_id'] for view in result['views']])
#         self.assertNotIn('_legacy_face_recognition', [item['_id'] for item in result['navigation']])
#
#     def test_get_legacy_face_recognition_view_detail(self):
#         headers = {'HTTP_AUTHORIZATION': 'token ' + self.read_token.token}
#         url = reverse('via-repo-token-metadata-views-detail', args=['_legacy_face_recognition'])
#         resp = self.client.get(url, **headers)
#         self.assertEqual(404, resp.status_code)
#
#     def test_post_rejects_face_recognition_view(self):
#         headers = {'HTTP_AUTHORIZATION': 'token ' + self.write_token.token}
#         resp = self.client.post(self.url, {
#             'name': 'People',
#             'type': 'face_recognition',
#         }, **headers)
#         self.assertEqual(400, resp.status_code)
#
#     def test_put_rejects_legacy_face_recognition_view(self):
#         headers = {'HTTP_AUTHORIZATION': 'token ' + self.write_token.token}
#         resp = self.client.put(self.url, {
#             'view_id': '_legacy_face_recognition',
#             'view_data': {'name': 'People 2'},
#         }, **headers)
#         self.assertEqual(400, resp.status_code)
#
#     def test_duplicate_face_recognition_view(self):
#         headers = {'HTTP_AUTHORIZATION': 'token ' + self.write_token.token}
#         url = reverse('via-repo-token-metadata-duplicate-views')
#         resp = self.client.post(url, {'view_id': '_legacy_face_recognition'}, **headers)
#         self.assertEqual(400, resp.status_code)
