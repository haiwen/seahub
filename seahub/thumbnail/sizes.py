from django.conf import settings


def parse_thumbnail_size(size):
    """Return (size_int, None) for a supported thumbnail or avatar size."""
    allowed_sizes = settings.THUMBNAIL_SIZE_LIMIT
    if isinstance(size, (str, int)) and not isinstance(size, bool):
        try:
            size = int(size)
        except ValueError:
            pass
        else:
            if size > 0 and size in allowed_sizes:
                return size, None

    return None, 'Thumbnail size is invalid, available sizes are %s' % ','.join(
        str(i) for i in allowed_sizes
    )
