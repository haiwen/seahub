import os
import tempfile
import uuid
from types import SimpleNamespace
from unittest.mock import call, patch

from django.db import DatabaseError
from django.urls import reverse
from rest_framework.test import APIRequestFactory, force_authenticate
from seaserv import ccnet_api, seafile_api

from seahub.organizations.api.admin.trash_libraries import OrgAdminTrashLibrary
from seahub.test_utils import BaseTestCase
from seahub.utils.db_api import RepoTrash, SeafileDB
from tests.common.utils import randstring

try:
    from seahub.settings import LOCAL_PRO_DEV_ENV
except ImportError:
    LOCAL_PRO_DEV_ENV = False


class SeafileDBNameTest(BaseTestCase):

    def test_get_seafile_db_name_from_mysql_conf(self):
        cases = [
            ('[database]\ntype = mysql\ndb_name = custom_seafile\n', 'custom_seafile'),
            ('[database]\ndb_name = custom_seafile\n', 'custom_seafile'),
            ('[database]\ntype = mysql\n', 'seafile_db'),
            ('[fileserver]\nport = 8082\n', 'seafile_db'),
            ('[database]\ntype = sqlite\n', ''),
        ]
        for conf_content, expected in cases:
            with tempfile.TemporaryDirectory() as tmpdir:
                conf_path = os.path.join(tmpdir, 'seafile.conf')
                with open(conf_path, 'w') as f:
                    f.write(conf_content)

                env = {
                    'SEAFILE_MYSQL_DB_SEAFILE_DB_NAME': '',
                    'SEAFILE_CENTRAL_CONF_DIR': tmpdir,
                    'SEAFILE_DATA_DIR': '',
                }
                with patch.dict(os.environ, env, clear=False):
                    db_api = SeafileDB()
                    self.assertEqual(db_api.db_name, expected)

    def test_get_trash_repo_by_id_raises_when_db_name_empty(self):
        db_api = SeafileDB()
        db_api.db_name = ''
        with self.assertRaises(ValueError):
            db_api.get_trash_repo_by_id(str(uuid.uuid4()))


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
        if not LOCAL_PRO_DEV_ENV:
            return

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
        if not LOCAL_PRO_DEV_ENV:
            return

        group_id = ccnet_api.create_group(randstring(6), self.admin.username)
        self.created_groups.append(group_id)
        seafile_api.set_group_quota(group_id, -2)
        group_owner = '%s@seafile_group' % group_id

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
        group_repo_ids = [r.repo_id for r in seafile_api.get_group_repos_by_owner(group_owner)]
        self.assertNotIn(repo_id, group_repo_ids)

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.CcnetDB.get_group_org_info', return_value=(12, None))
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_non_org_group_repo_branch_when_group_exists(
        self, mock_get_trash_repo, mock_group_org_info, mock_seafile_api
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=-1,
        )

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [call.restore_repo_from_trash(repo_id)],
        )

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.CcnetDB.get_group_org_info', return_value=None)
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_non_org_group_repo_branch_when_group_deleted(
        self, mock_get_trash_repo, mock_group_org_info, mock_seafile_api
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_repo_owner.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=-1,
        )

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_repo_owner(repo_id, self.admin.username),
            ],
        )

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_keeps_existing_behavior(
        self, mock_get_trash_repo, mock_seafile_api
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        for org_id in (42, 0, None):
            mock_seafile_api.reset_mock()
            mock_seafile_api.restore_repo_from_trash.return_value = 0
            repo_id = str(uuid.uuid4())
            mock_get_trash_repo.return_value = RepoTrash(
                repo_id=repo_id,
                repo_name='org-lib',
                head_id='0' * 40,
                owner_id='deleted@org.com',
                size=100,
                org_id=org_id,
                del_time=1700000000,
            )

            self.login_as(self.admin)
            url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
            resp = self.client.put(url)
            self.assertEqual(200, resp.status_code)
            self.assertEqual(
                mock_seafile_api.mock_calls,
                [call.restore_repo_from_trash(repo_id)],
            )

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_rpc_failure_does_not_set_owner(
        self, mock_get_trash_repo, mock_get_emailuser, mock_seafile_api
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = -1
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@example.com',
            org_id=-1,
        )

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(500, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [call.restore_repo_from_trash(repo_id)],
        )

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_set_owner_failure_returns_500(
        self, mock_get_trash_repo, mock_get_emailuser, mock_seafile_api
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_repo_owner.return_value = -1
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@example.com',
            org_id=-1,
        )

        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(500, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_repo_owner(repo_id, self.admin.username),
            ],
        )

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_invalid_or_empty_owner_returns_500(
        self, mock_get_trash_repo, mock_seafile_api
    ):
        self.login_as(self.admin)
        for bad_owner in (
            None, '', 'abc@seafile_group', '@seafile_group', '12@seafile_group_invalid',
            '1_2@seafile_group', '+12@seafile_group', '１２@seafile_group', '0@seafile_group',
        ):
            repo_id = str(uuid.uuid4())
            mock_get_trash_repo.return_value = RepoTrash(
                repo_id=repo_id,
                owner_id=bad_owner,
                org_id=-1,
            )
            url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
            resp = self.client.put(url)
            self.assertEqual(500, resp.status_code)
            mock_seafile_api.restore_repo_from_trash.assert_not_called()

    @patch('seahub.api2.endpoints.admin.trash_libraries.seafile_api')
    @patch('seahub.api2.endpoints.admin.trash_libraries.CcnetDB.get_group_org_info', side_effect=DatabaseError('db down'))
    @patch('seahub.api2.endpoints.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_group_db_error_returns_500_without_restoring(
        self, mock_get_trash_repo, mock_group_info, mock_seafile_api
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=-1,
        )
        self.login_as(self.admin)
        url = reverse('api-v2.1-admin-trash-library', args=[repo_id])
        resp = self.client.put(url)
        self.assertEqual(500, resp.status_code)
        mock_seafile_api.restore_repo_from_trash.assert_not_called()


