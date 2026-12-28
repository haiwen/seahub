import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APIRequestFactory, force_authenticate
from seaserv import ccnet_api, seafile_api

from seahub.organizations.api.admin.trash_libraries import OrgAdminTrashLibrary
from seahub.test_utils import BaseTestCase
from seahub.utils.db_api import RepoTrash, SeafileDB
from tests.common.utils import randstring


class AdminTrashLibraryTest(BaseTestCase):

    def setUp(self):
        self.created_repos = []
        self.created_users = []
        self.created_groups = []

    def tearDown(self):
        for repo_id in self.created_repos:
            try:
                seafile_api.remove_repo(repo_id)
            except Exception:
                pass
            try:
                seafile_api.del_repo_from_trash(repo_id)
            except Exception:
                pass

        for group_id in self.created_groups:
            try:
                ccnet_api.remove_group(group_id)
            except Exception:
                pass

        for username in self.created_users:
            try:
                self.remove_user(username)
            except Exception:
                pass

    def _create_temp_user(self):
        email = '%s@%s.com' % (randstring(6), randstring(6))
        user = self.create_user(email=email)
        self.created_users.append(user.username)
        return user

    def test_restore_permission_denied(self):
        self.login_as(self.admin_cannot_manage_library)
        url = reverse('api-v2.1-admin-trash-library', args=[str(uuid.uuid4())])
        resp = self.client.put(url)
        self.assertEqual(403, resp.status_code)

    def test_restore_not_found(self):
        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[str(uuid.uuid4())])
        resp = self.client.put(url)
        self.assertEqual(404, resp.status_code)

    def test_restore_non_org_repo_when_owner_exists(self):
        owner = self._create_temp_user()
        repo_id = seafile_api.create_repo(randstring(6), '', owner.username)
        self.created_repos.append(repo_id)
        seafile_api.remove_repo(repo_id)

        trash_repo = SeafileDB().get_trash_repo_by_id(repo_id)
        self.assertIsNotNone(trash_repo)
        self.assertEqual(trash_repo.owner_id, owner.username)
        self.assertEqual(trash_repo.org_id, -1)

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(seafile_api.get_repo_owner(repo_id), owner.username)

    def test_restore_non_org_repo_when_owner_deleted(self):
        owner = self._create_temp_user()
        owner_username = owner.username
        repo_id = seafile_api.create_repo(randstring(6), '', owner_username)
        self.created_repos.append(repo_id)

        # Deleting the user moves their repos into RepoTrash and removes the user.
        owner.delete()
        self.created_users.remove(owner_username)

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(seafile_api.get_repo_owner(repo_id), self.admin.username)

    def test_restore_non_org_group_repo_when_group_exists(self):
        group_id = ccnet_api.create_group(randstring(6), self.admin.username)
        self.created_groups.append(group_id)
        seafile_api.set_group_quota(group_id, -2)
        group_owner = '%s@seafile_group' % group_id

        repo_id = seafile_api.add_group_owned_repo(group_id, randstring(6), 'rw')
        self.assertIsNotNone(repo_id)
        self.created_repos.append(repo_id)
        seafile_api.remove_repo(repo_id)

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(seafile_api.get_repo_owner(repo_id), group_owner)

    def test_restore_non_org_group_repo_when_group_deleted(self):
        group_id = ccnet_api.create_group(randstring(6), self.admin.username)
        self.created_groups.append(group_id)
        seafile_api.set_group_quota(group_id, -2)

        repo_id = seafile_api.add_group_owned_repo(group_id, randstring(6), 'rw')
        self.assertIsNotNone(repo_id)
        self.created_repos.append(repo_id)
        seafile_api.remove_repo(repo_id)

        ccnet_api.remove_group(group_id)
        self.created_groups.remove(group_id)

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(seafile_api.get_repo_owner(repo_id), self.admin.username)
        self.assertEqual(seafile_api.get_group_repos_by_owner(self.admin.username), [])

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api.set_repo_owner')
    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api.restore_repo_from_trash', return_value=0)
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_keeps_existing_behavior(
        self, mock_get_trash_repo, mock_restore, mock_set_owner
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            repo_name='org-lib',
            head_id='0' * 40,
            owner_id='deleted@org.com',
            size=100,
            org_id=42,
            del_time=1700000000,
        )

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        mock_restore.assert_called_once_with(repo_id)
        mock_set_owner.assert_not_called()


