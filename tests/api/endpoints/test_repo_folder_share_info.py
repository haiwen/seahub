import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode

import pytest
import seaserv
from django.db import DatabaseError
from django.urls import reverse
from pysearpc import SearpcError
from seaserv import ccnet_api, seafile_api

from seahub.base.templatetags.seahub_tags import email2nickname, email2contact_email
from seahub.share.models import ExtraSharePermission, RepoShareCreator
from seahub.share.utils import is_repo_admin
from seahub.test_utils import BaseTestCase, TRAVIS
from seahub.utils.db_api import SeafileDB


class SeafileDBNameTest(TestCase):

    def get_db_name(self, config, **env):
        with TemporaryDirectory() as conf_dir:
            Path(conf_dir, 'seafile.conf').write_text(config, encoding='utf-8')
            with patch.dict(os.environ, {'SEAFILE_CENTRAL_CONF_DIR': conf_dir, **env}, clear=True):
                return SeafileDB().db_name

    def test_environment_overrides_config(self):
        db_name = self.get_db_name('[database]\ntype = mysql\ndb_name = config_db\n',
                                   SEAFILE_MYSQL_DB_SEAFILE_DB_NAME='env_db')
        self.assertEqual(db_name, 'env_db')

    def test_mysql_loads_database_name(self):
        db_name = self.get_db_name('[database]\ntype = mysql\ndb_name = config_db\n')
        self.assertEqual(db_name, 'config_db')

    def test_mysql_without_database_name_uses_default(self):
        db_name = self.get_db_name('[database]\ntype = mysql\n')
        self.assertEqual(db_name, 'seafile_db')

    def test_sqlite_returns_empty_database_name(self):
        db_name = self.get_db_name('[database]\ntype = sqlite\ndb_name = config_db\n')
        self.assertEqual(db_name, '')


