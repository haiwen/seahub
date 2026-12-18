# Copyright (c) 2012-2016 Seafile Ltd.
import hashlib
import os
import json
import logging
import datetime

from django.utils.translation import gettext as _
from urllib.parse import quote
from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import condition

from seaserv import get_repo, get_file_id_by_path

from seahub.auth.decorators import login_required_ajax, login_required
from seahub.views import check_folder_permission
from seahub.settings import THUMBNAIL_DEFAULT_SIZE, THUMBNAIL_EXTENSION, \
    THUMBNAIL_ROOT
import seahub.settings as settings
from seahub.thumbnail.utils import generate_thumbnail, generate_thumbnail_key, \
    get_thumbnail_src, get_share_link_thumbnail_src
from seahub.thumbnail.sizes import parse_thumbnail_size
from seahub.share.models import FileShare, check_share_link_access_by_scope, check_share_link_common
from seahub.share.utils import check_share_link_creator_permission, resolve_share_link_relative_path

# Get an instance of a logger
logger = logging.getLogger(__name__)

THUMBNAIL_CACHE_DAYS = getattr(settings, 'THUMBNAIL_CACHE_DAYS', 7)


@login_required_ajax
def thumbnail_create(request, repo_id):
    """create thumbnail from repo file list

    return thumbnail src
    """

    content_type = 'application/json; charset=utf-8'
    result = {}

    repo = get_repo(repo_id)
    if not repo:
        err_msg = _("Library does not exist.")
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    path = request.GET.get('path', None)
    if not path:
        err_msg = _("Invalid arguments.")
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    if repo.encrypted or check_folder_permission(request, repo_id, path) is None:
        err_msg = _("Permission denied.")
        return HttpResponse(json.dumps({"error": err_msg}), status=403,
                            content_type=content_type)

    size = request.GET.get('size', THUMBNAIL_DEFAULT_SIZE)
    size, err_msg = parse_thumbnail_size(size)
    if err_msg:
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    success, status_code = generate_thumbnail(request, repo_id, size, path)
    if success:
        src = get_thumbnail_src(repo_id, size, path)
        result['encoded_thumbnail_src'] = quote(src)
        return HttpResponse(json.dumps(result), content_type=content_type)
    else:
        err_msg = _('Failed to create thumbnail.')
        return HttpResponse(json.dumps({'err_msg': err_msg}),
                            status=status_code, content_type=content_type)


def latest_entry(request, repo_id, size, path):
    """Get the last modified time of the thumbnail file."""
    size, err_msg = parse_thumbnail_size(size)
    if err_msg:
        return None

    thumbnail_key = generate_thumbnail_key(repo_id, path)
    try:
        thumbnail_file = os.path.join(THUMBNAIL_ROOT, str(size), thumbnail_key)
        last_modified_time = os.path.getmtime(thumbnail_file)
        # convert float to datetime obj
        return datetime.datetime.fromtimestamp(last_modified_time)
    except os.error:
        return None
    except Exception as e:
        logger.error(e, exc_info=True)
        return None

def get_real_path_by_fs_and_req_path(fileshare, req_path):
    """ Return the real path of a file.

    The file could be a file in a shared dir or a shared file.
    """

    if fileshare.s_type == 'd':
        return resolve_share_link_relative_path(fileshare.path, req_path)
    return fileshare.path


def _share_link_thumbnail_scope_allowed(request, fileshare):
    if settings.SHARE_LINK_LOGIN_REQUIRED and not request.user.is_authenticated:
        return False
    return check_share_link_access_by_scope(request, fileshare)


