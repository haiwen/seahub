import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from seahub.api2.endpoints import share_link_auth
from seahub.share.models import FileShare
from seahub.share.utils import SCOPE_SPECIFIC_EMAILS, SCOPE_SPECIFIC_USERS


class ShareLinkAuthTest(unittest.TestCase):

    def test_management_requires_ownership_and_current_target_permission(self):
        for view, scope in (
            (share_link_auth.ShareLinkUserAuthView, SCOPE_SPECIFIC_USERS),
            (share_link_auth.ShareLinkEmailAuthView, SCOPE_SPECIFIC_EMAILS),
        ):
            for method in ('get', 'post', 'delete'):
                for username, permission, expected_status in (
                    ('other', 'rw', 403),
                    ('owner', 'invisible', 403),
                    ('owner', 'rw', 200),
                ):
                    with self.subTest(scope=scope, method=method, username=username, permission=permission), \
                            patch.object(FileShare.objects, 'get') as get_share, \
                            patch.object(share_link_auth, 'seafile_api') as api, \
                            patch.object(share_link_auth, 'IS_EMAIL_CONFIGURED', True):
                        share = FileShare(username='owner', repo_id='repo', path='/shared/',
                                          token='token', user_scope=scope, authed_details='{}')
                        share.save = Mock()
                        get_share.return_value = share
                        api.check_permission_by_path.return_value = permission
                        emails = '' if scope == SCOPE_SPECIFIC_EMAILS and method == 'post' else []
                        request = SimpleNamespace(
                            user=SimpleNamespace(username=username), GET={'path': '/ignored/'},
                            data={'emails': emails},
                        )

                        response = getattr(view(), method)(request, share.token)

                        self.assertEqual(response.status_code, expected_status)
                        if username == 'owner':
                            api.check_permission_by_path.assert_called_once_with('repo', '/shared/', 'owner')
                        else:
                            api.check_permission_by_path.assert_not_called()
                        if expected_status == 403:
                            share.save.assert_not_called()
