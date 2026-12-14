import json
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse
from seaserv import ccnet_api

from seahub.test_utils import BaseTestCase, Fixtures
from seahub.utils import is_pro_version
from tests.common.utils import randstring

try:
    from seahub.settings import LOCAL_PRO_DEV_ENV
except ImportError:
    LOCAL_PRO_DEV_ENV = False


class GroupsTest(BaseTestCase):

    def setUp(self):
        self.user_name = self.user.username
        self.admin_name = self.admin.username

        self.login_as(self.admin)
        self.url = reverse('api-v2.1-admin-address-book-groups')

    def test_can_list_top_groups(self):
        if not LOCAL_PRO_DEV_ENV:
            return
        
        top_group_id = ccnet_api.create_group('top group xxx', self.user.username,
                                              parent_group_id=-1)

        resp = self.client.get(self.url)
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert len(json_resp['data']) >= 1

        self.remove_group(top_group_id)

    def test_can_create_top_group(self):
        if not LOCAL_PRO_DEV_ENV:
            return

        resp = self.client.post(self.url, {
            'group_name': randstring(10),
            'parent_group': -1,
            'group_owner': self.user.username
        })
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert len(json_resp['name']) == 10
        assert json_resp['parent_group_id'] == -1

        self.remove_group(json_resp['id'])

    def test_can_create_child_group(self):
        if not LOCAL_PRO_DEV_ENV:
            return

        top_group_id = ccnet_api.create_group('top group xxx', self.user.username,
                                              parent_group_id=-1)

        resp = self.client.post(self.url, {
            'group_name': randstring(10),
            'parent_group': top_group_id,
            'group_owner': self.user.username
        })
        self.assertEqual(200, resp.status_code)

        json_resp = json.loads(resp.content)
        assert len(json_resp['name']) == 10
        assert json_resp['parent_group_id'] == top_group_id

        self.remove_group(json_resp['id'])
        self.remove_group(top_group_id)

    def test_cannot_create_duplicate_top_group(self):
        if not is_pro_version():
            return

        dept_name = 'top_dept_' + randstring(6)
        top_group_id = ccnet_api.create_group(dept_name, 'system admin',
                                              parent_group_id=-1)
        try:
            resp = self.client.post(self.url, {
                'group_name': dept_name,
                'parent_group': -1,
                'group_owner': 'system admin'
            })
            self.assertEqual(400, resp.status_code)
            json_resp = json.loads(resp.content)
            self.assertEqual('There is already a department with that name at the same level.',
                             json_resp['error_msg'])
        finally:
            self.remove_group(top_group_id)

    def test_cannot_create_duplicate_sibling_child_group(self):
        if not is_pro_version():
            return

        top_group_id = ccnet_api.create_group('top_' + randstring(6), 'system admin',
                                              parent_group_id=-1)
        child_name = 'office_' + randstring(6)
        child_group_id = ccnet_api.create_group(child_name, 'system admin',
                                                parent_group_id=top_group_id)
        try:
            resp = self.client.post(self.url, {
                'group_name': child_name,
                'parent_group': top_group_id,
                'group_owner': 'system admin'
            })
            self.assertEqual(400, resp.status_code)
            json_resp = json.loads(resp.content)
            self.assertEqual('There is already a department with that name at the same level.',
                             json_resp['error_msg'])
        finally:
            self.remove_group(child_group_id)
            self.remove_group(top_group_id)

    def test_can_create_same_name_child_group_under_different_parents(self):
        if not is_pro_version():
            return

        parent_a_id = ccnet_api.create_group('dept_a_' + randstring(6), 'system admin',
                                             parent_group_id=-1)
        parent_b_id = ccnet_api.create_group('dept_b_' + randstring(6), 'system admin',
                                             parent_group_id=-1)
        shared_name = 'office_' + randstring(6)
        child_a_id = ccnet_api.create_group(shared_name, 'system admin',
                                            parent_group_id=parent_a_id)
        child_b_id = None
        try:
            resp = self.client.post(self.url, {
                'group_name': shared_name,
                'parent_group': parent_b_id,
                'group_owner': 'system admin'
            })
            self.assertEqual(200, resp.status_code)
            json_resp = json.loads(resp.content)
            child_b_id = json_resp['id']
            self.assertEqual(shared_name, json_resp['name'])
            self.assertEqual(parent_b_id, json_resp['parent_group_id'])
        finally:
            if child_b_id:
                self.remove_group(child_b_id)
            self.remove_group(child_a_id)
            self.remove_group(parent_a_id)
            self.remove_group(parent_b_id)

    def test_can_create_child_group_same_name_as_parent(self):
        if not is_pro_version():
            return

        dept_name = 'dept_' + randstring(6)
        parent_id = ccnet_api.create_group(dept_name, 'system admin',
                                           parent_group_id=-1)
        child_id = None
        try:
            resp = self.client.post(self.url, {
                'group_name': dept_name,
                'parent_group': parent_id,
                'group_owner': 'system admin'
            })
            self.assertEqual(200, resp.status_code)
            json_resp = json.loads(resp.content)
            child_id = json_resp['id']
            self.assertEqual(dept_name, json_resp['name'])
            self.assertEqual(parent_id, json_resp['parent_group_id'])
        finally:
            if child_id:
                self.remove_group(child_id)
            self.remove_group(parent_id)

    def test_invalid_parent_group_rejected(self):
        if not is_pro_version():
            return

        normal_group_id = ccnet_api.create_group('normal_' + randstring(6), self.admin_name)
        try:
            resp = self.client.post(self.url, {
                'group_name': 'dept_' + randstring(6),
                'parent_group': 0,
            })
            self.assertEqual(400, resp.status_code)

            resp = self.client.post(self.url, {
                'group_name': 'dept_' + randstring(6),
                'parent_group': normal_group_id,
            })
            self.assertEqual(404, resp.status_code)
        finally:
            self.remove_group(normal_group_id)

    @skipUnless(getattr(settings, 'CLOUD_MODE', False) and getattr(settings, 'MULTI_TENANCY', False),
                'Requires multi-tenancy')
    def test_org_department_same_level_conflict(self):
        if not is_pro_version():
            return

        org_id = self.org.org_id
        self.logout()
        self.login_as(self.org_admin)

        create_url = reverse('api-admin-address-book-groups', args=[org_id])
        top_a_name = 'org_dept_a_' + randstring(6)
        top_b_name = 'org_dept_b_' + randstring(6)
        shared_name = 'org_office_' + randstring(6)
        other_name = 'org_other_' + randstring(6)

        created_ids = []
        try:
            resp = self.client.post(create_url, {'group_name': top_a_name, 'parent_group': -1})
            self.assertEqual(200, resp.status_code)
            top_a_id = json.loads(resp.content)['id']
            created_ids.append(top_a_id)

            # Duplicate top department in same org is rejected.
            resp = self.client.post(create_url, {'group_name': top_a_name, 'parent_group': -1})
            self.assertEqual(400, resp.status_code)

            resp = self.client.post(create_url, {'group_name': top_b_name, 'parent_group': -1})
            self.assertEqual(200, resp.status_code)
            top_b_id = json.loads(resp.content)['id']
            created_ids.append(top_b_id)

            # Same-named child departments under different parents succeed.
            resp = self.client.post(create_url, {'group_name': shared_name, 'parent_group': top_a_id})
            self.assertEqual(200, resp.status_code)
            child_a_id = json.loads(resp.content)['id']
            created_ids.append(child_a_id)

            resp = self.client.post(create_url, {'group_name': shared_name, 'parent_group': top_b_id})
            self.assertEqual(200, resp.status_code)
            child_b_id = json.loads(resp.content)['id']
            created_ids.append(child_b_id)

            # Duplicate child under same parent is rejected.
            resp = self.client.post(create_url, {'group_name': shared_name, 'parent_group': top_a_id})
            self.assertEqual(400, resp.status_code)

            # Org department rename to sibling name is rejected.
            resp = self.client.post(create_url, {'group_name': other_name, 'parent_group': top_a_id})
            self.assertEqual(200, resp.status_code)
            child_a2_id = json.loads(resp.content)['id']
            created_ids.append(child_a2_id)

            rename_url = reverse('api-admin-address-book-group', args=[org_id, child_a2_id])
            resp = self.client.put(rename_url, json.dumps({'group_name': shared_name}),
                                   content_type='application/json')
            self.assertEqual(400, resp.status_code)

            # Org department move to parent with same-named child is rejected.
            move_url = reverse('api-admin-move-department', args=[org_id, child_b_id])
            resp = self.client.put(move_url, json.dumps({'target_group_id': top_a_id}),
                                   content_type='application/json')
            self.assertEqual(400, resp.status_code)

            # Org group-to-department conversion conflicting with existing top department is rejected.
            org_normal_id = ccnet_api.create_org_group(org_id, top_a_name, self.org_admin.username)
            created_ids.append(org_normal_id)
            to_dept_url = reverse('api-admin-group-to-department', args=[org_id, org_normal_id])
            resp = self.client.post(to_dept_url)
            self.assertEqual(400, resp.status_code)
        finally:
            for gid in reversed(created_ids):
                ccnet_api.remove_org_group(org_id, gid)