class OrgAdminTrashLibraryTest(BaseTestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = OrgAdminTrashLibrary.as_view()
        self.org_id = 101
        self.org_admin = self.user
        self.org_admin.org = SimpleNamespace(org_id=self.org_id, is_staff=1)

    def _put(self, repo_id, org_id=None):
        target_org_id = self.org_id if org_id is None else org_id
        request = self.factory.put(
            f'/api/v2.1/org/{target_org_id}/admin/trash-libraries/{repo_id}/'
        )
        force_authenticate(request, user=self.org_admin)
        return self.view(request, org_id=str(target_org_id), repo_id=repo_id)

    def _delete(self, repo_id, org_id=None):
        target_org_id = self.org_id if org_id is None else org_id
        request = self.factory.delete(
            f'/api/v2.1/org/{target_org_id}/admin/trash-libraries/{repo_id}/'
        )
        force_authenticate(request, user=self.org_admin)
        return self.view(request, org_id=str(target_org_id), repo_id=repo_id)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id', return_value=None)
    def test_restore_not_found(self, mock_get_trash_repo, mock_pro):
        resp = self._put(str(uuid.uuid4()))
        self.assertEqual(404, resp.status_code)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_other_org_repo_forbidden(self, mock_get_trash_repo, mock_pro):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='member@other-org.com',
            org_id=999,
        )
        resp = self._put(repo_id)
        self.assertEqual(403, resp.status_code)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.set_org_repo_owner')
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.restore_repo_from_trash', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=object())
    @patch('seahub.organizations.api.admin.trash_libraries.org_user_exists', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_when_owner_exists(
        self, mock_get_trash_repo, mock_org_user_exists, mock_get_emailuser,
        mock_restore, mock_set_org_owner, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='member@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_restore.assert_called_once_with(repo_id)
        mock_set_org_owner.assert_not_called()

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.set_org_repo_owner', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.restore_repo_from_trash', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.org_user_exists', return_value=False)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_when_owner_deleted(
        self, mock_get_trash_repo, mock_org_user_exists, mock_get_emailuser,
        mock_restore, mock_set_org_owner, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_restore.assert_called_once_with(repo_id)
        mock_set_org_owner.assert_called_once_with(
            self.org_id, repo_id, self.org_admin.username
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.set_org_repo_owner')
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.restore_repo_from_trash', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_org_id_by_group', return_value=101)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_group', return_value=object())
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_group_repo_when_group_exists(
        self, mock_get_trash_repo, mock_get_group, mock_get_org_id,
        mock_restore, mock_set_org_owner, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_restore.assert_called_once_with(repo_id)
        mock_set_org_owner.assert_not_called()

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.set_org_repo_owner', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.restore_repo_from_trash', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_group', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_group_repo_when_group_deleted(
        self, mock_get_trash_repo, mock_get_group, mock_restore,
        mock_set_org_owner, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_restore.assert_called_once_with(repo_id)
        mock_set_org_owner.assert_called_once_with(
            self.org_id, repo_id, self.org_admin.username
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id', return_value=None)
    def test_delete_not_found(self, mock_get_trash_repo, mock_pro):
        resp = self._delete(str(uuid.uuid4()))
        self.assertEqual(404, resp.status_code)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_delete_other_org_repo_forbidden(self, mock_get_trash_repo, mock_pro):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='member@other-org.com',
            org_id=999,
        )
        resp = self._delete(repo_id)
        self.assertEqual(403, resp.status_code)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api.del_repo_from_trash', return_value=0)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_delete_org_repo_when_owner_deleted(
        self, mock_get_trash_repo, mock_del_trash, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._delete(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_del_trash.assert_called_once_with(repo_id)
