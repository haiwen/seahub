# -*- coding: utf-8 -*-
from datetime import timedelta
from io import BytesIO
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook
from seaserv import ccnet_api, seafile_api
from tests.common.utils import randstring
from django.urls import reverse
from seahub.base.accounts import User
from seahub.constants import DEFAULT_USER, GUEST_USER
from seahub.invitations.models import Invitation
from seahub.test_utils import BaseTestCase
from seahub.auth.utils import get_virtual_id_by_email
from seahub.base.templatetags.seahub_tags import email2nickname, \
        email2contact_email
from seahub.profile.models import DetailedProfile
from seahub.share.models import FileShare, UploadLinkShare
from seahub.auth.models import SocialAuthUser
from seahub.utils.file_size import get_file_size_unit
from mock import patch

try:
    from seahub.settings import LOCAL_PRO_DEV_ENV
except ImportError:
    LOCAL_PRO_DEV_ENV = False

class AdminUsersTest(BaseTestCase):

    def setUp(self):
        self.url = reverse('api-v2.1-admin-users')
        self.tmp_email = '%s@email.com' % randstring(10)

    def tearDown(self):
        self.remove_user(self.tmp_email)

    def test_get_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_post_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.post(self.url)
        self.assertEqual(403, resp.status_code)

    def test_get_users(self):
        self.login_as(self.admin)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)

        assert 'email' in json_resp['data'][0]
        assert 'name' in json_resp['data'][0]
        assert 'contact_email' in json_resp['data'][0]
        assert 'is_staff' in json_resp['data'][0]
        assert 'is_active' in json_resp['data'][0]
        assert 'create_time' in json_resp['data'][0]
        assert 'quota_total' in json_resp['data'][0]
        assert 'quota_usage' in json_resp['data'][0]

    def test_get_with_invalid_user_permission(self):
        self.login_as(self.user)

        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_create_user(self):
        self.login_as(self.admin)

        data = {
            "email": self.tmp_email,
            "password": 'password',
        }

        resp = self.client.post(self.url, json.dumps(data),
                'application/json')

        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['contact_email'] == self.tmp_email

        ccnet_email = ccnet_api.get_emailuser(json_resp['email'])

        self.remove_user(ccnet_email.email)

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_create_user_logs_user_id_and_contact_email(self, mock_has_permission):
        mock_has_permission.return_value = True
        self.login_as(self.admin)

        data = {
            "email": self.tmp_email,
            "password": 'password',
        }

        resp = self.client.post(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)
        created_user_id = json.loads(resp.content)['email']

        try:
            log_url = reverse('api-v2.1-admin-admin-operation-logs')
            log_resp = self.client.get(log_url)
            self.assertEqual(200, log_resp.status_code)
            json_resp = json.loads(log_resp.content)
            assert json_resp['total_count'] == 1
            log = json_resp['data'][0]
            assert log['operation'] == 'user_add'
            assert log['detail']['email'] == created_user_id
            assert log['detail']['contact_email'] == self.tmp_email

            # Clicking the logged user id resolves to the user detail endpoint.
            user_url = reverse('api-v2.1-admin-user', args=[log['detail']['email']])
            user_resp = self.client.get(user_url)
            self.assertEqual(200, user_resp.status_code)
            assert json.loads(user_resp.content)['email'] == created_user_id
        finally:
            self.remove_user(created_user_id)

    def test_create_with_invalid_user_permission(self):
        self.login_as(self.user)

        self.tmp_email = '%s@email.com' % randstring(10)

        # copy folders
        data = {
            "email": self.tmp_email,
            "password": 'password',
        }

        resp = self.client.post(self.url, json.dumps(data),
                'application/json')

        self.assertEqual(403, resp.status_code)