class DepartmentRenameMoveTest(TransactionTestCase, Fixtures):

    def setUp(self):
        self.admin_name = self.admin.username
        self.client.post(
            reverse('auth_login'),
            {'login': self.admin.username, 'password': self.user_password}
        )

    def test_rename_move_and_group_to_department_same_level_conflict(self):
        if not is_pro_version():
            return

        parent_a_name = 'dept_a_' + randstring(6)
        parent_a_id = ccnet_api.create_group(parent_a_name, 'system admin',
                                             parent_group_id=-1)
        parent_b_id = ccnet_api.create_group('dept_b_' + randstring(6), 'system admin',
                                             parent_group_id=-1)
        office_name = 'office_' + randstring(6)
        other_name = 'other_' + randstring(6)
        child_a_id = ccnet_api.create_group(office_name, 'system admin',
                                            parent_group_id=parent_a_id)
        child_a2_id = ccnet_api.create_group(other_name, 'system admin',
                                             parent_group_id=parent_a_id)
        child_b_id = ccnet_api.create_group('temp_' + randstring(6), 'system admin',
                                            parent_group_id=parent_b_id)
        normal_dup_id = ccnet_api.create_group(parent_a_name, self.admin_name)
        try:
            # Renaming to an existing sibling name under the same parent is rejected.
            url_a2 = reverse('api-v2.1-admin-group', args=[child_a2_id])
            resp = self.client.put(url_a2, json.dumps({'name': office_name}),
                                   content_type='application/json')
            self.assertEqual(400, resp.status_code)

            # Renaming to own current name succeeds.
            resp = self.client.put(url_a2, json.dumps({'name': other_name}),
                                   content_type='application/json')
            self.assertEqual(200, resp.status_code)

            # Renaming to a name used under a different parent succeeds.
            url_b = reverse('api-v2.1-admin-group', args=[child_b_id])
            resp = self.client.put(url_b, json.dumps({'name': office_name}),
                                   content_type='application/json')
            self.assertEqual(200, resp.status_code)

            # Moving child_b into parent_a is rejected because parent_a already has office_name.
            resp = self.client.put(url_b, json.dumps({'target_group_id': parent_a_id}),
                                   content_type='application/json')
            self.assertEqual(400, resp.status_code)

            # Combined rename + move:
            # 1) Target parent has office_name while source parent does not -> 400 and neither name nor parent changes.
            parent_c_id = ccnet_api.create_group('dept_c_' + randstring(6), 'system admin',
                                                 parent_group_id=-1)
            orig_c_name = 'admin_' + randstring(6)
            child_c_id = ccnet_api.create_group(orig_c_name, 'system admin',
                                                parent_group_id=parent_c_id)
            # 2) Source parent has office_name while target parent does not -> 200 and both name and parent update.
            child_b2_id = ccnet_api.create_group('temp2_' + randstring(6), 'system admin',
                                                 parent_group_id=parent_b_id)
            try:
                url_c = reverse('api-v2.1-admin-group', args=[child_c_id])
                resp = self.client.put(
                    url_c,
                    json.dumps({'name': office_name, 'target_group_id': parent_a_id}),
                    content_type='application/json'
                )
                self.assertEqual(400, resp.status_code)
                self.assertEqual('There is already a department with that name at the same level.',
                                 json.loads(resp.content)['error_msg'])
                unchanged_c = ccnet_api.get_group(child_c_id)
                self.assertEqual(orig_c_name, unchanged_c.group_name)
                self.assertEqual(parent_c_id, unchanged_c.parent_group_id)

                url_b2 = reverse('api-v2.1-admin-group', args=[child_b2_id])
                resp = self.client.put(
                    url_b2,
                    json.dumps({'name': office_name, 'target_group_id': parent_c_id}),
                    content_type='application/json'
                )
                self.assertEqual(200, resp.status_code)
                moved_b2 = ccnet_api.get_group(child_b2_id)
                self.assertEqual(office_name, moved_b2.group_name)
                self.assertEqual(parent_c_id, moved_b2.parent_group_id)

                # Explicit null name with quota does not raise AttributeError.
                resp = self.client.put(
                    url_c,
                    json.dumps({'name': None, 'quota': 1024}),
                    content_type='application/json'
                )
                self.assertEqual(200, resp.status_code)
            finally:
                self.remove_group(child_b2_id)
                self.remove_group(child_c_id)
                self.remove_group(parent_c_id)

            # System admin cannot move a non-org department into an org department.
            org_dept_id = ccnet_api.create_org_group(
                self.org.org_id, 'org_target_' + randstring(6), 'system admin',
                parent_group_id=-1
            )
            try:
                resp = self.client.put(
                    url_a2,
                    json.dumps({'target_group_id': org_dept_id}),
                    content_type='application/json'
                )
                self.assertEqual(403, resp.status_code)
            finally:
                ccnet_api.remove_org_group(self.org.org_id, org_dept_id)

            # Converting a normal group with same name as an existing top department is rejected.
            to_dept_url = reverse('api-v2.1-admin-group-to-department', args=[normal_dup_id])
            resp = self.client.post(to_dept_url)
            self.assertEqual(400, resp.status_code)

            # Combined rename + move failure rolls back both name and parent atomically without updating cache.
            orig_b3_name = 'rollback_' + randstring(6)
            child_b3_id = ccnet_api.create_group(orig_b3_name, 'system admin',
                                                 parent_group_id=parent_b_id)
            parent_d_id = ccnet_api.create_group('dept_d_' + randstring(6), 'system admin',
                                                 parent_group_id=-1)
            try:
                url_b3 = reverse('api-v2.1-admin-group', args=[child_b3_id])
                real_cursor_fn = connection.cursor

                class FailingStructureCursor:
                    def __init__(self, inner):
                        self._inner = inner

                    def __enter__(self):
                        self._inner.__enter__()
                        return self

                    def __exit__(self, exc_type, exc_val, exc_tb):
                        return self._inner.__exit__(exc_type, exc_val, exc_tb)

                    def execute(self, sql, params=None):
                        if 'UPDATE' in sql and 'GroupStructure' in sql:
                            raise RuntimeError('simulated structure update failure')
                        return self._inner.execute(sql, params)

                    def __getattr__(self, item):
                        return getattr(self._inner, item)

                with patch.object(connection, 'cursor', side_effect=lambda: FailingStructureCursor(real_cursor_fn())), \
                        patch('seahub.api2.endpoints.admin.groups.set_group_name_cache') as mock_set_cache:
                    resp = self.client.put(
                        url_b3,
                        json.dumps({'name': office_name, 'target_group_id': parent_d_id}),
                        content_type='application/json'
                    )
                    self.assertEqual(500, resp.status_code)
                    mock_set_cache.assert_not_called()

                rolled_back = ccnet_api.get_group(child_b3_id)
                self.assertEqual(orig_b3_name, rolled_back.group_name)
                self.assertEqual(parent_b_id, rolled_back.parent_group_id)
            finally:
                self.remove_group(child_b3_id)
                self.remove_group(parent_d_id)
        finally:
            self.remove_group(normal_dup_id)
            self.remove_group(child_b_id)
            self.remove_group(child_a2_id)
            self.remove_group(child_a_id)
            self.remove_group(parent_a_id)
            self.remove_group(parent_b_id)
