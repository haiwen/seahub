# encoding: utf-8
import os
from unittest.mock import patch

from django.urls import reverse
from django.test import TestCase

from seahub.share.models import FileShare
from seahub.test_utils import Fixtures


class ViewFileViaSharedDirTest(TestCase, Fixtures):
    def setUp(self):
        share_file_info = {
            'username': 'test@test.com',
            'repo_id': self.repo.id,
            'path': '/',
            'password': None,
            'expire_date': None,
        }
        self.fs = FileShare.objects.create_dir_link(**share_file_info)

    def tearDown(self):
        self.remove_repo()

    def test_can_render(self):
        assert self.fs.get_permissions()['can_download'] is True
        resp = self.client.get(
            reverse('view_file_via_shared_dir', args=[self.fs.token]) + \
            '?p=%s' % self.file
        )
        self.assertEqual(200, resp.status_code)
        self.assertTemplateUsed(resp, 'shared_file_view_react.html')

        self.assertContains(resp, os.path.basename(self.file))

    def test_can_view_image_in_sub_dir(self):
        """View 3.jpg when share 'folder' will raise error.
        Issue https://github.com/haiwen/seafile/issues/1248
        .
        ├── 1.jpg
        ├── 2.jpc
        └── folder
            └── 3.jpg
        """

        # setup
        self.create_file(repo_id=self.repo.id,
                         parent_dir='/',
                         filename='1.jpg',
                         username='test@test.com')
        self.create_file(repo_id=self.repo.id,
                         parent_dir='/',
                         filename='2.jpg',
                         username='test@test.com')
        folder_path = self.folder
        self.create_file(repo_id=self.repo.id,
                         parent_dir=folder_path,
                         filename='3.jpg',
                         username='test@test.com')

        share_file_info = {
            'username': 'test@test.com',
            'repo_id': self.repo.id,
            'path': folder_path,
            'password': None,
            'expire_date': None,
        }
        fs = FileShare.objects.create_dir_link(**share_file_info)

        resp = self.client.get(
            reverse('view_file_via_shared_dir', args=[fs.token]) + \
            '?p=/3.jpg'
        )
        self.assertEqual(200, resp.status_code)
        self.assertTemplateUsed(resp, 'shared_file_view_react.html')
        self.assertContains(resp, '3.jpg')

    def test_edit_link_uses_target_files_parent_permission(self):
        self.create_file(repo_id=self.repo.id, parent_dir=self.folder,
                         filename='file.txt', username=self.user.username)
        self.fs.permission = FileShare.PERM_EDIT_DL
        self.fs.save()
        url = reverse('view_file_via_shared_dir', args=[self.fs.token])
        path = os.path.join(self.folder, 'file.txt')

        def check_permission(repo_id, folder, username):
            return 'r' if folder == os.path.dirname(path) else 'rw'

        with patch('seahub.views.file.seafile_api.check_permission_by_path', side_effect=check_permission) as permission:
            response = self.client.get(url, {'p': path})
            permission.assert_any_call(self.repo.id, path, self.fs.username)
            permission.assert_any_call(self.repo.id, os.path.dirname(path), self.fs.username)
        self.assertTemplateUsed(response, 'shared_file_view_react.html')
        self.assertFalse(response.context['permissions']['can_edit'])
        self.assertTrue(response.context['permissions']['can_download'])

    def test_can_download(self):
        dl_url = reverse('view_file_via_shared_dir', args=[self.fs.token]) + \
            '?p=%s&dl=1' % self.file
        resp = self.client.get(dl_url)
        self.assertEqual(302, resp.status_code)
        assert '8082/files/' in resp.get('location')

    def test_can_not_download_viewonly(self):
        assert self.fs.get_permissions()['can_download'] is True
        self.fs.permission = FileShare.PERM_VIEW_ONLY
        self.fs.save()
        assert self.fs.get_permissions()['can_download'] is False

        dl_url = reverse('view_file_via_shared_dir', args=[self.fs.token]) + \
            '?p=%s&dl=1' % self.file
        resp = self.client.get(dl_url)
        self.assertEqual(404, resp.status_code)