class AdminImportUsersTest(BaseTestCase):

    def setUp(self):
        self.url = reverse('api-v2.1-admin-import-users')
        self.tmp_email = '%s@example.com' % randstring(10)

    def tearDown(self):
        self.remove_user(get_virtual_id_by_email(self.tmp_email))

    def test_import_users_with_short_rows(self):
        self.login_as(self.admin)

        wb = Workbook()
        ws = wb.active
        ws.append(['Email', 'Password'])
        ws.append([self.tmp_email, 'secret'])

        content = BytesIO()
        wb.save(content)
        xlsx_file = SimpleUploadedFile(
            'users.xlsx',
            content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        resp = self.client.post(self.url, {'file': xlsx_file})

        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        self.assertEqual([], json_resp['failed'])
        self.assertEqual(1, len(json_resp['success']))

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_import_users_logs_user_id_and_contact_email(self, mock_has_permission):
        mock_has_permission.return_value = True
        self.login_as(self.admin)

        wb = Workbook()
        ws = wb.active
        ws.append(['Email', 'Password'])
        ws.append([self.tmp_email, 'secret'])

        content = BytesIO()
        wb.save(content)
        xlsx_file = SimpleUploadedFile(
            'users.xlsx',
            content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        resp = self.client.post(self.url, {'file': xlsx_file})
        self.assertEqual(200, resp.status_code)
        imported_user_id = json.loads(resp.content)['success'][0]['email']

        log_url = reverse('api-v2.1-admin-admin-operation-logs')
        log_resp = self.client.get(log_url)
        self.assertEqual(200, log_resp.status_code)
        json_resp = json.loads(log_resp.content)
        assert json_resp['total_count'] == 1
        log = json_resp['data'][0]
        assert log['operation'] == 'user_add'
        assert log['detail']['email'] == imported_user_id
        assert log['detail']['contact_email'] == self.tmp_email.lower()


class AdminUserTest(BaseTestCase):

    def setUp(self):
        self.user_name = self.user.username
        self.tmp_email = '%s@email.com' % randstring(10)
        self.password = randstring(10)
        self.url = reverse('api-v2.1-admin-user', args=[self.tmp_email])

        ccnet_api.add_emailuser(self.tmp_email, self.password, 0, 0)
        self.clear_cache()

    def tearDown(self):
        self.remove_user(self.tmp_email)

    def test_get_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_put_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.put(self.url)
        self.assertEqual(403, resp.status_code)

    def test_delete_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.delete(self.url)
        self.assertEqual(403, resp.status_code)

    def get_user_info(self):
        self.login_as(self.admin)
        resp = self.client.get(self.url)
        json_resp = json.loads(resp.content)
        return json_resp

    def test_get_user(self):
        self.login_as(self.admin)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)

        assert json_resp['email'] == self.tmp_email

        assert 'email' in json_resp
        assert 'name' in json_resp
        assert 'contact_email' in json_resp
        assert 'is_staff' in json_resp
        assert 'is_active' in json_resp
        assert 'create_time' in json_resp
        assert 'quota_total' in json_resp
        assert 'quota_usage' in json_resp

    def test_get_with_invalid_user_permission(self):
        self.login_as(self.user)

        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_update_is_active(self):

        self.login_as(self.admin)

        # acitve user
        data = {"email": self.tmp_email, "is_active": 'true'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['is_active'] == True

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.is_active == True

        # inacitve user
        data = {"email": self.tmp_email, "is_active": 'False'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['is_active'] == False

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.is_active == False

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_update_is_active_logs_admin_operation(self, mock_has_permission):

        mock_has_permission.return_value = True
        self.login_as(self.admin)

        url = reverse('api-v2.1-admin-admin-operation-logs')

        # the user is inactive by default, so setting it inactive again
        # should not write a log
        data = {"email": self.tmp_email, "is_active": 'False'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 0

        # active the user
        data = {"email": self.tmp_email, "is_active": 'true'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 1
        log = json_resp['data'][0]
        assert log['operation'] == 'user_activate'
        assert log['email'] == self.admin.username
        # `detail.email` is the login email used for the user page link,
        # `detail.contact_email` is shown in the log page
        assert log['detail']['email'] == self.tmp_email
        assert log['detail']['contact_email'] == ''

        # active the user again, nothing changed, so no new log
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 1

        # inactive the user
        data = {"email": self.tmp_email, "is_active": 'False'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 2
        assert json_resp['data'][0]['operation'] == 'user_deactivate'

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_update_is_active_logs_contact_email(self, mock_has_permission):
        """The activation log should carry the affected user's contact email.

        Set the contact email before changing the status, so the non-empty
        branch of `detail.contact_email` is exercised; the empty branch is
        covered by `test_update_is_active_logs_admin_operation`.
        """

        mock_has_permission.return_value = True
        self.login_as(self.admin)

        contact_email = 'contact-%s@example.com' % randstring(10)
        data = {"email": self.tmp_email, "contact_email": contact_email}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        # active the user, which should write an activation log
        data = {"email": self.tmp_email, "is_active": 'true'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        url = reverse('api-v2.1-admin-admin-operation-logs')
        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 2
        log = json_resp['data'][0]
        assert log['operation'] == 'user_activate'
        assert log['detail']['email'] == self.tmp_email
        assert log['detail']['contact_email'] == contact_email
        # the activation logs expose the operator's contact email
        assert 'contact_email' in log

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_update_contact_email_logs_admin_operation(self, mock_has_permission):
        mock_has_permission.return_value = True
        self.login_as(self.admin)

        log_url = reverse('api-v2.1-admin-admin-operation-logs')

        # set contact email from empty
        first_email = 'first-%s@example.com' % randstring(10)
        resp = self.client.put(self.url, json.dumps({"contact_email": first_email}),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(log_url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 1
        log = json_resp['data'][0]
        assert log['operation'] == 'user_update_contact_email'
        assert log['email'] == self.admin.username
        assert log['detail']['email'] == self.tmp_email
        assert log['detail']['old_contact_email'] == ''
        assert log['detail']['new_contact_email'] == first_email

        # setting the same contact email again should not write a duplicate log
        resp = self.client.put(self.url, json.dumps({"contact_email": first_email}),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(log_url)
        assert json.loads(resp.content)['total_count'] == 1

        # change contact email to a new value
        second_email = 'second-%s@example.com' % randstring(10)
        resp = self.client.put(self.url, json.dumps({"contact_email": second_email}),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(log_url + '?operation=user_update_contact_email')
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 2
        log = json_resp['data'][0]
        assert log['detail']['email'] == self.tmp_email
        assert log['detail']['old_contact_email'] == first_email
        assert log['detail']['new_contact_email'] == second_email

        # clear contact email
        resp = self.client.put(self.url, json.dumps({"contact_email": ''}),
                'application/json')
        self.assertEqual(200, resp.status_code)

        resp = self.client.get(log_url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 3
        log = json_resp['data'][0]
        assert log['detail']['old_contact_email'] == second_email
        assert log['detail']['new_contact_email'] == ''

        # a failed save must not persist contact email or write a log
        third_email = 'third-%s@example.com' % randstring(10)
        with patch('seahub.base.accounts.User.save', return_value=-1):
            resp = self.client.put(self.url, json.dumps({"contact_email": third_email}),
                    'application/json')
        self.assertEqual(500, resp.status_code)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)
        assert json.loads(resp.content)['contact_email'] == ''

        resp = self.client.get(log_url)
        assert json.loads(resp.content)['total_count'] == 3

        # retrying with the same email after failure should record exactly one log
        resp = self.client.put(self.url, json.dumps({"contact_email": third_email}),
                'application/json')
        self.assertEqual(200, resp.status_code)
        assert json.loads(resp.content)['contact_email'] == third_email

        resp = self.client.get(log_url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 4
        log = json_resp['data'][0]
        assert log['operation'] == 'user_update_contact_email'
        assert log['detail']['email'] == self.tmp_email
        assert log['detail']['old_contact_email'] == ''
        assert log['detail']['new_contact_email'] == third_email

    @patch('seahub.api2.permissions.IsProVersion.has_permission')
    def test_update_is_active_save_failed_no_log(self, mock_has_permission):
        """A failed save must not write an activation log."""

        mock_has_permission.return_value = True
        self.login_as(self.admin)

        url = reverse('api-v2.1-admin-admin-operation-logs')

        with patch('seahub.base.accounts.User.save', return_value=-1):
            data = {"email": self.tmp_email, "is_active": 'true'}
            resp = self.client.put(self.url, json.dumps(data),
                    'application/json')
        self.assertEqual(500, resp.status_code)

        resp = self.client.get(url)
        json_resp = json.loads(resp.content)
        assert json_resp['total_count'] == 0

        # the real state is unchanged: the user is still inactive
        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.is_active == False

    def test_update_is_staff(self):

        self.login_as(self.admin)

        # make user staff
        data = {"email": self.tmp_email, "is_staff": 'true'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['is_staff'] == True

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.is_staff == True

        # make user not staff
        data = {"email": self.tmp_email, "is_staff": 'False'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['is_staff'] == False

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.is_staff == False

    def test_update_role(self):

        if not LOCAL_PRO_DEV_ENV:
            return

        self.login_as(self.admin)

        # change user to guest user
        data = {"email": self.tmp_email, "role": GUEST_USER}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['role'] == GUEST_USER

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.role == GUEST_USER

        # change user to default user
        data = {"email": self.tmp_email, "role": DEFAULT_USER}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['role'] == DEFAULT_USER

        ccnet_email = ccnet_api.get_emailuser(self.tmp_email)
        assert ccnet_email.role == DEFAULT_USER

    def test_update_password(self):

        self.login_as(self.admin)

        # change user password
        password = randstring(10)
        data = {"email": self.tmp_email, "password": password}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        self.assertEqual(200, resp.status_code)

        assert ccnet_api.validate_emailuser(self.tmp_email, password) == 0

    @patch('seahub.utils.auth.DISABLE_SSO_USER_LOCAL_PWD_LOGIN', True)
    def test_cannot_update_remote_user_password(self):
        self.login_as(self.admin)
        SocialAuthUser.objects.add(self.tmp_email, 'saml', self.tmp_email)

        data = {"email": self.tmp_email, "password": randstring(10)}
        resp = self.client.put(self.url, json.dumps(data), 'application/json')

        self.assertEqual(400, resp.status_code)
        self.assertIn('Unable to reset password.', resp.json()['error_msg'])

    def test_update_name(self):

        self.login_as(self.admin)

        # change user name
        tmp_name = randstring(10)
        data = {"email": self.tmp_email, "name": tmp_name}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['name'] == tmp_name

        assert email2nickname(self.tmp_email) == tmp_name

    def test_update_contact_email(self):

        self.login_as(self.admin)

        # change user name
        tmp_email = randstring(10) + '@seafile.test'
        data = {'contact_email': tmp_email}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert json_resp['contact_email'] == tmp_email

        assert email2contact_email(self.tmp_email) == tmp_email

    def test_update_contact_email_with_invalid(self):
        self.login_as(self.admin)

        # change user name
        tmp_email = randstring(10)
        data = {'contact_email': tmp_email}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(400, resp.status_code)

    def test_update_quota_total(self):

        self.login_as(self.admin)

        # change user name
        quota_total = 1232
        data = {"email": self.tmp_email, "quota_total": quota_total}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)

        quota_total_mb = quota_total * get_file_size_unit('mb')
        assert json_resp['quota_total'] == quota_total_mb
        assert seafile_api.get_user_quota(self.tmp_email) == quota_total_mb

    def test_delete_user(self):
        self.login_as(self.admin)

        resp = self.client.delete(self.url)
        self.assertEqual(200, resp.status_code)
        json_resp = json.loads(resp.content)
        assert json_resp['success'] == True

        assert ccnet_api.get_emailuser(self.tmp_email) is None

    def test_delete_with_invalid_user_permission(self):
        self.login_as(self.user)
        resp = self.client.delete(self.url)
        self.assertEqual(403, resp.status_code)

    def test_update_login_id(self):
        self.login_as(self.admin)

        data = {"email": self.tmp_email, "login_id": ''}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        assert json_resp['login_id'] == ''

        data = {"email": self.tmp_email, "login_id": 'lg_id'}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        assert json_resp['login_id'] == 'lg_id'

        data = {"email": self.tmp_email, "login_id": ''}
        resp = self.client.put(self.url, json.dumps(data),
                'application/json')
        json_resp = json.loads(resp.content)
        assert json_resp['login_id'] == ''


class AdminUserShareLinksTest(BaseTestCase):

    def setUp(self):
        self.repo_id = self.repo.id
        self.file_path= self.file
        self.folder_path= self.folder
        self.invalid_token = '00000000000000000000'

    def tearDown(self):
        self.remove_repo()

    def _add_file_share_link(self, password=None):
        fs = FileShare.objects.create_file_link(
                self.user.username, self.repo.id, self.file, password, None)

        return fs.token

    def _add_dir_share_link(self, password=None):
        fs = FileShare.objects.create_dir_link(
                self.user.username, self.repo.id, self.folder, password, None)

        return fs.token

    def _remove_share_link(self, token):
        link = FileShare.objects.get(token=token)
        link.delete()

    def test_get_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.get(reverse('api-v2.1-admin-user-share-links', args=[self.admin.username]))
        self.assertEqual(403, resp.status_code)

    def test_get_file_share_links(self):
        self.login_as(self.admin)
        token = self._add_file_share_link()

        url = reverse('api-v2.1-admin-user-share-links', args=[self.admin.username])

        resp = self.client.get(url)

        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert len(json_resp) > 0

        self._remove_share_link(token)


class AdminUserUploadLinksTest(BaseTestCase):

    def setUp(self):
        self.repo_id = self.repo.id
        self.folder_path= self.folder
        self.invalid_token = '00000000000000000000'

    def tearDown(self):
        self.remove_repo()

    def _add_upload_link(self, password=None):
        fs = UploadLinkShare.objects.create_upload_link_share(
                self.user.username, self.repo.id, self.folder_path, password, None)

        return fs.token

    def _remove_upload_link(self, token):
        link = UploadLinkShare.objects.get(token=token)
        link.delete()

    def test_get_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.get(reverse('api-v2.1-admin-user-upload-links', args=[self.admin.username]))
        self.assertEqual(403, resp.status_code)

    def test_get_file_share_links(self):
        self.login_as(self.admin)
        token = self._add_upload_link()

        url = reverse('api-v2.1-admin-user-upload-links', args=[self.admin.username])
        resp = self.client.get(url)

        json_resp = json.loads(resp.content)
        self.assertEqual(200, resp.status_code)
        assert len(json_resp) > 0

        self._remove_upload_link(token)


class AdminAdminUsersTest(BaseTestCase):

    def setUp(self):
        self.url = reverse('api-v2.1-admin-admin-users')
        self.tmp_email = '%s@email.com' % randstring(10)

    def tearDown(self):
        self.remove_user(self.tmp_email)

    def test_get_admin_permission_denied(self):
        self.login_as(self.admin_cannot_manage_user)
        resp = self.client.get(self.url)
        self.assertEqual(403, resp.status_code)

    def test_get_admin_users(self):
        self.login_as(self.admin)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)

        for admin_user in json_resp['admin_user_list']:
            assert admin_user['is_staff'] == True


class AdminInviteUsersTest(BaseTestCase):

    def setUp(self):
        self.url = reverse('api-v2.1-admin-invite-users')
        self.tmp_email = '%s@email.com' % randstring(10)
        self.login_as(self.admin)

    def tearDown(self):
        self.remove_user(get_virtual_id_by_email(self.tmp_email))

    def _get_user(self):
        return User.objects.get(email=get_virtual_id_by_email(self.tmp_email))

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    @patch('seahub.invitations.models.Invitation.send_to', return_value=True)
    def test_create_invitation(self, mock_send_to):
        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(200, resp.status_code)

        user = self._get_user()
        self.assertFalse(user.is_active)
        self.assertEqual(user.role, DEFAULT_USER)

        invitation = Invitation.objects.get(accepter=self.tmp_email)
        self.assertEqual(invitation.invite_type, DEFAULT_USER)
        self.assertFalse(invitation.is_expired())
        self.assertTrue(mock_send_to.called)

        json_resp = json.loads(resp.content)
        self.assertEqual(len(json_resp['success']), 1)
        self.assertEqual(len(json_resp['failed']), 0)

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    def test_existing_active_user_is_rejected(self):
        self.create_user(self.tmp_email)

        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        self.assertEqual(len(json_resp['success']), 0)
        self.assertEqual(len(json_resp['failed']), 1)
        self.assertFalse(Invitation.objects.filter(accepter=self.tmp_email).exists())

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    def test_pending_invitation_is_rejected(self):
        User.objects.create_user(self.tmp_email, None, is_staff=False, is_active=False)
        invitation = Invitation.objects.add(
            inviter=self.admin.username,
            accepter=self.tmp_email,
            invite_type=DEFAULT_USER,
        )

        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        self.assertEqual(len(json_resp['success']), 0)
        self.assertEqual(len(json_resp['failed']), 1)
        self.assertEqual(
            Invitation.objects.get(pk=invitation.pk).token,
            invitation.token,
        )

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    @patch('seahub.invitations.models.Invitation.send_to')
    def test_existing_user_with_expired_invitation_is_rejected(self, mock_send_to):
        User.objects.create_user(self.tmp_email, None, is_staff=False, is_active=False)
        invitation = Invitation.objects.add(
            inviter=self.admin.username,
            accepter=self.tmp_email,
            invite_type=DEFAULT_USER,
        )
        old_token = invitation.token
        invitation.expire_time = timezone.now() - timedelta(hours=1)
        invitation.save()

        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        self.assertEqual(len(json_resp['success']), 0)
        self.assertEqual(len(json_resp['failed']), 1)
        self.assertEqual(Invitation.objects.get(pk=invitation.pk).token, old_token)
        mock_send_to.assert_not_called()

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    @patch('seahub.invitations.models.Invitation.send_to')
    def test_existing_inactive_user_without_invitation_is_rejected(self, mock_send_to):
        User.objects.create_user(self.tmp_email, None, is_staff=False, is_active=False)
        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(resp.status_code, 200)
        result = json.loads(resp.content)
        self.assertEqual(len(result['success']), 0)
        self.assertEqual(len(result['failed']), 1)
        self.assertFalse(self._get_user().is_active)
        self.assertFalse(Invitation.objects.filter(accepter=self.tmp_email).exists())
        mock_send_to.assert_not_called()

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', True)
    @patch('seahub.invitations.models.Invitation.send_to', return_value=False)
    def test_send_failure_is_reported(self, mock_send_to):
        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        self.assertEqual(len(json_resp['success']), 0)
        self.assertEqual(len(json_resp['failed']), 1)
        self.assertFalse(Invitation.objects.filter(accepter=self.tmp_email).exists())

    @patch('seahub.api2.endpoints.admin.users.IS_EMAIL_CONFIGURED', False)
    def test_email_must_be_configured(self):
        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(403, resp.status_code)

    def test_admin_permission_denied(self):
        self.logout()
        self.login_as(self.user)

        resp = self.client.post(self.url, {'email': self.tmp_email})
        self.assertEqual(403, resp.status_code)