@never_cache
def share_link_thumbnail_create(request, token):
    """generate thumbnail from dir download link page

    return thumbnail src to web
    """

    content_type = 'application/json; charset=utf-8'
    result = {}

    fileshare = FileShare.objects.get_valid_file_link_by_token(token)
    if not fileshare:
        err_msg = _("Invalid token.")
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    if (not _share_link_thumbnail_scope_allowed(request, fileshare)
            or not check_share_link_common(request, fileshare)[0]):
        err_msg = _("Permission denied.")
        return HttpResponse(json.dumps({"error": err_msg}), status=403,
                            content_type=content_type)

    repo_id = fileshare.repo_id
    repo = get_repo(repo_id)
    if not repo:
        err_msg = _("Library does not exist.")
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    if repo.encrypted:
        err_msg = _("Permission denied.")
        return HttpResponse(json.dumps({"error": err_msg}), status=403,
                            content_type=content_type)

    req_path = request.GET.get('path', None)
    if not req_path or '../' in req_path:
        err_msg = _("Invalid arguments.")
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    real_path = get_real_path_by_fs_and_req_path(fileshare, req_path)
    if not real_path or not check_share_link_creator_permission(fileshare, real_path, operation='view'):
        return HttpResponse(json.dumps({'error': _('Permission denied.')}), status=403,
                            content_type=content_type)

    size = request.GET.get('size', THUMBNAIL_DEFAULT_SIZE)
    size, err_msg = parse_thumbnail_size(size)
    if err_msg:
        return HttpResponse(json.dumps({"error": err_msg}), status=400,
                            content_type=content_type)

    success, status_code = generate_thumbnail(request, repo_id, size, real_path)
    if success:
        src = get_share_link_thumbnail_src(token, size, req_path)
        result['encoded_thumbnail_src'] = quote(src)
        return HttpResponse(json.dumps(result), content_type=content_type)
    else:
        err_msg = _('Failed to create thumbnail.')
        return HttpResponse(json.dumps({'err_msg': err_msg}),
                            status=status_code, content_type=content_type)


@never_cache
def share_link_thumbnail_get(request, token, size, path):
    """ handle thumbnail src from dir download link page

    return thumbnail file to web
    """
    size, err_msg = parse_thumbnail_size(size)
    if err_msg:
        return HttpResponse(err_msg, status=400)

    fileshare = FileShare.objects.get_valid_file_link_by_token(token)
    if not fileshare:
        return HttpResponse()

    if not _share_link_thumbnail_scope_allowed(request, fileshare):
        return HttpResponse(status=403)

    password_check_passed, _ = check_share_link_common(request, fileshare)
    if not password_check_passed:
        return HttpResponse()

    return _get_authorized_share_link_thumbnail(request, fileshare, size, path)


def _get_authorized_share_link_thumbnail(request, fileshare, size, path):
    image_path = get_real_path_by_fs_and_req_path(fileshare, path)
    if not image_path or not check_share_link_creator_permission(fileshare, image_path, operation='view'):
        return HttpResponse(status=403)

    repo_id = fileshare.repo_id
    repo = get_repo(repo_id)
    obj_id = get_file_id_by_path(repo_id, image_path)

    # check if file exist
    if not repo or not obj_id:
        return HttpResponse()

    # check if is allowed
    if repo.encrypted:
        return HttpResponse()

    return _serve_share_link_thumbnail(request, repo_id, size, image_path)


@condition(last_modified_func=latest_entry)
def _serve_share_link_thumbnail(request, repo_id, size, image_path):
    # Use MD5 of repo_id + path as thumbnail filename
    thumbnail_key = generate_thumbnail_key(repo_id, image_path)
    thumbnail_file = os.path.join(THUMBNAIL_ROOT, str(size), thumbnail_key)

    # generate_thumbnail will handle mtime comparison internally
    success, status_code = generate_thumbnail(request, repo_id, size, image_path)

    if success:
        try:
            with open(thumbnail_file, 'rb') as f:
                thumbnail = f.read()
            return HttpResponse(content=thumbnail,
                                content_type='image/' + THUMBNAIL_EXTENSION)
        except IOError as e:
            logger.error(e)
            return HttpResponse()
    else:
        return HttpResponse()
