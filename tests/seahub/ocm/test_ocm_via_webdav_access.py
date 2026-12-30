from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from seahub.ocm_via_webdav import ocm_api


PEER = 'https://peer.example.org/'
OTHER_ORIGIN = 'https://other.example.org/'
USER = 'member@example.org'


class OCMViaWebDAVAccessTest(TestCase):

    def setUp(self):
        patches = (
            patch.object(ocm_api, 'ENABLE_OCM_VIA_WEBDAV', True),
            patch.object(ocm_api, 'OCM_REMOTE_SERVERS', [{'server_url': PEER}]),
            patch.object(ocm_api, 'requests'),
            patch.object(ocm_api, 'ReceivedShares'),
        )
        for patcher in patches:
            self.addCleanup(patcher.stop)
            patcher.start()
        self.http = ocm_api.requests
        self.share = SimpleNamespace(share_with=USER, shared_by=f'sender@{PEER}',
                                     shared_secret='secret', name='file.txt')
        ocm_api.ReceivedShares.objects.get.return_value = self.share
        self.request = SimpleNamespace(user=SimpleNamespace(username=USER), GET={'share_id': '1', 'path': '/'})

    def test_unlisted_sender_is_rejected_before_network_or_persistence(self):
        request = SimpleNamespace(data={'sharedBy': f'sender@{OTHER_ORIGIN}'})
        response = ocm_api.SharesView().post(request)
        self.assertEqual(response.status_code, 403)
        ocm_api.ReceivedShares.assert_not_called()
        self.assertEqual(self.http.mock_calls, [])

    def test_existing_share_from_unlisted_sender_cannot_make_requests(self):
        self.share.shared_by = f'sender@{OTHER_ORIGIN}'
        for result in (ocm_api.ReceivedShareView().get(self.request, 1),
                       ocm_api.ReceivedShareView().delete(self.request, 1),
                       ocm_api.DownloadReceivedFileView().get(self.request)):
            self.assertEqual(result.status_code, 403)
        self.assertEqual(self.http.mock_calls, [])

    def test_cross_origin_provider_urls_are_rejected(self):
        provider = self.http.get.return_value
        provider.status_code = 200
        provider.json.return_value = {
            'resourceTypes': [{'protocols': {'webdav': OTHER_ORIGIN}}],
            'endPoint': OTHER_ORIGIN,
        }
        self.assertEqual(ocm_api.DownloadReceivedFileView().get(self.request).status_code, 502)
        self.http.get.assert_called_once_with(PEER + 'ocm-provider/', allow_redirects=False)
        self.assertEqual(ocm_api.ReceivedShareView().delete(self.request, 1).status_code, 502)
        self.http.post.assert_not_called()

    def test_same_origin_download_and_redirect_handling(self):
        provider = SimpleNamespace(status_code=200, json=lambda: {
            'resourceTypes': [{'protocols': {'webdav': '/webdav/'}}],
        })
        for status_code, expected_status in ((200, 200), (302, 502)):
            with self.subTest(status_code=status_code):
                self.http.get.side_effect = [provider, SimpleNamespace(status_code=status_code, content=b'file')]
                response = ocm_api.DownloadReceivedFileView().get(self.request)
                self.assertEqual(response.status_code, expected_status)
                self.http.get.assert_called_with(PEER + 'webdav/',
                                                 headers=ocm_api.get_webdav_auth_headers('secret'),
                                                 allow_redirects=False)
                if status_code == 200:
                    self.assertEqual(response.content, b'file')

    def test_download_checks_origin_after_resolving_path(self):
        provider = self.http.get.return_value
        provider.status_code = 200
        provider.json.return_value = {'resourceTypes': [{'protocols': {'webdav': '/webdav/'}}]}
        self.request.GET['path'] = '//other.example.org/file.txt'
        self.assertEqual(ocm_api.DownloadReceivedFileView().get(self.request).status_code, 502)
        self.http.get.assert_called_once_with(PEER + 'ocm-provider/', allow_redirects=False)
