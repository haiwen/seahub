from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.http import Http404
from django.test import RequestFactory

from seahub import views
from seahub.wiki2 import views as wiki_views


class SdocHistoryPermissionsTest(TestCase):
    def setUp(self):
        self.repo = SimpleNamespace(repo_id='repo', name='Documents')
        self.doc_uuid = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        self.path = '/docs/plan.sdoc'
        self.factory = RequestFactory()
        patcher = patch('seahub.utils.get_conf_text_ext', return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, **query):
        request = self.factory.get('/history/', query)
        request.user = SimpleNamespace(is_authenticated=True, username='reader@example.com')
        return request

    def test_file_history_checks_target_and_issues_read_only_token(self):
        with patch.object(views, 'get_repo', return_value=self.repo), \
                patch.object(views, 'check_folder_permission', return_value='r'), \
                patch.object(views, 'validate_owner', return_value=False), \
                patch.object(views, 'check_file_lock', return_value=(False, False)), \
                patch.object(views.seafile_api, 'check_permission_by_path', return_value='invisible') as permission, \
                patch.object(views, 'get_seadoc_file_uuid', return_value=self.doc_uuid) as get_uuid, \
                patch('seahub.seadoc.utils.gen_seadoc_access_token') as sign, \
                patch.object(views, 'render') as render, patch.object(views, 'render_error') as denied:
            request = self.request(p=self.path)
            self.assertIs(views.file_revisions(request, self.repo.repo_id), denied.return_value)
            get_uuid.assert_not_called()
            sign.assert_not_called()

            for repo_permission in ('r', 'rw'):
                permission.return_value = repo_permission
                views.file_revisions(request, self.repo.repo_id)
                sign.assert_called_with(self.doc_uuid, 'plan.sdoc', request.user.username, permission='r')
            permission.assert_called_with(self.repo.repo_id, self.path, request.user.username)
            _, template, context = render.call_args.args
            self.assertEqual(template, 'sdoc_file_revisions.html')
            self.assertEqual(context['file_uuid'], self.doc_uuid)
            self.assertIs(context['seadoc_access_token'], sign.return_value)

    def test_wiki_history_requires_matching_local_page_mapping(self):
        page = {'id': 'page', 'path': self.path, 'docUuid': self.doc_uuid, 'name': 'Plan'}
        with patch.object(wiki_views.Wiki.objects, 'get', return_value=self.repo), \
                patch.object(wiki_views, 'get_repo_owner', return_value='owner@example.com'), \
                patch.object(wiki_views, 'check_wiki_permission', return_value='r'), \
                patch.object(wiki_views, 'get_wiki_config', return_value={'pages': [page]}), \
                patch.object(wiki_views.seafile_api, 'get_repo', return_value=self.repo), \
                patch.object(wiki_views.seafile_api, 'check_permission_by_path', return_value='r'), \
                patch.object(wiki_views.FileUUIDMap.objects, 'get_fileuuidmap_by_path') as lookup, \
                patch.object(wiki_views, 'gen_seadoc_access_token') as sign, \
                patch.object(wiki_views, 'render') as render:
            request = self.request(page_id='page')
            lookup.return_value = SimpleNamespace(uuid='different-doc')
            with self.assertRaises(Http404):
                wiki_views.wiki_history_view(request, self.repo.repo_id)
            render.assert_not_called()
            sign.assert_not_called()

            lookup.return_value = SimpleNamespace(uuid=self.doc_uuid)
            wiki_views.wiki_history_view(request, self.repo.repo_id)
            lookup.assert_called_with(self.repo.repo_id, '/docs', 'plan.sdoc', is_dir=False)
            _, template, context = render.call_args.args
            self.assertEqual(template, 'wiki/wiki_file_revisions.html')
            self.assertEqual(context['file_uuid'], self.doc_uuid)
            sign.assert_called_once_with(self.doc_uuid, 'Plan', request.user.username, permission='r')
            self.assertIs(context['seadoc_access_token'], sign.return_value)
