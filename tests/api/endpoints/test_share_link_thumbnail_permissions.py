import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory
from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.api2.endpoints import internal_api
from seahub.share.utils import SCOPE_ALL_USERS, SCOPE_SPECIFIC_EMAILS, SCOPE_SPECIFIC_USERS
from seahub.thumbnail import views


class ShareLinkThumbnailPermissionsTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.link = SimpleNamespace(
            token='abcd', username='owner@example.com', user_scope=SCOPE_SPECIFIC_USERS,
            authed_details=json.dumps({'authed_users': ['reader@example.com']}),
            is_encrypted=lambda: False, is_expired=lambda: False,
            repo_id='library', path='/image.png', s_type='f',
        )
        patcher = patch.object(views.FileShare.objects, 'get_valid_file_link_by_token',
                               return_value=self.link)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(views.settings, 'SHARE_LINK_LOGIN_REQUIRED', False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, username='', session=None):
        request = self.factory.get('/thumbnail/', {'path': '/image.png'},
                                   HTTP_IF_MODIFIED_SINCE='Wed, 16 Dec 2026 12:00:00 GMT')
        request.user = SimpleNamespace(username=username, is_authenticated=bool(username))
        request.session = session or {}
        return request

    def assert_denied_before_resource_access(self, request):
        with patch.object(views, 'get_repo') as get_repo, \
                patch.object(views, 'generate_thumbnail') as generate:
            response = views.share_link_thumbnail_get(request, self.link.token, 1024, '')
            self.assertEqual(response.status_code, 403)
            self.assertIn('no-store', response['Cache-Control'])
            self.assertNotIn('Last-Modified', response)
            response = views.share_link_thumbnail_create(request, self.link.token)
            self.assertEqual(response.status_code, 403)
            get_repo.assert_not_called()
            generate.assert_not_called()

    def test_restricted_link_rejects_anonymous_and_unlisted_accounts(self):
        for username in ('', 'unlisted@example.com'):
            with self.subTest(username=username):
                self.assert_denied_before_resource_access(self.request(username))

    def test_public_link_requires_login_when_configured(self):
        self.link.user_scope = SCOPE_ALL_USERS
        with patch.object(views.settings, 'SHARE_LINK_LOGIN_REQUIRED', True):
            self.assert_denied_before_resource_access(self.request())

    def test_authorized_request_reaches_thumbnail_handler(self):
        for username, scope, session in (
            ('reader@example.com', SCOPE_SPECIFIC_USERS, {}),
            ('', SCOPE_ALL_USERS, {}),
            ('', SCOPE_SPECIFIC_EMAILS, {'link_authed_email_abcd': 'reader@example.com'}),
        ):
            with self.subTest(scope=scope):
                self.link.user_scope = scope
                if scope == SCOPE_SPECIFIC_EMAILS:
                    self.link.authed_details = json.dumps({'authed_emails': ['reader@example.com']})
                request = self.request(username, session)
                with patch.object(views, '_get_authorized_share_link_thumbnail',
                                  return_value=HttpResponse(b'test image')) as get_thumbnail:
                    response = views.share_link_thumbnail_get(request, self.link.token, 1024, '')
                    self.assertEqual(response.content, b'test image')
                    get_thumbnail.assert_called_once_with(request, self.link, 1024, '')

    def test_password_gate_remains_in_effect_for_both_views(self):
        self.link.is_encrypted = lambda: True
        request = self.request('reader@example.com')
        with patch.object(views, 'get_repo') as get_repo:
            response = views.share_link_thumbnail_get(request, self.link.token, 1024, '')
            self.assertEqual(response.content, b'')
            self.assertIn('no-store', response['Cache-Control'])
            self.assertNotIn('Last-Modified', response)
            response = views.share_link_thumbnail_create(request, self.link.token)
            self.assertEqual(response.status_code, 403)
            get_repo.assert_not_called()

    def test_internal_thumbnail_check_obeys_login_policy(self):
        self.link.user_scope = SCOPE_ALL_USERS
        for login_required, username, status in ((True, '', 403),
                                                  (True, 'reader@example.com', 200),
                                                  (False, '', 200)):
            with self.subTest(login_required=login_required, username=username), \
                    patch.object(internal_api, 'SHARE_LINK_LOGIN_REQUIRED', login_required), \
                    patch.object(internal_api, 'is_valid_internal_jwt', return_value=True), \
                    patch.object(internal_api, 'check_share_link_creator_permission', return_value=True), \
                    patch.object(internal_api.FileShare.objects, 'filter') as get_link:
                get_link.return_value.first.return_value = self.link
                request = APIRequestFactory().post('/check-thumbnail/', {'token': self.link.token})
                force_authenticate(request, self.request(username).user)
                response = internal_api.CheckShareLinkThumbnailAccess.as_view()(request)
                self.assertEqual(response.status_code, status)
