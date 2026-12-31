import os

from django.conf import settings


def is_bloxberg_enabled():
    return getattr(settings, 'ENABLE_BLOXBERG', False)


def get_bloxberg_server():
    return getattr(settings, 'BLOXBERG_SERVER', '').strip().rstrip('/')


def get_bloxberg_explorer_url():
    return getattr(settings, 'BLOXBERG_EXPLORER_URL', 'https://blockexplorer.bloxberg.org').rstrip('/')


def get_bloxberg_certs_storage():
    storage = getattr(settings, 'BLOXBERG_CERTS_STORAGE', '')
    if storage:
        return storage
    conf_dir = os.environ.get('SEAFILE_CENTRAL_CONF_DIR')
    if conf_dir:
        return os.path.join(os.path.dirname(os.path.abspath(conf_dir)), 'seahub-data', 'bloxberg_certs')
    return '/tmp/bloxberg_certs'


def get_bloxberg_certs_limit():
    return int(getattr(settings, 'BLOXBERG_CERTS_LIMIT', 1000))


def get_bloxberg_lease_seconds():
    return max(1, int(getattr(settings, 'BLOXBERG_LEASE_SECONDS', 300)))


def get_bloxberg_max_attempts():
    return max(1, int(getattr(settings, 'BLOXBERG_MAX_ATTEMPTS', 3)))


def get_bloxberg_public_key():
    return getattr(settings, 'BLOXBERG_PUBLIC_KEY', '')


def get_bloxberg_api_key():
    return getattr(settings, 'BLOXBERG_API_KEY', '')


def get_bloxberg_ca_bundle():
    return getattr(settings, 'BLOXBERG_CA_BUNDLE', True)
