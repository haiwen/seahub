# -*- coding: utf-8 -*-
import hashlib
import importlib.util
import io
import socket
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

try:
    from PIL import Image
except ImportError:
    Image = None


def _make_png_bytes():
    buf = io.BytesIO()
    img = Image.new('RGB', (4, 4), color=(10, 20, 30))
    img.save(buf, format='PNG')
    return buf.getvalue()


def _load_avatar_module():
    # Lightweight stubs so tests run without a full Django/Seafile DB environment.
    django_mod = types.ModuleType('django')
    django_conf = types.ModuleType('django.conf')
    django_conf.settings = types.SimpleNamespace(
        OAUTH_AVATAR_MAX_SIZE=2 * 1024 * 1024,
        OAUTH_AVATAR_TIMEOUT=5,
        OAUTH_AVATAR_ALLOW_PRIVATE_NETWORKS=False,
    )
    django_core = types.ModuleType('django.core')
    django_core_files = types.ModuleType('django.core.files')
    django_core_files_base = types.ModuleType('django.core.files.base')

    class _ContentFile:
        def __init__(self, content):
            self.content = content

    django_core_files_base.ContentFile = _ContentFile

    seahub_avatar = types.ModuleType('seahub.avatar')
    seahub_avatar_models = types.ModuleType('seahub.avatar.models')
    seahub_avatar_signals = types.ModuleType('seahub.avatar.signals')
    seahub_avatar_util = types.ModuleType('seahub.avatar.util')

    avatar_cls = MagicMock()
    seahub_avatar_models.Avatar = avatar_cls
    seahub_avatar_signals.avatar_updated = MagicMock()
    seahub_avatar_util.invalidate_cache = MagicMock()

    stubs = {
        'django': django_mod,
        'django.conf': django_conf,
        'django.core': django_core,
        'django.core.files': django_core_files,
        'django.core.files.base': django_core_files_base,
        'seahub.avatar': seahub_avatar,
        'seahub.avatar.models': seahub_avatar_models,
        'seahub.avatar.signals': seahub_avatar_signals,
        'seahub.avatar.util': seahub_avatar_util,
    }
    mod_path = Path(__file__).with_name('avatar.py')
    spec = importlib.util.spec_from_file_location('oauth_avatar_under_test', mod_path)
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(mod)
    return mod, avatar_cls, seahub_avatar_signals.avatar_updated, seahub_avatar_util.invalidate_cache


class _FakeResponse:
    def __init__(self, status_code=200, body=b'', headers=None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.closed = False

    def iter_content(self, chunk_size=8192):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        self.closed = True


@unittest.skipIf(Image is None, 'Pillow not installed')
class OAuthAvatarSyncTests(unittest.TestCase):
    def setUp(self):
        self.mod, self.avatar_cls, self.signal, self.invalidate = _load_avatar_module()
        self.user = types.SimpleNamespace(username='alice@example.com')

    def test_ssrf_blocks_unsafe_urls(self):
        self.assertFalse(self.mod._is_safe_url('file:///etc/passwd'))
        for ip in ('127.0.0.1', '169.254.169.254', '10.0.0.1'):
            with patch.object(
                socket,
                'getaddrinfo',
                return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 0))],
            ):
                self.assertFalse(self.mod._is_safe_url(f'https://evil.example/a.png'))

    def test_ssrf_blocks_redirect_to_loopback(self):
        def fake_dns(host, _port):
            ip = '93.184.216.34' if host == 'public.example' else '127.0.0.1'
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 0))]

        resp1 = _FakeResponse(status_code=302, headers={'Location': 'http://internal.example/secret'})
        with patch.object(socket, 'getaddrinfo', side_effect=fake_dns), \
                patch.object(self.mod.requests, 'get', return_value=resp1) as mock_get:
            self.assertFalse(self.mod.sync_oauth_avatar(self.user, 'https://public.example/a.png'))
            self.assertEqual(mock_get.call_count, 1)

    def test_valid_png_download_and_save(self):
        png = _make_png_bytes()
        self.avatar_cls.objects.filter.return_value.first.return_value = None
        instance = MagicMock()
        self.avatar_cls.return_value = instance

        with patch.object(
            socket,
            'getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))],
        ), patch.object(self.mod.requests, 'get', return_value=_FakeResponse(200, png)):
            ok = self.mod.sync_oauth_avatar(self.user, 'https://cdn.example/avatar.png')

        self.assertTrue(ok)
        instance.avatar.save.assert_called_once()
        instance.save.assert_called_once()
        self.signal.send.assert_called_once()
        self.invalidate.assert_called_once_with('alice@example.com')

    def test_identical_hash_dedup(self):
        png = _make_png_bytes()
        existing = MagicMock()
        existing.avatar.open.return_value.__enter__.return_value = io.BytesIO(png)
        self.avatar_cls.objects.filter.return_value.first.return_value = existing

        with patch.object(
            socket,
            'getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))],
        ), patch.object(self.mod.requests, 'get', return_value=_FakeResponse(200, png)):
            ok = self.mod.sync_oauth_avatar(self.user, 'https://cdn.example/avatar.png')

        self.assertFalse(ok)
        self.avatar_cls.assert_not_called()

    def test_rejects_oversized_and_invalid_bytes(self):
        self.mod.settings.OAUTH_AVATAR_MAX_SIZE = 16
        with patch.object(
            socket,
            'getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))],
        ), patch.object(self.mod.requests, 'get', return_value=_FakeResponse(200, b'x' * 32)):
            self.assertFalse(self.mod.sync_oauth_avatar(self.user, 'https://cdn.example/big.png'))

        self.mod.settings.OAUTH_AVATAR_MAX_SIZE = 2 * 1024 * 1024
        with patch.object(
            socket,
            'getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 0))],
        ), patch.object(self.mod.requests, 'get', return_value=_FakeResponse(200, b'not an image')):
            self.assertFalse(self.mod.sync_oauth_avatar(self.user, 'https://cdn.example/bad.png'))


if __name__ == '__main__':
    unittest.main()
