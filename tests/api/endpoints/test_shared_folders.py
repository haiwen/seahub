import os
import json
from unittest.mock import patch
from urllib.parse import urlencode

import pytest
from django.db import DatabaseError
from django.urls import reverse
from pysearpc import SearpcError

from seaserv import ccnet_api, seafile_api

from seahub.profile.models import Profile
from seahub.share.models import CustomSharePermissions, ExtraSharePermission, RepoShareCreator
from seahub.share.utils import share_dir_to_group, share_dir_to_user
from seahub.test_utils import BaseTestCase, TRAVIS
from tests.common.utils import randstring


class SharedFoldersTest(BaseTestCase):

    def create_virtual_repo(self):

        name = os.path.basename(self.folder.rstrip('/'))
        sub_repo_id = seafile_api.create_virtual_repo(
                self.repo.id, self.folder, name,
                name, self.user.username)
        return sub_repo_id

    def share_repo_to_user(self, repo_id):
        seafile_api.share_repo(
                repo_id, self.user.username,
                self.admin.username, 'rw')

    def share_repo_to_group(self, repo_id):
        seafile_api.set_group_repo(
                repo_id, self.group.id,
                self.user.username, 'rw')

    def setUp(self):
        self.repo_id = self.repo.id
        self.group_id = self.group.id
        self.user_name = self.user.username
        self.admin_user = self.admin.username
        self.url = reverse('api-v2.1-shared-folders')
        self.dir_shared_items_url = reverse('api2-dir-shared-items', args=[self.repo_id])

    def tearDown(self):
        seafile_api.remove_share(self.repo_id, self.user_name, self.admin_user)
        seafile_api.unset_group_repo(self.repo_id, self.group_id, self.user_name)
        seafile_api.remove_inner_pub_repo(self.repo_id)

        self.remove_repo()
        self.remove_group()

    def test_can_get_when_share_to_user(self):
        self.share_repo_to_user(self.create_virtual_repo())

        contact_email = '%s@%s.com' % (randstring(6), randstring(6))
        nickname = randstring(6)
        p = Profile.objects.add_or_update(self.admin.username, nickname=nickname)
        p.contact_email = contact_email
        p.save()

        self.login_as(self.user)
        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert json_resp[0]['share_type'] == 'personal'
        assert json_resp[0]['repo_id'] == self.repo_id
        assert json_resp[0]['user_email'] == self.admin.username
        assert json_resp[0]['user_name'] == nickname
        assert json_resp[0]['contact_email'] == contact_email
        self.assertTrue(json_resp[0]['is_owner'])
        self.assertEqual(json_resp[0]['creator_email'], '')
        self.assertEqual(json_resp[0]['creator_name'], '')
        self.assertEqual(json_resp[0]['creator_contact_email'], '')

    def test_can_get_when_share_to_group(self):

        self.share_repo_to_group(self.create_virtual_repo())

        self.login_as(self.user)
        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert json_resp[0]['share_type'] == 'group'
        assert json_resp[0]['repo_id'] == self.repo_id
        assert json_resp[0]['group_id'] == self.group_id

    def test_get_with_invalid_repo_permission(self):
        # login with admin, then get user's share repo info
        self.login_as(self.admin)
        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def list_shared_folders(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def create_folder_share(self, share_type, recipient, permission='r'):
        url = f'{self.dir_shared_items_url}?{urlencode({"p": self.folder})}'
        params = {'share_type': share_type, 'permission': permission, **recipient}
        resp = self.client.put(url, urlencode(params), 'application/x-www-form-urlencoded')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['failed'], [])
        self.assertEqual(len(resp.json()['success']), 1)
        return resp.json()['virtual_repo_id']

    def login_as_library_admin(self):
        library_admin = self.create_user()
        self.addCleanup(self.remove_user, library_admin.username)
        ccnet_api.group_add_member(self.group_id, self.user_name, library_admin.username)
        share_dir_to_user(self.repo, '/', self.user_name, self.user_name, library_admin.username, 'admin')
        self.login_as(library_admin)
        return library_admin.username

    @pytest.mark.skipif(TRAVIS, reason='Requires department libraries')
    def test_department_admin_lists_created_folder_shares(self):
        department_admin = self.create_user()
        creator = department_admin.username
        self.addCleanup(self.remove_user, creator)
        department_id = ccnet_api.create_group('test_department', creator, parent_group_id=-1)
        self.addCleanup(ccnet_api.remove_group, department_id)
        seafile_api.set_group_quota(department_id, -2)
        repo_name = 'Department library'
        repo_id = seafile_api.add_group_owned_repo(department_id, repo_name, 'rw')
        self.addCleanup(self.remove_repo, repo_id)
        parent = self.create_folder(repo_id=repo_id, parent_dir='/', dirname='parent', username=creator)
        path = self.create_folder(repo_id=repo_id, parent_dir=f'{parent}/', dirname='shared',
                                  username=creator)
        profile = Profile.objects.add_or_update(creator, nickname=randstring(6),
                                                contact_email=f'{randstring(6)}@example.com')
        self.login_as(department_admin)

        for share_type, recipient in (('user', {'username': self.admin_user}),
                                      ('group', {'group_id': self.group_id})):
            url = reverse(f'api-v2.1-group-owned-library-{share_type}-share', args=[repo_id])
            resp = self.client.post(url, {'path': path, **recipient})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()['failed'], [])

        shares = self.list_shared_folders()
        self.assertCountEqual([share['share_type'] for share in shares], ['personal', 'group'])
        for share in shares:
            self.assertFalse(share['is_owner'])
            self.assertEqual(share['repo_id'], repo_id)
            self.assertEqual(share['repo_name'], repo_name)
            self.assertEqual(share['path'], path)
            self.assertEqual(share['folder_name'], 'shared')
            self.assertEqual(share['creator_email'], creator)
            self.assertEqual(share['creator_name'], profile.nickname)
            self.assertEqual(share['creator_contact_email'], profile.contact_email)

    def test_library_admin_can_update_and_remove_listed_folder_shares(self):
        creator = self.login_as_library_admin()
        recipients = {'user': {'username': self.admin_user}, 'group': {'group_id': self.group_id}}
        for share_type, recipient in recipients.items():
            self.create_folder_share(share_type, recipient)

        shares = self.list_shared_folders()
        self.assertCountEqual([share['share_type'] for share in shares], ['personal', 'group'])
        for share in shares:
            self.assertFalse(share['is_owner'])
            self.assertEqual(share['repo_id'], self.repo_id)
            self.assertEqual(share['creator_email'], creator)
        by_type = {share['share_type']: share for share in shares}
        self.assertEqual(by_type['personal']['user_email'], self.admin_user)
        self.assertEqual(by_type['group']['group_id'], self.group_id)

        for share_type, recipient in recipients.items():
            params = urlencode({'p': self.folder, 'share_type': share_type, **recipient})
            resp = self.client.post(f'{self.dir_shared_items_url}?{params}', {'permission': 'rw'})
            self.assertEqual(resp.status_code, 200)
        self.assertEqual([share['share_permission'] for share in self.list_shared_folders()], ['rw', 'rw'])

        for share_type, recipient in recipients.items():
            params = urlencode({'p': self.folder, 'share_type': share_type, **recipient})
            resp = self.client.delete(f'{self.dir_shared_items_url}?{params}')
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.list_shared_folders(), [])

    def test_revoked_library_admin_no_longer_lists_created_folder_share(self):
        creator = self.login_as_library_admin()
        self.create_folder_share('user', {'username': self.admin_user})
        self.assertEqual(len(self.list_shared_folders()), 1)

        ExtraSharePermission.objects.delete_share_permission(self.repo_id, creator)

        self.assertEqual(self.list_shared_folders(), [])

    def test_revoked_library_admin_cannot_access_folder_share_info(self):
        creator = self.login_as_library_admin()
        self.create_folder_share('user', {'username': self.admin_user})
        info_url = reverse('api-v2.1-repo-folder-share-info')
        params = {'repo_id': self.repo_id, 'share_to': 'user'}
        self.assertEqual(len(self.list_shared_folders()), 1)
        self.assertEqual(self.client.get(info_url, params).status_code, 200)

        self.logout()
        self.login_as(self.user)
        url = reverse('api-v2.1-shared-repo', args=[self.repo_id])
        query = urlencode({'share_type': 'personal', 'user': creator})
        self.assertEqual(self.client.delete(f'{url}?{query}').status_code, 200)
        self.assertFalse(ExtraSharePermission.objects.get_user_permission(self.repo_id, creator))

        self.logout()
        self.login_as(creator)
        self.assertEqual(self.list_shared_folders(), [])
        self.assertEqual(self.client.get(info_url, params).status_code, 403)

        ExtraSharePermission.objects.create_share_permission(self.repo_id, creator, 'admin')
        self.assertEqual(self.list_shared_folders(), [])
        self.assertEqual(self.client.get(info_url, params).status_code, 403)

    def test_direct_unshare_excludes_stale_creator_record(self):
        creator = self.login_as_library_admin()
        shared_repo_id = self.create_folder_share('user', {'username': self.admin_user})
        self.create_folder_share('group', {'group_id': self.group_id})
        self.assertEqual(len(self.list_shared_folders()), 2)

        seafile_api.unshare_subdir_for_user(self.repo_id, self.folder, self.user_name, self.admin_user)

        self.assertTrue(RepoShareCreator.objects.filter(shared_repo_id=shared_repo_id, creator=creator,
                                                        share_type='user', share_to=self.admin_user).exists())
        self.assertEqual([share['share_type'] for share in self.list_shared_folders()], ['group'])

    def test_owner_lists_created_folder_share_once(self):
        self.login_as(self.user)
        self.create_folder_share('user', {'username': self.admin_user}, 'rw')

        share, = self.list_shared_folders()
        self.assertTrue(share['is_owner'])
        self.assertEqual(share['creator_email'], self.user_name)
        self.assertEqual(share['share_permission'], 'rw')

    @pytest.mark.skipif(TRAVIS, reason='Custom share permissions require Seafile Pro')
    def test_owner_lists_created_folder_share_once_with_custom_permission(self):
        permission = CustomSharePermissions.objects.add_permission(self.repo_id, 'View folder', '', '{}')
        self.login_as(self.user)
        self.create_folder_share('user', {'username': self.admin_user}, f'custom-{permission.id}')

        share, = self.list_shared_folders()
        self.assertTrue(share['is_owner'])
        self.assertEqual(share['creator_email'], self.user_name)
        self.assertEqual(share['share_permission_name'], permission.name)

    def test_cross_library_lookup_failure_returns_500_and_recovers(self):
        creator = self.login_as_library_admin()
        owned_repo_id = self.create_repo(name='admin-owned', desc='', username=creator)
        self.addCleanup(self.remove_repo, owned_repo_id)
        owned_folder = self.create_folder(repo_id=owned_repo_id, parent_dir='/', dirname='owned-dir',
                                          username=creator)
        seafile_api.share_subdir_to_user(owned_repo_id, owned_folder, creator, self.user_name, 'r')
        self.create_folder_share('user', {'username': self.admin_user})

        # Baseline succeeds with both owned and cross-library folder shares.
        baseline = self.list_shared_folders()
        self.assertCountEqual([item['repo_id'] for item in baseline], [owned_repo_id, self.repo_id])

        # Transient lookup failure must return 500 instead of silently dropping cross-library shares.
        with patch('seahub.api2.endpoints.shared_folders.SeafileDB.get_folder_shares_by_virtual_repo_ids',
                   side_effect=RuntimeError('db unavailable')):
            resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 500)

        # Once backend recovers, both shares are returned again.
        recovered = self.list_shared_folders()
        self.assertCountEqual([item['repo_id'] for item in recovered], [owned_repo_id, self.repo_id])

    def test_delegated_admin_permission_lookup_failure_returns_500_and_recovers(self):
        self.login_as_library_admin()
        self.create_folder_share('user', {'username': self.admin_user})

        baseline = self.list_shared_folders()
        self.assertEqual([item['repo_id'] for item in baseline], [self.repo_id])

        with patch('seahub.share.utils.ExtraSharePermission.objects.get_user_permission',
                   side_effect=DatabaseError('db error')):
            resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 500)

        with patch('seahub.share.utils.seafile_api.get_shared_repo_by_path',
                   side_effect=SearpcError('rpc error')):
            resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 500)

        recovered = self.list_shared_folders()
        self.assertEqual([item['repo_id'] for item in recovered], [self.repo_id])

    def test_cross_library_lookup_falls_back_to_rpc_when_seafile_db_name_empty(self):
        self.login_as_library_admin()
        self.create_folder_share('user', {'username': self.admin_user})
        self.create_folder_share('group', {'group_id': self.group_id})
        seafile_api.unshare_subdir_for_user(self.repo_id, self.folder, self.user_name, self.admin_user)

        with patch('seahub.api2.endpoints.shared_folders.SeafileDB._get_seafile_db_name', return_value=''):
            shares = self.list_shared_folders()
        self.assertEqual(len(shares), 1)
        self.assertEqual(shares[0]['share_type'], 'group')
        self.assertEqual(shares[0]['group_id'], self.group_id)
        self.assertFalse(shares[0]['is_owner'])

    @pytest.mark.skipif(TRAVIS, reason='Requires organization libraries')
    def test_created_folder_shares_are_scoped_to_current_organization(self):
        creator = self.org_admin.username
        org_id = self.org.org_id
        org_repo = self.org_repo
        org_owner = self.org_user.username
        org_group = self.org_group
        self.addCleanup(self.remove_org_repo, org_repo.id)
        self.addCleanup(ccnet_api.remove_org_group, org_id, org_group.id)

        share_dir_to_user(self.repo, '/', self.user_name, self.user_name, creator, 'admin')
        share_dir_to_user(self.repo, self.folder, self.user_name, creator, self.admin_user, 'r')
        share_dir_to_user(org_repo, '/', org_owner, org_owner, creator, 'admin', org_id)
        recipient = self.create_user()
        self.addCleanup(self.remove_user, recipient.username)
        self.create_org_user(email=recipient.username)
        self.addCleanup(ccnet_api.remove_org_user, org_id, recipient.username)
        share_dir_to_user(org_repo, self.org_folder, org_owner, creator, recipient.username, 'r', org_id)
        share_dir_to_group(org_repo, self.org_folder, org_owner, creator, org_group.id, 'rw', org_id)
        self.login_as(self.org_admin)

        with patch('seahub.base.middleware.CLOUD_MODE', False):
            shares = self.list_shared_folders()
        self.assertEqual([(share['repo_id'], share['share_type']) for share in shares],
                         [(self.repo_id, 'personal')])

        with patch('seahub.base.middleware.CLOUD_MODE', True), patch('seahub.base.middleware.MULTI_TENANCY', True):
            shares = self.list_shared_folders()
        self.assertCountEqual([(share['repo_id'], share['share_type']) for share in shares],
                              [(org_repo.id, 'personal'), (org_repo.id, 'group')])
        for share in shares:
            self.assertEqual(share['creator_email'], creator)
            self.assertFalse(share['is_owner'])

    @pytest.mark.skipif(TRAVIS, reason='Requires organization libraries')
    def test_org_repo_ownership_rpc_failure_returns_500_and_recovers(self):
        creator = self.org_admin.username
        org_id = self.org.org_id
        org_repo = self.org_repo
        org_owner = self.org_user.username
        self.addCleanup(self.remove_org_repo, org_repo.id)

        share_dir_to_user(org_repo, '/', org_owner, org_owner, creator, 'admin', org_id)
        recipient = self.create_user()
        self.addCleanup(self.remove_user, recipient.username)
        self.create_org_user(email=recipient.username)
        self.addCleanup(ccnet_api.remove_org_user, org_id, recipient.username)
        share_dir_to_user(org_repo, self.org_folder, org_owner, creator, recipient.username, 'r', org_id)
        self.login_as(self.org_admin)

        with patch('seahub.base.middleware.CLOUD_MODE', True), patch('seahub.base.middleware.MULTI_TENANCY', True):
            baseline = self.list_shared_folders()
            self.assertEqual([share['repo_id'] for share in baseline], [org_repo.id])

            with patch('seaserv.seafserv_threaded_rpc.get_org_id_by_repo_id',
                       side_effect=SearpcError('rpc timeout')):
                resp = self.client.get(self.url)
            self.assertEqual(resp.status_code, 500)

            recovered = self.list_shared_folders()
            self.assertEqual([share['repo_id'] for share in recovered], [org_repo.id])
