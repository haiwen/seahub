from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from PIL import Image
from django.test import SimpleTestCase
from django.urls import reverse
from seahub.api2.endpoints.repos import RepoImageRotateView
from seaserv import seafile_api
from seahub.share.models import CustomSharePermissions
from seahub.test_utils import BaseTestCase
from seahub.base.templatetags.seahub_tags import email2nickname, \
        email2contact_email

class RepoViewTest(BaseTestCase):

    def setUp(self):
        self.user_name = self.user.username
        self.admin_name = self.admin.username
        self.url = reverse('api-v2.1-repo-view', args=[self.repo.id])

    def tearDown(self):
        self.remove_repo()

    def test_can_get(self):

        self.login_as(self.user)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)

        assert json_resp['repo_id'] == self.repo.id
        assert json_resp['repo_name'] == self.repo.name

        assert json_resp['owner_email'] == self.user_name
        assert json_resp['owner_name'] == email2nickname(self.user_name)
        assert json_resp['owner_contact_email'] == email2contact_email(self.user_name)

        assert json_resp['permission'] == 'rw'
        assert json_resp['status'] == 'normal'

        self.assertFalse(json_resp['encrypted'])
        self.assertIsNotNone(json_resp['file_count'])
        self.assertIsNotNone(json_resp['size'])

    def test_can_get_be_shared_repo_info(self):

        # create admin repo
        admin_repo_id = seafile_api.create_repo(name='test-repo', desc='',
            username=self.admin_name, passwd=None)
        admin_repo = seafile_api.get_repo(admin_repo_id)

        # share admin repo to current user
        permission = 'r'
        seafile_api.share_repo(admin_repo_id, self.admin_name,
                self.user_name, permission)

        self.login_as(self.user)

        url = reverse('api-v2.1-repo-view', args=[admin_repo_id])
        resp = self.client.get(url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)

        assert json_resp['repo_id'] == admin_repo.id
        assert json_resp['repo_name'] == admin_repo.name

        assert json_resp['owner_email'] == self.admin_name
        assert json_resp['owner_name'] == email2nickname(self.admin_name)
        assert json_resp['owner_contact_email'] == email2contact_email(self.admin_name)

        assert json_resp['permission'] == permission
        assert json_resp['status'] == 'normal'

        self.assertFalse(json_resp['encrypted'])
        self.assertIsNotNone(json_resp['file_count'])
        self.assertIsNotNone(json_resp['size'])

        self.remove_repo(admin_repo_id)

    def test_get_with_invalid_authentication(self):

        self.login_as(self.admin)

        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_get_with_invalid_permission(self):

        admin_repo_id = seafile_api.create_repo(name='test-repo', desc='',
            username=self.admin_name, passwd=None)

        self.login_as(self.user)

        url = reverse('api-v2.1-repo-view', args=[admin_repo_id])
        resp = self.client.get(url)
        self.assertEqual(403, resp.status_code)

        self.remove_repo(admin_repo_id)

    def test_get_with_invalid_repo(self):

        self.login_as(self.user)

        repo_id = self.repo.id
        invalid_repo_id = repo_id[0:-5] + '12345'

        url = reverse('api-v2.1-repo-view', args=[invalid_repo_id])
        resp = self.client.get(url)
        self.assertEqual(404, resp.status_code)

    def test_delete_with_normal_status(self):

        self.login_as(self.user)

        resp = self.client.delete(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert json_resp == 'success'

    def test_delete_with_read_only_status(self):
        self.login_as(self.user)

        seafile_api.set_repo_status(self.repo.id, 1)

        resp = self.client.delete(self.url)
        self.assertEqual(403, resp.status_code)


class RotateImageResponses:
    @staticmethod
    def _make_image_bytes(image_format='PNG'):
        buf = BytesIO()
        Image.new('RGB', (4, 2), color='red').save(buf, format=image_format)
        return buf.getvalue()

    @staticmethod
    def _download_response(*chunks):
        response = MagicMock(status_code=200)
        response.__enter__.return_value = response
        response.iter_content.return_value = iter(chunks)
        return response


class RepoImageRotateViewTest(RotateImageResponses, BaseTestCase):

    def setUp(self):
        self.user_name = self.user.username
        self.admin_name = self.admin.username
        self.repo_id = self.repo.id
        self.url = reverse('api-v2.1-repo-image-rotate-view', args=[self.repo_id])
        self.image_name = 'test.png'
        self.image_path = '/' + self.image_name
        seafile_api.post_empty_file(self.repo_id, '/', self.image_name, self.user_name)

        self.sub_dir = '/readonly_dir'
        seafile_api.post_dir(self.repo_id, '/', 'readonly_dir', self.user_name)
        self.sub_image_path = '/readonly_dir/sub.png'
        seafile_api.post_empty_file(self.repo_id, self.sub_dir, 'sub.png', self.user_name)

    def tearDown(self):
        self.remove_repo()

    def test_rotate_with_no_permission(self):
        self.login_as(self.admin)

        resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
        self.assertEqual(403, resp.status_code)

        # Should not leak file existence to unauthorized users
        resp = self.client.post(self.url, {'path': '/nonexistent.png', 'angle': '90'})
        self.assertEqual(403, resp.status_code)

    def test_rotate_with_read_only_permission(self):
        seafile_api.share_repo(self.repo_id, self.user_name, self.admin_name, 'r')
        self.login_as(self.admin)

        with patch('seahub.api2.endpoints.repos.requests.post') as mock_post:
            resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
            self.assertEqual(403, resp.status_code)
            mock_post.assert_not_called()

    def test_rotate_with_preview_permission(self):
        self.login_as(self.admin)

        with patch('seahub.api2.endpoints.repos.check_folder_permission', return_value='preview') as mock_perm, \
                patch('seahub.api2.endpoints.repos.requests.post') as mock_post:
            resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
            self.assertEqual(403, resp.status_code)
            mock_perm.assert_called_once()
            self.assertEqual(mock_perm.call_args[0][2], '/')
            mock_post.assert_not_called()

    def test_rotate_with_read_only_repo_status(self):
        seafile_api.set_repo_status(self.repo_id, 1)
        self.login_as(self.user)

        with patch('seahub.api2.endpoints.repos.requests.post') as mock_post:
            resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
            self.assertEqual(403, resp.status_code)
            mock_post.assert_not_called()

    def test_rotate_checks_target_subfolder_permission(self):
        self.login_as(self.admin)

        def fake_folder_perm(request, repo_id, path):
            return 'r' if path == self.sub_dir else 'rw'

        with patch('seahub.api2.endpoints.repos.check_folder_permission', side_effect=fake_folder_perm) as mock_perm, \
                patch('seahub.api2.endpoints.repos.requests.post') as mock_post:
            resp = self.client.post(self.url, {'path': self.sub_image_path, 'angle': '90'})
            self.assertEqual(403, resp.status_code)
            mock_perm.assert_called_once()
            self.assertEqual(mock_perm.call_args[0][2], self.sub_dir)
            mock_post.assert_not_called()

    def test_rotate_with_custom_permission_without_modify(self):
        custom_perm = CustomSharePermissions.objects.create(
            repo_id=self.repo_id,
            name='view-only',
            description='',
            permission=json.dumps({'preview': True, 'download': True, 'modify': False}),
        )
        self.login_as(self.admin)

        with patch('seahub.api2.endpoints.repos.check_folder_permission',
                   return_value='custom-%d' % custom_perm.id), \
                patch('seahub.api2.endpoints.repos.requests.post') as mock_post:
            resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
            self.assertEqual(403, resp.status_code)
            mock_post.assert_not_called()

    def test_rotate_with_custom_permission_with_modify(self):
        custom_perm = CustomSharePermissions.objects.create(
            repo_id=self.repo_id,
            name='can-modify',
            description='',
            permission=json.dumps({'preview': True, 'download': True, 'modify': True}),
        )
        self.login_as(self.admin)

        get_resp = self._download_response(self._make_image_bytes())
        post_resp = MagicMock(status_code=200)

        with patch('seahub.api2.endpoints.repos.check_folder_permission',
                   return_value='custom-%d' % custom_perm.id), \
                patch('seahub.api2.endpoints.repos.requests.get', return_value=get_resp), \
                patch('seahub.api2.endpoints.repos.requests.post', return_value=post_resp) as mock_post, \
                patch('seahub.api2.endpoints.repos.remove_thumbnail_by_id') as mock_rm_thumb:
            resp = self.client.post(self.url, {'path': self.image_path, 'angle': '90'})
            self.assertEqual(200, resp.status_code)
            mock_post.assert_called_once()
            mock_rm_thumb.assert_called_once()

    def test_rotate_with_invalid_path(self):
        self.login_as(self.user)

        for bad_path in ('', '/', '/..'):
            resp = self.client.post(self.url, {'path': bad_path, 'angle': '90'})
            self.assertEqual(400, resp.status_code)

    def test_rotate_with_rw_permission_success(self):
        self.login_as(self.user)

        get_resp = self._download_response(self._make_image_bytes())
        post_resp = MagicMock(status_code=200)

        with patch('seahub.api2.endpoints.repos.requests.get', return_value=get_resp), \
                patch('seahub.api2.endpoints.repos.requests.post', return_value=post_resp) as mock_post, \
                patch('seahub.api2.endpoints.repos.remove_thumbnail_by_id') as mock_rm_thumb:
            # Relative path without leading slash should also normalize cleanly
            resp = self.client.post(self.url, {'path': self.image_name, 'angle': '90'})
            self.assertEqual(200, resp.status_code)
            mock_post.assert_called_once()
            self.assertEqual(mock_post.call_args[1]['data']['parent_dir'], '/')
            _, payload, content_type = mock_post.call_args.kwargs['files']['file']
            self.assertEqual(content_type, 'image/png')
            with Image.open(BytesIO(payload), formats=['PNG']) as image:
                self.assertEqual(image.size, (2, 4))
            mock_rm_thumb.assert_called_once()

class RepoImageRotateSafeguardsTest(RotateImageResponses, SimpleTestCase):
    def setUp(self):
        self.repo_id = 'repo-id'
        self.user_name = 'user@example.com'
        self.image_path = '/sample.png'
        self.api = self.enterContext(patch('seahub.api2.endpoints.repos.seafile_api'))
        self.api.get_file_size.return_value = 10
        self.api.get_fileserver_access_token.return_value = 'token'
        self.enterContext(patch('seahub.utils.get_conf_text_ext', return_value=()))
        self.enterContext(patch('seahub.api2.endpoints.repos.gen_inner_file_get_url', return_value='http://files/image'))
        self.enterContext(patch('seahub.api2.endpoints.repos.gen_file_upload_url', return_value='http://files/upload'))
        self.enterContext(patch('seahub.api2.endpoints.repos.check_folder_permission', return_value='rw'))
        self.enterContext(patch('seahub.api2.endpoints.repos.check_file_lock', return_value=(False, False)))

    def rotate(self):
        request = SimpleNamespace(user=SimpleNamespace(username=self.user_name),
                                  data={'path': self.image_path, 'angle': '90'})
        return RepoImageRotateView().post(request, self.repo_id)

    def test_rotate_rejects_file_locked_by_another_user_before_download(self):
        with patch('seahub.api2.endpoints.repos.check_file_lock', return_value=(True, False)) as lock, \
                patch('seahub.api2.endpoints.repos.requests.get') as download:
            resp = self.rotate()
            self.assertEqual(423, resp.status_code)
            lock.assert_called_once_with(self.repo_id, self.image_path, self.user_name)
            download.assert_not_called()

    def test_rotate_rechecks_lock_before_upload(self):
        with patch('seahub.api2.endpoints.repos.check_file_lock', side_effect=[(False, False), (True, False)]), \
                patch('seahub.api2.endpoints.repos.requests.get', return_value=self._download_response(self._make_image_bytes())), \
                patch('seahub.api2.endpoints.repos.requests.post') as upload:
            resp = self.rotate()
            self.assertEqual(423, resp.status_code)
            upload.assert_not_called()

    def test_rotate_rejects_oversized_file_before_download(self):
        self.api.get_file_size.return_value = 1024 ** 3
        with patch('seahub.api2.endpoints.repos.requests.get') as download:
            resp = self.rotate()
            self.assertEqual(413, resp.status_code)
            download.assert_not_called()

    def test_rotate_bounds_download_and_rejects_invalid_images(self):
        for data, expected_status in ((b'x' * 65, 413), (b'not an image', 400),
                                      (self._make_image_bytes('PPM'), 400)):
            with self.subTest(status=expected_status), \
                    patch('seahub.api2.endpoints.repos.THUMBNAIL_IMAGE_SIZE_LIMIT', 64 / 1024**2), \
                    patch('seahub.api2.endpoints.repos.requests.get', return_value=self._download_response(data)), \
                    patch('seahub.api2.endpoints.repos.requests.post') as upload:
                resp = self.rotate()
                self.assertEqual(expected_status, resp.status_code)
                upload.assert_not_called()

    def test_rotate_rejects_images_over_pixel_limit(self):
        with patch('seahub.api2.endpoints.repos.THUMBNAIL_IMAGE_ORIGINAL_SIZE_LIMIT', 0), \
                patch('seahub.api2.endpoints.repos.requests.get', return_value=self._download_response(self._make_image_bytes())), \
                patch('seahub.api2.endpoints.repos.requests.post') as upload:
            resp = self.rotate()
            self.assertEqual(413, resp.status_code)
            upload.assert_not_called()

    def test_rotate_allows_lock_owner_and_keeps_image_format(self):
        with patch('seahub.api2.endpoints.repos.check_file_lock', return_value=(True, True)), \
                patch('seahub.api2.endpoints.repos.requests.get', return_value=self._download_response(self._make_image_bytes())), \
                patch('seahub.api2.endpoints.repos.requests.post', return_value=MagicMock(status_code=200)) as upload, \
                patch('seahub.api2.endpoints.repos.remove_thumbnail_by_id'):
            self.assertEqual(200, self.rotate().status_code)
        _, data, mime_type = upload.call_args.kwargs['files']['file']
        self.assertEqual('image/png', mime_type)
        with Image.open(BytesIO(data), formats=['PNG']) as image:
            self.assertEqual((2, 4), image.size)