class RepoFolderShareInfoTest(BaseTestCase):

    def setUp(self):
        self.url = reverse('api-v2.1-repo-folder-share-info')
        self.repo_id = self.repo.id
        self.group_id = self.group.id
        self.org_repo_id = None
        self.department_id = None
        self.department_repo_id = None

    def tearDown(self):
        if self.department_repo_id:
            self.remove_repo(self.department_repo_id)
        if self.department_id:
            ccnet_api.remove_group(self.department_id)
        if self.org_repo_id:
            self.remove_org_repo(self.org_repo_id)
        self.remove_repo(self.repo_id)
        self.remove_group(self.group_id)

    def share_repo_and_folder(self):
        owner = self.user.username
        recipient = self.admin.username
        seafile_api.share_repo(self.repo_id, owner, recipient, 'rw')
        seafile_api.set_group_repo(self.repo_id, self.group_id, owner, 'rw')
        seafile_api.share_subdir_to_user(self.repo_id, self.folder, owner, recipient, 'rw')
        seafile_api.share_subdir_to_group(self.repo_id, self.folder, owner, self.group_id, 'rw')

    def assert_shares(self, repo_id, expected):
        resp = self.client.get(self.url, {'repo_id': repo_id})
        self.assertEqual(200, resp.status_code)
        shares = resp.json()['share_info_list']
        self.assertCountEqual([
            (share['share_type'], share['path'], share['share_to'], share['permission'])
            for share in shares
        ], expected)

    def test_repo_owner_can_list_user_and_group_shares(self):
        self.share_repo_and_folder()
        self.login_as(self.user)

        self.assert_shares(self.repo_id, [
            ('user', '/', self.admin.username, 'rw'),
            ('group', '/', self.group_id, 'rw'),
            ('user', f'{self.folder}/', self.admin.username, 'rw'),
            ('group', f'{self.folder}/', self.group_id, 'rw'),
        ])
        resp = self.client.get(self.url, {'repo_id': self.repo_id})
        for share in resp.json()['share_info_list']:
            self.assert_creator(share, '')
            self.assertNotIn('shared_repo_id', share)

    def assert_creator(self, share, creator):
        self.assertEqual(share['creator_email'], creator)
        self.assertEqual(share['creator_name'], email2nickname(creator))
        self.assertEqual(share['creator_contact_email'], email2contact_email(creator))

    def test_repo_admin_can_list_user_and_group_shares(self):
        self.share_repo_and_folder()
        ExtraSharePermission.objects.create_share_permission(self.repo_id, self.admin.username, 'admin')
        self.login_as(self.admin)

        self.assert_shares(self.repo_id, [
            ('user', '/', self.admin.username, 'admin'),
            ('group', '/', self.group_id, 'rw'),
            ('user', f'{self.folder}/', self.admin.username, 'rw'),
            ('group', f'{self.folder}/', self.group_id, 'rw'),
        ])

    def test_shared_user_cannot_list_shares(self):
        shared_user = self.create_user()
        self.addCleanup(self.remove_user, shared_user.username)
        seafile_api.share_repo(self.repo_id, self.user.username, shared_user.username, 'rw')
        self.login_as(shared_user)

        resp = self.client.get(self.url, {'repo_id': self.repo_id})
        self.assertEqual(403, resp.status_code)

    def test_works_when_org_repo_rpc_is_unavailable(self):
        self.share_repo_and_folder()
        ExtraSharePermission.objects.create_share_permission(self.repo_id, self.admin.username, 'admin')
        rpc_error = SearpcError('cannot find function seafile_get_org_id_by_repo_id.')

        with patch('seaserv.seafserv_threaded_rpc.get_org_id_by_repo_id', side_effect=rpc_error):
            self.assertTrue(is_repo_admin(self.user.username, self.repo_id))
            self.assertTrue(is_repo_admin(self.admin.username, self.repo_id))

            self.login_as(self.user)
            resp = self.client.get(self.url, {'repo_id': self.repo_id})
            self.assertEqual(200, resp.status_code)

            self.logout()
            self.login_as(self.admin)
            resp = self.client.get(self.url, {'repo_id': self.repo_id})
            self.assertEqual(200, resp.status_code)

            seafile_api.remove_share(self.repo_id, self.user.username, self.admin.username)
            self.assertFalse(is_repo_admin(self.admin.username, self.repo_id))
            resp = self.client.get(self.url, {'repo_id': self.repo_id})
            self.assertEqual(403, resp.status_code)

    @pytest.mark.skipif(TRAVIS, reason='Requires department libraries')
    def test_department_admin_can_list_shares_except_owning_group(self):
        self.department_id = ccnet_api.create_group('test_department', self.user.username, parent_group_id=-1)
        seafile_api.set_group_quota(self.department_id, -2)
        self.department_repo_id = seafile_api.add_group_owned_repo(self.department_id, 'Department library', 'rw')
        self.assertIn(self.department_repo_id, seafile_api.get_group_repoids(self.department_id))
        owner = seafile_api.get_repo_owner(self.department_repo_id)
        seafile_api.share_repo(self.department_repo_id, owner, self.admin.username, 'rw')
        seafile_api.set_group_repo(self.department_repo_id, self.group_id, owner, 'r')
        self.login_as(self.user)

        self.assert_shares(self.department_repo_id, [
            ('user', '/', self.admin.username, 'rw'),
            ('group', '/', self.group_id, 'r'),
        ])

    @pytest.mark.skipif(TRAVIS, reason='Requires department libraries')
    def test_department_admin_creates_and_deletes_user_and_group_folder_shares(self):
        creator = self.user.username
        self.department_id = ccnet_api.create_group('test_department', creator, parent_group_id=-1)
        seafile_api.set_group_quota(self.department_id, -2)
        self.department_repo_id = seafile_api.add_group_owned_repo(self.department_id, 'Department library', 'rw')
        path = self.create_folder(repo_id=self.department_repo_id, parent_dir='/', dirname='shared',
                                  username=creator)
        self.login_as(self.user)

        for share_type, field, recipient in (
                ('user', 'username', self.admin.username), ('group', 'group_id', self.group_id)):
            with self.subTest(share_type=share_type):
                url = reverse(f'api-v2.1-group-owned-library-{share_type}-share', args=[self.department_repo_id])
                params = {'path': path, field: recipient}
                resp = self.client.post(url, params)
                self.assertEqual(resp.status_code, 200)
                result = resp.json()
                self.assertEqual(result['failed'], [])
                created_share, = result['success']
                self.assert_creator(created_share, creator)

                resp = self.client.get(url, {'path': path})
                self.assertEqual(resp.status_code, 200)
                listed_share, = resp.json()
                self.assert_creator(listed_share, creator)

                resp = self.client.get(self.url, {'repo_id': self.department_repo_id, 'share_to': share_type})
                self.assertEqual(resp.status_code, 200)
                folder_share, = resp.json()['share_info_list']
                self.assertEqual(folder_share['path'], f'{path}/')
                self.assert_creator(folder_share, creator)
                self.assertNotIn('shared_repo_id', folder_share)

                creator_row = RepoShareCreator.objects.get(
                    origin_repo_id=self.department_repo_id, share_type=share_type, share_to=str(recipient))
                resp = self.client.delete(url, urlencode(params), 'application/x-www-form-urlencoded')
                self.assertEqual(resp.status_code, 200)
                self.assertFalse(RepoShareCreator.objects.filter(pk=creator_row.pk).exists())

    @pytest.mark.skipif(TRAVIS, reason='Requires department libraries')
    def test_department_folder_share_rolls_back_when_creator_write_fails(self):
        creator = self.user.username
        self.department_id = ccnet_api.create_group('test_department', creator, parent_group_id=-1)
        seafile_api.set_group_quota(self.department_id, -2)
        self.department_repo_id = seafile_api.add_group_owned_repo(self.department_id, 'Department library', 'rw')
        path = self.create_folder(repo_id=self.department_repo_id, parent_dir='/', dirname='shared',
                                  username=creator)
        self.login_as(self.user)

        for share_type, field, recipient in (
                ('user', 'username', self.admin.username), ('group', 'group_id', self.group_id)):
            with self.subTest(share_type=share_type):
                url = reverse(f'api-v2.1-group-owned-library-{share_type}-share', args=[self.department_repo_id])
                params = {'path': path, field: recipient}
                with patch('seahub.share.models.RepoShareCreator.objects.set_creator',
                           side_effect=DatabaseError('db write failed')):
                    resp = self.client.post(url, params)
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertEqual(data['success'], [])
                self.assertEqual(len(data['failed']), 1)

                list_resp = self.client.get(url, {'path': path})
                self.assertEqual(list_resp.status_code, 200)
                self.assertEqual(list_resp.json(), [])
                self.assertFalse(RepoShareCreator.objects.filter(
                    origin_repo_id=self.department_repo_id, share_type=share_type, share_to=str(recipient)).exists())

                retry_resp = self.client.post(url, params)
                self.assertEqual(retry_resp.status_code, 200)
                retry_data = retry_resp.json()
                self.assertEqual(retry_data['failed'], [])
                self.assertEqual(len(retry_data['success']), 1)
                self.assert_creator(retry_data['success'][0], creator)

    def test_creator_persists_after_shared_folder_is_renamed(self):
        creator = self.user.username
        self.login_as(self.user)
        seafile_api.post_empty_file(self.repo_id, self.folder, 'file.txt', creator)
        dir_url = reverse('api2-dir-shared-items', args=[self.repo_id])
        resp = self.client.put(
            f'{dir_url}?{urlencode({"p": self.folder})}',
            urlencode({'share_type': 'user', 'username': self.admin.username}),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['failed'], [])
        shared_repo_id = resp.json()['virtual_repo_id']
        self.assertTrue(shared_repo_id)

        new_name = 'renamed-folder'
        new_path = f'/{new_name}'
        seafile_api.rename_file(self.repo_id, '/', self.folder.lstrip('/'), new_name, creator)
        # The server updates the virtual repo path asynchronously.
        deadline = monotonic() + 5
        while monotonic() < deadline:
            virtual_repo = seafile_api.get_virtual_repo(self.repo_id, new_path, creator)
            if virtual_repo:
                break
            sleep(0.05)
        else:
            self.fail('Virtual repo did not follow the renamed folder')
        self.assertEqual(virtual_repo.id, shared_repo_id)

        resp = self.client.get(self.url, {'repo_id': self.repo_id})
        self.assertEqual(resp.status_code, 200)
        folder_share, = resp.json()['share_info_list']
        self.assertEqual(folder_share['path'], f'{new_path}/')
        self.assert_creator(folder_share, creator)

        resp = self.client.get(dir_url, {'p': new_path, 'share_type': 'user'})
        self.assertEqual(resp.status_code, 200)
        listed_share, = resp.json()
        self.assert_creator(listed_share, creator)

    @pytest.mark.skipif(TRAVIS, reason='Requires organization libraries')
    @patch('seahub.base.middleware.CLOUD_MODE', True)
    @patch('seahub.base.middleware.MULTI_TENANCY', True)
    def test_org_repo_owner_can_list_user_and_group_shares(self):
        self.org_repo_id = self.org_repo.id
        org_id = self.org.org_id
        owner = self.org_user.username
        recipient = self.org_admin.username
        seaserv.seafserv_threaded_rpc.org_add_share(org_id, self.org_repo_id, owner, recipient, 'rw')
        seafile_api.add_org_group_repo(self.org_repo_id, org_id, self.org_group.id, owner, 'r')
        seafile_api.org_share_subdir_to_user(org_id, self.org_repo_id, self.org_folder, owner, recipient, 'r')
        seafile_api.org_share_subdir_to_group(org_id, self.org_repo_id, self.org_folder, owner, self.org_group.id, 'rw')
        self.login_as(self.org_user)

        self.assert_shares(self.org_repo_id, [
            ('user', '/', recipient, 'rw'),
            ('group', '/', self.org_group.id, 'r'),
            ('user', f'{self.org_folder}/', recipient, 'r'),
            ('group', f'{self.org_folder}/', self.org_group.id, 'rw'),
        ])

        with patch('seaserv.seafserv_threaded_rpc.get_org_id_by_repo_id',
                   side_effect=SearpcError('rpc timeout')):
            resp = self.client.get(self.url, {'repo_id': self.org_repo_id})
        self.assertEqual(500, resp.status_code)

    @pytest.mark.skipif(TRAVIS, reason='Requires organization libraries')
    @patch('seahub.base.middleware.CLOUD_MODE', True)
    @patch('seahub.base.middleware.MULTI_TENANCY', True)
    def test_rejects_repo_from_other_context(self):
        self.org_repo_id = self.org_repo.id
        ExtraSharePermission.objects.create_share_permission(self.org_repo_id, self.user.username, 'admin')
        ExtraSharePermission.objects.create_share_permission(self.repo_id, self.org_user.username, 'admin')

        self.login_as(self.user)
        resp = self.client.get(self.url, {'repo_id': self.org_repo_id})
        self.assertEqual(403, resp.status_code)

        self.logout()
        self.login_as(self.org_user)
        resp = self.client.get(self.url, {'repo_id': self.repo_id})
        self.assertEqual(403, resp.status_code)
