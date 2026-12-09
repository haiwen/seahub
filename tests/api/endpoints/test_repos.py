from io import BytesIO
import json
from unittest.mock import MagicMock, patch
from PIL import Image
from django.urls import reverse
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


class RepoImageRotateViewTest(BaseTestCase):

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

    def _make_png_bytes(self):
        buf = BytesIO()
        Image.new('RGB', (4, 2), color='red').save(buf, format='PNG')
        return buf.getvalue()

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

        get_resp = MagicMock(status_code=200, content=self._make_png_bytes(), headers={'Content-Type': 'image/png'})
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

        get_resp = MagicMock(status_code=200, content=self._make_png_bytes(), headers={'Content-Type': 'image/png'})
        post_resp = MagicMock(status_code=200)

        with patch('seahub.api2.endpoints.repos.requests.get', return_value=get_resp), \
                patch('seahub.api2.endpoints.repos.requests.post', return_value=post_resp) as mock_post, \
                patch('seahub.api2.endpoints.repos.remove_thumbnail_by_id') as mock_rm_thumb:
            # Relative path without leading slash should also normalize cleanly
            resp = self.client.post(self.url, {'path': self.image_name, 'angle': '90'})
            self.assertEqual(200, resp.status_code)
            mock_post.assert_called_once()
            self.assertEqual(mock_post.call_args[1]['data']['parent_dir'], '/')
            mock_rm_thumb.assert_called_once()
