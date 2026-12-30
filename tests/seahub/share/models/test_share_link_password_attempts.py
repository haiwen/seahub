from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings

from seahub.share import models


@override_settings(CACHES={'default': {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'share-link-password-attempt-tests',
}})
class ShareLinkPasswordAttemptsTest(SimpleTestCase):
    def test_attempt_limit_is_shared_across_sessions_and_scoped_to_link_and_address(self):
        factory = RequestFactory()
        share = models.FileShare(token='share-token', password=models.make_password('correct-password'))
        other_share = models.FileShare(token='other-token', password=share.password)

        def submit(link, password, ip='192.0.2.1', **headers):
            request = factory.post('/', {'password': password}, REMOTE_ADDR=ip, **headers)
            request.session = {}
            return models.check_share_link_common(request, link)

        with patch.object(models, 'set_share_link_access') as grant_access:
            for _ in range(5):
                passed, msg = submit(share, 'wrong-password')
                self.assertFalse(passed)
                self.assertEqual(str(msg), 'Please enter a correct password.')

            passed, msg = submit(share, 'correct-password', HTTP_X_FORWARDED_FOR='192.0.2.2')
            self.assertFalse(passed)
            self.assertEqual(str(msg), 'Too many password attempts. Please try again later.')
            grant_access.assert_not_called()

            self.assertTrue(submit(share, 'correct-password', ip='192.0.2.2')[0])
            self.assertTrue(submit(other_share, 'correct-password')[0])
