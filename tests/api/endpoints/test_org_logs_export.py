from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.organizations import org_logs_export as endpoint


class OrgLogsExportTest(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = SimpleNamespace(is_authenticated=True, org=SimpleNamespace(org_id=5, is_staff=True))

    def create_export(self, org_id):
        request = self.factory.get('/', {'start': '2026-01-01', 'end': '2026-01-02', 'logType': 'fileaudit'})
        force_authenticate(request, user=self.user)
        with patch.object(endpoint.IsProVersion, 'has_permission', return_value=True):
            return endpoint.OrgLogsExport.as_view(throttle_classes=())(request, org_id=org_id)

    @patch.object(endpoint, 'export_logs_to_excel')
    def test_unrelated_orgs_cannot_create_export(self, export):
        for org_id in (0, 7):
            with self.subTest(org_id=org_id):
                self.assertEqual(self.create_export(org_id).status_code, 403)
        export.assert_not_called()

    @patch.object(endpoint, 'export_logs_to_excel')
    def test_org_admin_can_create_export_for_own_org(self, export):
        export.return_value = 'task'
        response = self.create_export(5)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['task_id'], 'task')
        export.assert_called_once_with('2026-01-01', '2026-01-02', 'fileaudit', 5)

    @patch.object(endpoint, 'export_logs_to_excel')
    def test_user_without_org_cannot_create_export(self, export):
        self.user.org = None
        self.assertEqual(self.create_export(5).status_code, 403)
        export.assert_not_called()