class OrgAdminTrashLibraryTest(BaseTestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = OrgAdminTrashLibrary.as_view()
        self.org_id = 101
        self.org_admin = self.user
        self.org_admin.org = SimpleNamespace(org_id=self.org_id, is_staff=1)

    def _put(self, repo_id, org_id=None, user=None):
        target_org_id = self.org_id if org_id is None else org_id
        request = self.factory.put(
            f'/api/v2.1/org/{target_org_id}/admin/trash-libraries/{repo_id}/'
        )
        force_authenticate(request, user=user or self.org_admin)
        return self.view(request, org_id=str(target_org_id), repo_id=repo_id)

    def _delete(self, repo_id, org_id=None, user=None):
        target_org_id = self.org_id if org_id is None else org_id
        request = self.factory.delete(
            f'/api/v2.1/org/{target_org_id}/admin/trash-libraries/{repo_id}/'
        )
        force_authenticate(request, user=user or self.org_admin)
        return self.view(request, org_id=str(target_org_id), repo_id=repo_id)

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    def test_non_org_admin_or_mismatched_url_org_forbidden(
        self, mock_seafile_api, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        # Forged URL org_id different from org_admin's org_id
        resp = self._put(repo_id, org_id=999)
        self.assertEqual(403, resp.status_code)
        resp = self._delete(repo_id, org_id=999)
        self.assertEqual(403, resp.status_code)

        # Non-staff org user
        non_staff = SimpleNamespace(username='member@org.com', is_authenticated=True,
                                    org=SimpleNamespace(org_id=self.org_id, is_staff=0))
        resp = self._put(repo_id, user=non_staff)
        self.assertEqual(403, resp.status_code)
        resp = self._delete(repo_id, user=non_staff)
        self.assertEqual(403, resp.status_code)

        mock_seafile_api.restore_repo_from_trash.assert_not_called()
        mock_seafile_api.del_repo_from_trash.assert_not_called()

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
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.org_user_exists', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=object())
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_when_owner_exists(
        self, mock_get_trash_repo, mock_get_emailuser, mock_org_user_exists,
        mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='member@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [call.restore_repo_from_trash(repo_id)],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.org_user_exists', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_when_owner_deleted_even_if_org_user_residual(
        self, mock_get_trash_repo, mock_get_emailuser, mock_org_user_exists,
        mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_org_repo_owner.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_org_repo_owner(self.org_id, repo_id, self.org_admin.username),
            ],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.org_user_exists', return_value=False)
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=object())
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_when_owner_removed_from_org(
        self, mock_get_trash_repo, mock_get_emailuser, mock_org_user_exists,
        mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_org_repo_owner.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='former@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_org_repo_owner(self.org_id, repo_id, self.org_admin.username),
            ],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.org_user_exists', side_effect=DatabaseError('db down'))
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=object())
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_db_error_does_not_reassign_owner(
        self, mock_get_trash_repo, mock_get_emailuser, mock_org_user_exists,
        mock_seafile_api, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='member@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(500, resp.status_code)
        mock_seafile_api.restore_repo_from_trash.assert_not_called()

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.get_group_org_info', return_value=(12, 101))
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_group_repo_when_group_exists(
        self, mock_get_trash_repo, mock_group_org_info,
        mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [call.restore_repo_from_trash(repo_id)],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.get_group_org_info', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_group_repo_when_group_deleted(
        self, mock_get_trash_repo, mock_group_org_info, mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_org_repo_owner.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(200, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_org_repo_owner(self.org_id, repo_id, self.org_admin.username),
            ],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.CcnetDB.get_group_org_info', return_value=(12, 999))
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_group_repo_in_other_org_forbidden(
        self, mock_get_trash_repo, mock_group_org_info, mock_seafile_api, mock_pro
    ):
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='12@seafile_group',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(403, resp.status_code)
        mock_seafile_api.restore_repo_from_trash.assert_not_called()

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_rpc_failure_does_not_set_owner(
        self, mock_get_trash_repo, mock_get_emailuser, mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = -1
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(500, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [call.restore_repo_from_trash(repo_id)],
        )

    @patch('seahub.api2.permissions.is_pro_version', return_value=True)
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.ccnet_api.get_emailuser', return_value=None)
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_restore_org_repo_set_owner_failure_returns_500(
        self, mock_get_trash_repo, mock_get_emailuser, mock_seafile_api, mock_pro
    ):
        mock_seafile_api.restore_repo_from_trash.return_value = 0
        mock_seafile_api.set_org_repo_owner.return_value = -1
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._put(repo_id)
        self.assertEqual(500, resp.status_code)
        self.assertEqual(
            mock_seafile_api.mock_calls,
            [
                call.restore_repo_from_trash(repo_id),
                call.set_org_repo_owner(self.org_id, repo_id, self.org_admin.username),
            ],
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
    @patch('seahub.organizations.api.admin.trash_libraries.seafile_api')
    @patch('seahub.organizations.api.admin.trash_libraries.SeafileDB.get_trash_repo_by_id')
    def test_delete_org_repo_when_owner_deleted(
        self, mock_get_trash_repo, mock_seafile_api, mock_pro
    ):
        mock_seafile_api.del_repo_from_trash.return_value = 0
        repo_id = str(uuid.uuid4())
        mock_get_trash_repo.return_value = RepoTrash(
            repo_id=repo_id,
            owner_id='deleted@org.com',
            org_id=self.org_id,
        )
        resp = self._delete(repo_id)
        self.assertEqual(200, resp.status_code)
        mock_seafile_api.del_repo_from_trash.assert_called_once_with(repo_id)
