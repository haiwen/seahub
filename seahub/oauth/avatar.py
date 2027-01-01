# -*- coding: utf-8 -*-
import hashlib
import ipaddress
import logging
import socket
from io import BytesIO
from urllib.parse import urljoin, urlparse

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image

from seahub.avatar.models import Avatar
from seahub.avatar.signals import avatar_updated
from seahub.avatar.util import invalidate_cache

logger = logging.getLogger(__name__)

_ALLOWED_FORMATS = {
    'PNG': 'png',
    'JPEG': 'jpg',
    'WEBP': 'webp',
    'GIF': 'gif',
}
_MAX_REDIRECTS = 3


def _is_safe_url(url, allow_private=False):
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return False

    if allow_private:
        return True

    try:
        addrinfo = socket.getaddrinfo(parsed.hostname, None)
    except OSError:
        return False

    if not addrinfo:
        return False

    for entry in addrinfo:
        ip_str = entry[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False

    return True


def _fetch_image_bytes(avatar_url, max_size, timeout, allow_private):
    current_url = avatar_url
    for _ in range(_MAX_REDIRECTS + 1):
        if not _is_safe_url(current_url, allow_private=allow_private):
            logger.warning('Refusing to fetch unsafe OAuth avatar URL: %s', current_url)
            return None

        resp = requests.get(
            current_url,
            stream=True,
            timeout=timeout,
            allow_redirects=False,
        )
        try:
            if 300 <= resp.status_code < 400 and resp.headers.get('Location'):
                current_url = urljoin(current_url, resp.headers['Location'])
                continue

            if resp.status_code != 200:
                logger.warning(
                    'OAuth avatar fetch returned HTTP %s for %s',
                    resp.status_code,
                    current_url,
                )
                return None

            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=8192):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_size:
                    logger.warning('OAuth avatar exceeds max size (%s bytes)', max_size)
                    return None
                chunks.append(chunk)
            return b''.join(chunks)
        finally:
            resp.close()

    logger.warning('OAuth avatar fetch exceeded maximum redirects (%s)', _MAX_REDIRECTS)
    return None


def _detect_image_ext(data):
    try:
        with Image.open(BytesIO(data)) as img:
            img_format = (img.format or '').upper()
            img.verify()
    except Exception:
        return None
    return _ALLOWED_FORMATS.get(img_format)


def _current_primary_digest(username):
    current = Avatar.objects.filter(emailuser=username, primary=True).first()
    if not current or not current.avatar:
        return None
    try:
        with current.avatar.open('rb') as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except Exception:
        return None


def sync_oauth_avatar(user, avatar_url):
    """Download and store a user's avatar from an OAuth/OIDC picture URL."""
    if not avatar_url or not isinstance(avatar_url, str):
        return False

    max_size = getattr(settings, 'OAUTH_AVATAR_MAX_SIZE', 2 * 1024 * 1024)
    timeout = getattr(settings, 'OAUTH_AVATAR_TIMEOUT', 5)
    allow_private = getattr(settings, 'OAUTH_AVATAR_ALLOW_PRIVATE_NETWORKS', False)

    data = _fetch_image_bytes(
        avatar_url.strip(),
        max_size=max_size,
        timeout=timeout,
        allow_private=allow_private,
    )
    if not data:
        return False

    ext = _detect_image_ext(data)
    if not ext:
        logger.warning('OAuth avatar for %s is not a supported image format', user.username)
        return False

    digest = hashlib.sha256(data).hexdigest()
    if _current_primary_digest(user.username) == digest:
        return False

    avatar = Avatar(emailuser=user.username, primary=True)
    avatar.avatar.save(f'oauth_{digest[:12]}.{ext}', ContentFile(data))
    avatar.save()
    avatar_updated.send(sender=Avatar, user=user, avatar=avatar)
    invalidate_cache(user.username)
    return True
