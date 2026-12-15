import json
from unittest.mock import patch

import pytest
import requests

from django.test import TestCase

from seahub import settings
from tests.api.apitestbase import ApiTestBase
from tests.api.urls import SERVER_INFO_URL

class MiscApiTest(ApiTestBase, TestCase):

    def test_server_info(self):
        r = requests.get(SERVER_INFO_URL)
        r.raise_for_status()
        info = r.json()
        self.assertTrue('version' in info)
        self.assertTrue('seafile-basic' in info['features'])
        self.assertFalse('disable-sync-with-any-folder' in info['features'])

    def test_server_info_thumbnail_capabilities(self):
        common_formats = {'jpg', 'pdf', 'ai', 'svg', 'epub', 'psb', 'avif'}
        service_only_formats = {'mp4', 'ogv', 'webm', 'mov', 'm4v', 'xmind', 'sdoc'}
        for enabled in (False, True):
            with self.subTest(enable_thumbnail_server=enabled):
                with patch.object(settings, 'ENABLE_THUMBNAIL_SERVER', enabled):
                    resp = self.client.get('/api2/server-info/')

                self.assertEqual(resp.status_code, 200)
                info = resp.json()
                self.assertIs(info['enable_thumbnail_server'], enabled)
                extensions = info['supported_thumbnail_extensions']
                self.assertIsInstance(extensions, list)
                self.assertTrue(common_formats.issubset(extensions))
                self.assertEqual(service_only_formats.intersection(extensions),
                                 service_only_formats if enabled else set())

    @pytest.mark.xfail
    def test_server_info_with_disable_sync(self):
        settings.DISABLE_SYNC_WITH_ANY_FOLDER = True

        resp = self.client.get('/api2/server-info/')
        info = json.loads(resp.content)
        self.assertTrue('disable-sync-with-any-folder' in info['features'])
