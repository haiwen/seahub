import os
import json
from urllib.parse import urlencode

import pytest
from django.db import DatabaseError
from django.urls import reverse
from mock import patch
from pysearpc import SearpcError

import seaserv
from seaserv import ccnet_api, seafile_api

from tests.common.utils import randstring

from seahub.constants import PERMISSION_PREVIEW, PERMISSION_PREVIEW_EDIT
from seahub.base.templatetags.seahub_tags import email2nickname, email2contact_email
from seahub.profile.models import Profile
from seahub.share.models import ExtraSharePermission, RepoShareCreator
from seahub.share.utils import share_dir_to_group, share_dir_to_user
from seahub.test_utils import BaseTestCase, TRAVIS


class DirSharedItemsTest(BaseTestCase):

    def setUp(self):
        self.user_name = self.user.username
        self.admin_name = self.admin.username

        self.repo_id = self.repo.id
        self.folder_path = self.folder

        self.group_id = self.group.id

    def tearDown(self):
        self.remove_repo()
        self.remove_group()
        if not TRAVIS:
            self.remove_org_repo()

    def share_repo_to_user_and_group(self):

        # share repo to user
        seafile_api.share_repo(self.repo_id,
                self.user_name, self.admin_name, 'rw')

        # share repo to group
        seafile_api.set_group_repo(self.repo_id,
                self.group_id, self.user_name, 'rw')

    def share_org_repo_to_org_user_and_org_group(self):

        seaserv.seafserv_threaded_rpc.org_add_share(self.org.org_id, self.org_repo.repo_id, 
                                                    self.org_user.username, self.org_admin.username,
                                                    'rw')
        seafile_api.add_org_group_repo(self.org_repo.repo_id, self.org.org_id,
                                       self.org_group.id, self.org_user.username, 'rw')

    def share_folder_to_user_and_group(self):

        # share folder to user
        seafile_api.share_subdir_to_user(self.repo_id,
                self.folder_path, self.user_name, self.admin_name, 'rw')

        # share folder to group
        seafile_api.share_subdir_to_group(self.repo_id,
                self.folder_path, self.user_name, self.group_id, 'rw')

    def share_org_folder_to_org_user_and_org_group(self):
        seafile_api.org_share_subdir_to_user(self.org.org_id,
                                             self.org_repo.repo_id, 
                                             self.org_folder,
                                             self.org_user.username,
                                             self.org_admin.username,
                                             'rw')

        seafile_api.org_share_subdir_to_group(self.org.org_id, self.org_repo.repo_id,
                                              self.org_folder, self.org_user.username, 
                                              self.org_group.id, 'rw')

    # test get request
    def test_can_list_repo_share_info(self):

        self.share_repo_to_user_and_group()

        self.login_as(self.user)

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=user,group' % self.repo_id)

        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp) == 2

    def test_can_list_folder_share_info(self):

        self.share_folder_to_user_and_group()

        self.login_as(self.user)

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user,group' % (
            self.repo_id, self.folder))

        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp) == 2
        for item in json_resp:
            for field in ('creator_email', 'creator_name', 'creator_contact_email'):
                self.assertEqual(item[field], '')

    def test_library_admin_creates_and_deletes_user_and_group_folder_shares(self):
        admin = self.create_user()
        self.addCleanup(self.remove_user, admin.username)
        ccnet_api.group_add_member(self.group_id, self.user_name, admin.username)
        seafile_api.share_repo(self.repo_id, self.user_name, admin.username, 'rw')
        ExtraSharePermission.objects.create_share_permission(self.repo_id, admin.username, 'admin')
        self.login_as(admin)

        url = reverse('api2-dir-shared-items', args=[self.repo_id])
        info_url = reverse('api-v2.1-repo-folder-share-info')
        creator_info = {
            'creator_email': admin.username,
            'creator_name': email2nickname(admin.username),
            'creator_contact_email': email2contact_email(admin.username),
        }
        for share_type, field, recipient in (
                ('user', 'username', self.admin_name), ('group', 'group_id', self.group_id)):
            with self.subTest(share_type=share_type):
                resp = self.client.put(
                    f'{url}?{urlencode({"p": self.folder_path})}',
                    urlencode({'share_type': share_type, field: recipient}),
                    'application/x-www-form-urlencoded',
                )
                self.assertEqual(resp.status_code, 200)
                result = resp.json()
                self.assertEqual(result['failed'], [])
                self.assertEqual(len(result['success']), 1)
                created_share = result['success'][0]
                creator_row = RepoShareCreator.objects.get(
                    origin_repo_id=self.repo_id, share_type=share_type, share_to=str(recipient))
                self.assertEqual(creator_row.shared_repo_id, result['virtual_repo_id'])

                resp = self.client.get(url, {'p': self.folder_path, 'share_type': share_type})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(len(resp.json()), 1)
                listed_share = resp.json()[0]

                resp = self.client.get(info_url, {'repo_id': self.repo_id, 'share_to': share_type})
                self.assertEqual(resp.status_code, 200)
                folder_share, = [item for item in resp.json()['share_info_list']
                                 if item['path'] == f'{self.folder_path}/']
                for share in (created_share, listed_share, folder_share):
                    self.assertEqual({field: share[field] for field in creator_info}, creator_info)

                params = urlencode({'p': self.folder_path, 'share_type': share_type, field: recipient})
                resp = self.client.delete(f'{url}?{params}')
                self.assertEqual(resp.status_code, 200)
                self.assertFalse(RepoShareCreator.objects.filter(pk=creator_row.pk).exists())

    def test_list_with_invalid_user_permission(self):

        self.share_folder_to_user_and_group()

        self.login_as(self.admin)

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user,group' % (
            self.repo_id, self.folder))

        self.assertEqual(403, resp.status_code)

    def test_share_creator_info_is_visible_only_to_repo_admins(self):
        member = self.create_user()
        self.addCleanup(self.remove_user, member.username)
        profile = Profile.objects.add_or_update(
            self.user_name, nickname='Share Owner', contact_email='share-owner@example.com')
        seafile_api.share_repo(self.repo_id, self.user_name, member.username, 'r')
        share_dir_to_user(self.repo, '/', self.user_name, self.user_name, self.admin_name, 'admin')
        share_dir_to_user(self.repo, self.folder_path, self.user_name, self.user_name, self.admin_name, 'r')
        share_dir_to_group(self.repo, self.folder_path, self.user_name, self.user_name, self.group_id, 'r')
        creator_info = {
            'creator_email': self.user_name,
            'creator_name': profile.nickname,
            'creator_contact_email': profile.contact_email,
        }
        empty_info = dict.fromkeys(creator_info, '')

        url = reverse('api2-dir-shared-items', args=[self.repo_id])
        for user, expected in ((member, empty_info), (self.user, creator_info), (self.admin, creator_info)):
            with self.subTest(user=user.username):
                self.logout()
                self.login_as(user)
                resp = self.client.get(url, {'p': self.folder_path})
                self.assertEqual(resp.status_code, 200)
                items = resp.json()
                self.assertCountEqual([item['share_type'] for item in items], ['user', 'group'])
                for item in items:
                    self.assertEqual({field: item[field] for field in expected}, expected)

    def test_list_without_share_type_arg(self):

        self.share_folder_to_user_and_group()

        self.login_as(self.user)

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s' % (
            self.repo_id, self.folder))

        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp) == 2

    # test put request
    def test_share_nonexistent_repo(self):
        self.login_as(self.user)

        repo_id = '00000000-0000-0000-0000-000000000000'
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % repo_id,
            "share_type=user&username=%s" % self.admin.email,
            'application/x-www-form-urlencoded',
        )

        self.assertEqual(404, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual('Library %s not found.' % repo_id, json_resp['error_msg'])

    def test_can_share_repo_to_users(self):
        self.login_as(self.user)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % self.repo_id,
            "share_type=user&username=%s" % self.admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 1
        assert json_resp['success'][0]['permission'] == 'r'

        # test share failed when share the same item to the same user
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % self.repo_id,
            "share_type=user&username=%s" % self.admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_share_repo_to_org_users(self):
        self.login_as(self.org_user)
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % self.org_repo.id,
            "share_type=user&username=%s" % self.org_admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 1
        assert json_resp['success'][0]['permission'] == 'r'

        # test share failed when share the same item to the same user
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % self.org_repo.id,
            "share_type=user&username=%s" % self.org_admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    def test_can_share_folder_to_users(self):
        self.login_as(self.user)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=user&username=%s" % self.admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 1
        assert json_resp['success'][0]['permission'] == 'r'

        # test share failed when share the same item to the same user
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=user&username=%s" % self.admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    def test_case_variant_duplicate_folder_share_preserves_creator(self):
        library_admin = self.create_user()
        self.addCleanup(self.remove_user, library_admin.username)
        share_dir_to_user(self.repo, '/', self.user_name, self.user_name, library_admin.username, 'admin')

        url = reverse('api2-dir-shared-items', args=[self.repo_id])
        url = f'{url}?{urlencode({"p": self.folder_path})}'
        self.login_as(self.user)
        resp = self.client.put(url, urlencode({'share_type': 'user', 'username': self.admin_name}),
                               'application/x-www-form-urlencoded')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()['success']), 1)
        creator = RepoShareCreator.objects.get(shared_repo_id=resp.json()['virtual_repo_id'],
                                               share_type='user', share_to=self.admin_name)
        self.assertEqual(creator.creator, self.user_name)

        self.logout()
        self.login_as(library_admin)
        resp = self.client.put(url, urlencode({'share_type': 'user', 'username': self.admin_name.upper()}),
                               'application/x-www-form-urlencoded')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['success'], [])
        failure, = resp.json()['failed']
        self.assertIn('has been shared with', failure['error_msg'])
        creator.refresh_from_db()
        self.assertEqual(creator.creator, self.user_name)

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_share_folder_to_org_users(self):
        self.login_as(self.org_user)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.org_repo.id,
                                                       self.org_folder),
            "share_type=user&username=%s" % self.org_admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 1
        assert json_resp['success'][0]['permission'] == 'r'

        # test share failed when share the same item to the same user
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.org_repo.id,
                                                       self.org_folder),
            "share_type=user&username=%s" % self.org_admin.email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    def test_can_share_repo_to_groups(self):
        self.login_as(self.user)

        grp1 = self.group
        grp2 = self.create_group(group_name="test-grp2",
                                 username=self.user.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.repo.id),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 2
        assert json_resp['success'][0]['permission'] == 'rw'

        # test share failed when share the same item to the same group
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.repo.id),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_share_repo_to_groups_with_perms(self):
        self.login_as(self.user)

        grp1 = self.group
        grp2 = self.create_group(group_name="test-grp2",
                                 username=self.user.username)

        for g, perm in [(grp1, PERMISSION_PREVIEW), (grp2, PERMISSION_PREVIEW_EDIT)]:
            resp = self.client.put(
                '/api2/repos/%s/dir/shared_items/?p=/' % (self.repo.id),
                "share_type=group&&group_id=%d&permission=%s" % (g.id, perm),
                'application/x-www-form-urlencoded',
            )
            self.assertEqual(200, resp.status_code)
            json_resp = json.loads(resp.content)
            assert len(json_resp['success']) == 1
            assert json_resp['success'][0]['permission'] == perm

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_share_repo_to_org_groups(self):
        self.login_as(self.org_user)
        grp1 = self.org_group
        grp2 = self.create_org_group(group_name='test-org-grp2',
                                     username=self.org_user.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.org_repo.id),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 2
        assert json_resp['success'][0]['permission'] == 'rw'

        # test share failed when share the same item to the same group
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.org_repo.id),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    def test_can_share_folder_to_groups(self):
        self.login_as(self.user)

        grp1 = self.group
        grp2 = self.create_group(group_name="test-grp2",
                                 username=self.user.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 2
        assert json_resp['success'][0]['permission'] == 'rw'

        # test share failed when share the same item to the same group
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert 'has been shared with' in json_resp['failed'][0]['error_msg']

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_share_folder_to_org_groups(self):
        self.login_as(self.org_user)

        grp1 = self.org_group
        grp2 = self.create_org_group(group_name="test-org-grp2",
                                     username=self.org_user.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.org_repo.id,
                                                       self.org_folder),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['success']) == 2
        assert json_resp['success'][0]['permission'] == 'rw'

        # test share failed when share the same item to the same group
        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.org_repo.id,
                                                       self.org_folder),
            "share_type=group&group_id=%d&group_id=%d&permission=rw" % (grp1.id, grp2.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)

    def test_share_to_group_if_not_group_member(self):
        self.login_as(self.user)

        grp = self.create_group(group_name="test-grp2",
                                 username=self.admin.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.repo.id),
            "share_type=group&group_id=%d&permission=rw" % (grp.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['failed']) == 1
        assert len(json_resp['success']) == 0
        assert json_resp['failed'][0]['error_msg'] == 'Permission denied.'

    @patch('seahub.api2.endpoints.dir_shared_items.config')
    def test_share_to_group_if_not_group_member_2(self, mock_settings):

        mock_settings.ENABLE_SHARE_TO_ALL_GROUPS.return_value = True

        self.login_as(self.user)

        grp = self.create_group(group_name="test-grp2",
                                 username=self.admin.username)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % (self.repo.id),
            "share_type=group&group_id=%d&permission=rw" % (grp.id),
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['failed']) == 0
        assert len(json_resp['success']) == 1
        assert json_resp['success'][0]['group_info']['id'] == grp.id

    def test_share_with_invalid_email(self):
        self.login_as(self.user)
        invalid_email = '%s' % randstring(6)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=user&username=%s" % invalid_email,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['failed']) == 1
        assert invalid_email in json_resp['failed'][0]['email']

    def test_share_with_unregistered_user(self):
        self.login_as(self.user)
        unregistered_user = '%s@%s.com' % (randstring(6), randstring(6))

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=%s' % (self.repo.id,
                                                       self.folder),
            "share_type=user&username=%s" % unregistered_user,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert len(json_resp['failed']) == 1
        assert unregistered_user in json_resp['failed'][0]['email']

    def test_share_with_invalid_ownership(self):

        self.share_repo_to_user_and_group()

        # admin can visit user sub-folder with 'rw' permission
        assert seafile_api.check_permission_by_path(self.repo.id,
                '/', self.admin.username) == 'rw'

        self.login_as(self.admin)

        resp = self.client.put(
            '/api2/repos/%s/dir/shared_items/?p=/' % self.repo.id,
            "share_type=user&username=%s" % self.admin.username,
            'application/x-www-form-urlencoded',
        )
        self.assertEqual(403, resp.status_code)

    # test post request
    def test_can_modify_user_repo_share_perm(self):
        self.share_repo_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.repo.id,
            self.admin.username), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=user' % self.repo_id)
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_modify_org_user_repo_share_perm(self):
        self.share_org_repo_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.org_repo.id,
            self.org_admin.username), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=user' % self.org_repo.repo_id)
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    def test_can_modify_user_folder_share_perm(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            self.admin.username), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user' % (
            self.repo.id,
            self.folder))
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_modify_org_user_folder_share_perm(self):
        self.share_org_folder_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.org_repo.id,
            self.org_folder,
            self.org_admin.username), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user' % (
            self.org_repo.id,
            self.org_folder))
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'


    def test_can_modify_group_repo_share_perm(self):
        self.share_repo_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
            self.repo.id,
            self.group.id), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=group' % self.repo_id)
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_modify_org_group_repo_share_perm(self):
        self.share_org_repo_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
            self.org_repo.id,
            self.org_group.id), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=group' % self.org_repo.id)
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    def test_can_modify_group_folder_share_perm(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group&group_id=%d' % (
            self.repo.id,
            self.folder,
            self.group.id), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group' %
                (self.repo_id, self.folder))
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_modify_org_group_folder_share_perm(self):
        self.share_org_folder_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group&group_id=%d' % (
            self.org_repo.id,
            self.org_folder,
            self.org_group.id), {
                'permission': 'r'
            }
        )
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group' %
                (self.org_repo.id, self.org_folder))
        json_resp = json.loads(resp.content)
        assert json_resp[0]['permission'] == 'r'

    def test_modify_with_invalid_email(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        invalid_email = '%s' % randstring(6)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            invalid_email), {
                'permission': 'r'
            }
        )
        self.assertEqual(400, resp.status_code)

    def test_modify_with_unregistered_user(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        unregistered_user = '%s@%s.com' % (randstring(6), randstring(6))

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            unregistered_user), {
                'permission': 'r'
            }
        )
        self.assertEqual(400, resp.status_code)

    def test_modify_with_invalid_ownership(self):

        self.share_repo_to_user_and_group()

        # admin can visit user sub-folder with 'rw' permission
        assert seafile_api.check_permission_by_path(self.repo.id,
                '/', self.admin.username) == 'rw'

        self.login_as(self.admin)

        resp = self.client.post('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.repo.id,
            self.admin.username), {
                'permission': 'r'
            }
        )
        self.assertEqual(403, resp.status_code)

    # test delete request
    def test_can_unshare_repo_to_user(self):
        self.share_repo_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.repo.id, self.admin.username))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=user' % self.repo_id)
        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_unshare_org_repo_to_org_user(self):
        self.share_org_repo_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.org_repo.id, self.org_admin.username))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=user' % self.org_repo.id)
        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def test_can_unshare_folder_to_user(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            self.admin.username
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user' % (
            self.repo.id,
            self.folder))

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_unshare_org_folder_to_org_user(self):
        self.share_org_folder_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.org_repo.id,
            self.org_folder,
            self.org_admin.username
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user' % (
            self.org_repo.id,
            self.org_folder))

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def test_can_unshare_repo_to_group(self):
        self.share_repo_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
            self.repo.id,
            self.group.id
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=group' % self.repo.id)

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def test_repo_admin_can_unshare_repo_to_group(self):
        self.share_repo_to_admin_with_admin_permission()
        self.share_repo_to_group_with_rw_permission()
        self.login_as(self.admin)

        with patch.object(seafile_api, 'unset_group_repo', wraps=seafile_api.unset_group_repo) as unset_group_repo:
            resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
                self.repo_id, self.group_id))

        self.assertEqual(200, resp.status_code)
        unset_group_repo.assert_called_once_with(self.repo_id, self.group_id, self.user_name)
        self.assertNotIn(self.repo_id, seafile_api.get_group_repoids(self.group_id))

    @pytest.mark.skipif(TRAVIS, reason='Requires department libraries')
    def test_department_admin_cannot_unshare_owning_group(self):
        department_id = ccnet_api.create_group('test_department', self.user_name, parent_group_id=-1)
        self.addCleanup(ccnet_api.remove_group, department_id)
        seafile_api.set_group_quota(department_id, -2)
        repo_id = seafile_api.add_group_owned_repo(department_id, 'Department library', 'rw')
        self.assertTrue(repo_id)
        self.addCleanup(self.remove_repo, repo_id)
        self.assertTrue(ccnet_api.check_group_staff(department_id, self.user_name))
        self.assertEqual('rw', seaserv.check_permission(repo_id, self.user_name))
        self.login_as(self.user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
            repo_id, department_id))

        self.assertEqual(403, resp.status_code)
        self.assertEqual(f'{department_id}@seafile_group', seafile_api.get_repo_owner(repo_id))
        self.assertIn(repo_id, seafile_api.get_group_repoids(department_id))

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_unshare_org_repo_to_org_group(self):
        self.share_org_repo_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=group&group_id=%d' % (
            self.org_repo.id,
            self.org_group.id
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=/&share_type=group' % self.org_repo.id)

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def test_can_unshare_folder_to_group(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group&group_id=%d' % (
            self.repo.id,
            self.folder,
            self.group.id
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group' % (
            self.repo.id, self.folder))

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    @pytest.mark.skipif(TRAVIS, reason="") # pylint: disable=E1101
    def test_can_unshare_org_folder_to_org_group(self):
        self.share_org_folder_to_org_user_and_org_group()
        self.login_as(self.org_user)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group&group_id=%d' % (
            self.org_repo.id,
            self.org_folder,
            self.org_group.id
        ))
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] is True

        resp = self.client.get('/api2/repos/%s/dir/shared_items/?p=%s&share_type=group' % (
            self.org_repo.id, self.org_folder))

        json_resp = json.loads(resp.content)
        assert len(json_resp) == 0

    def test_unshare_with_invalid_email(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)
        invalid_email = '%s' % randstring(6)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            invalid_email
        ))
        self.assertEqual(400, resp.status_code)

    def test_unshare_with_unregistered_user(self):
        self.share_folder_to_user_and_group()
        self.login_as(self.user)

        unregistered_user = '%s@%s.com' % (randstring(6), randstring(6))

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=%s&share_type=user&username=%s' % (
            self.repo.id,
            self.folder,
            unregistered_user
        ))
        self.assertEqual(200, resp.status_code)

    def test_unshare_with_invalid_ownership(self):

        self.share_repo_to_user_and_group()

        # admin can visit user sub-folder with 'rw' permission
        assert seafile_api.check_permission_by_path(self.repo.id,
                '/', self.admin.username) == 'rw'

        self.login_as(self.admin)

        resp = self.client.delete('/api2/repos/%s/dir/shared_items/?p=/&share_type=user&username=%s' % (
            self.repo.id,
            self.admin.username
        ))
        self.assertEqual(403, resp.status_code)

    def test_creator_write_failure_rolls_back_folder_share_and_allows_retry(self):
        self.login_as(self.user)
        url = '/api2/repos/%s/dir/shared_items/?%s' % (self.repo.id, urlencode({'p': self.folder}))

        for share_type, payload in (
                ('user', {'share_type': 'user', 'username': self.admin.username}),
                ('group', {'share_type': 'group', 'group_id': self.group.id})):
            with self.subTest(share_type=share_type):
                with patch('seahub.share.models.RepoShareCreator.objects.set_creator',
                           side_effect=DatabaseError('db write failed')):
                    resp = self.client.put(url, urlencode(payload), 'application/x-www-form-urlencoded')
                self.assertEqual(200, resp.status_code)
                data = resp.json()
                self.assertEqual(data['success'], [])
                self.assertEqual(len(data['failed']), 1)

                list_resp = self.client.get(
                    '/api2/repos/%s/dir/shared_items/' % self.repo.id,
                    {'p': self.folder, 'share_type': share_type},
                )
                self.assertEqual(200, list_resp.status_code)
                self.assertEqual(list_resp.json(), [])
                self.assertFalse(RepoShareCreator.objects.filter(
                    origin_repo_id=self.repo.id, share_type=share_type).exists())

                retry_resp = self.client.put(url, urlencode(payload), 'application/x-www-form-urlencoded')
                self.assertEqual(200, retry_resp.status_code)
                retry_data = retry_resp.json()
                self.assertEqual(retry_data['failed'], [])
                self.assertEqual(len(retry_data['success']), 1)
                self.assertEqual(retry_data['success'][0]['creator_email'], self.user.username)
                self.assertTrue(RepoShareCreator.objects.filter(
                    origin_repo_id=self.repo.id, share_type=share_type).exists())

    def test_creator_write_and_rollback_failure_reports_failed(self):
        self.login_as(self.user)
        url = '/api2/repos/%s/dir/shared_items/?%s' % (self.repo.id, urlencode({'p': self.folder}))
        payload = urlencode({'share_type': 'user', 'username': self.admin.username})

        with patch('seahub.share.models.RepoShareCreator.objects.set_creator',
                   side_effect=DatabaseError('db write failed')), \
                patch('seahub.share.utils.seafile_api.unshare_subdir_for_user',
                      side_effect=SearpcError('rollback failed')):
            resp = self.client.put(url, payload, 'application/x-www-form-urlencoded')

        self.assertEqual(200, resp.status_code)
        data = resp.json()
        self.assertEqual(data['success'], [])
        self.assertEqual(len(data['failed']), 1)
        self.assertIn('Share was created', data['failed'][0]['error_msg'])
