# Copyright (c) 2012-2016 Seafile Ltd.
import logging
import posixpath
import re

import dateutil.parser

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from seaserv import seafile_api

from seahub.api2.authentication import (AuthenticationFailed as TokenAuthenticationFailed,
                                        DeviceRemoteWipedException, TokenAuthentication)
from seahub.api2.throttling import AnonRateThrottle, UserRateThrottle
from seahub.api2.utils import api_error
from seahub.constants import PERMISSION_READ_WRITE
from seahub.settings import ENABLE_RESUMABLE_FILEUPLOAD, SHARE_LINK_LOGIN_REQUIRED
from seahub.share.models import (FileShare, UploadLinkShare, check_share_link_access,
                                check_share_link_access_by_scope)
from seahub.utils.repo import parse_repo_perm
from seahub.views import check_folder_permission

logger = logging.getLogger(__name__)


def _get_authorized_link(request, token, repo_id):
    if not re.fullmatch(r'[a-f0-9]{1,100}', token):
        return None

    share_link = FileShare.objects.filter(token=token, repo_id=repo_id).first()
    upload_link = UploadLinkShare.objects.filter(token=token, repo_id=repo_id).first()
    # The two link types have separate token namespaces in the database.
    if bool(share_link) == bool(upload_link):
        return None

    link = share_link or upload_link
    if link.is_expired():
        return None
    if share_link:
        if (not share_link.is_dir_share_link() or
                not share_link.get_permissions()['can_upload'] or
                (SHARE_LINK_LOGIN_REQUIRED and not request.user.is_authenticated) or
                not check_share_link_access_by_scope(request, share_link)):
            return None
    if link.is_encrypted() and not check_share_link_access(request, token, is_upload_link=bool(upload_link)):
        return None
    return link


def _canonical_path(path):
    return posixpath.normpath('/' + path.lstrip('/'))


def _is_inside(path, directory):
    return path == directory or path.startswith(directory.rstrip('/') + '/')


def _valid_path(path):
    return bool(path) and '\\' not in path and '\x00' not in path and not (
        {'.', '..'} & set(path.split('/')))


def _can_upload_to_folder(request, repo_id, folder, link):
    if link:
        return seafile_api.check_permission_by_path(repo_id, folder, link.username) == PERMISSION_READ_WRITE
    return parse_repo_perm(check_folder_permission(request, repo_id, folder)).can_upload


def _offset_response(uploaded_bytes):
    response = Response({'uploadedBytes': uploaded_bytes})
    if ENABLE_RESUMABLE_FILEUPLOAD:
        response['Accept-Ranges'] = 'bytes'
    return response


class RepoFileUploadedBytesView(APIView):

    authentication_classes = (TokenAuthentication, SessionAuthentication)
    throttle_classes = (UserRateThrottle, AnonRateThrottle)

    @method_decorator(never_cache)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def handle_exception(self, exc):
        if (isinstance(exc, (AuthenticationFailed, TokenAuthenticationFailed, NotAuthenticated, PermissionDenied))
                and not isinstance(exc, DeviceRemoteWipedException)):
            return _offset_response(0)
        return super().handle_exception(exc)

    def get(self, request, repo_id):
        """ For resumable fileupload

        Optional token identifies a share link or an upload link. Without it,
        check the current authenticated user's upload permission.
        Optional file_mtime is an ISO 8601 timestamp with timezone.
        """

        # Legacy clients may query without credentials. Returning a zero offset
        # lets them start uploading from the beginning without exposing the
        # actual offset. The upload itself still requires authorization.
        tokens = request.GET.getlist('token')
        link = None
        if tokens:
            if len(tokens) == 1:
                link = _get_authorized_link(request, tokens[0], repo_id)
            if not link:
                return _offset_response(0)
        elif not request.user.is_authenticated:
            return _offset_response(0)

        parent_dir = request.GET.get('parent_dir', None)
        if not _valid_path(parent_dir):
            error_msg = 'parent_dir invalid.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)
        parent_dir = _canonical_path(parent_dir)

        file_name = request.GET.get('file_name')
        if not _valid_path(file_name) or file_name.endswith('/'):
            error_msg = 'file_name invalid.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)

        # Folder upload retries may pass an absolute path under parent_dir.
        file_path = _canonical_path(posixpath.join(parent_dir, file_name))
        if file_path == parent_dir or not _is_inside(file_path, parent_dir):
            return _offset_response(0)

        if link:
            link_root = _canonical_path(link.path)
            if not _is_inside(parent_dir, link_root):
                return _offset_response(0)

        file_mtime = request.GET.get('file_mtime')
        last_modify = 0
        if file_mtime:
            try:
                mtime = dateutil.parser.isoparse(file_mtime)
                if mtime.tzinfo is None:
                    raise ValueError('Timezone is required.')
                last_modify = int(mtime.timestamp())
            except (TypeError, ValueError, OverflowError):
                error_msg = 'file_mtime invalid, should be ISO 8601 format with timezone.'
                return api_error(status.HTTP_400_BAD_REQUEST, error_msg)

        # resource check
        repo = seafile_api.get_repo(repo_id)
        if not repo:
            error_msg = 'Library %s not found.' % repo_id
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if not seafile_api.get_dir_id_by_path(repo_id, parent_dir):
            error_msg = 'Folder %s not found.' % parent_dir
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if link and ((isinstance(link, UploadLinkShare) and repo.encrypted) or
                     seafile_api.get_repo_status(repo_id) == 1 or
                     (link_root != parent_dir and not _can_upload_to_folder(request, repo_id, link_root, link))):
            return _offset_response(0)

        if not _can_upload_to_folder(request, repo_id, parent_dir, link):
            return _offset_response(0)

        # A folder upload can have partial data before the destination
        # subfolders are created. Check the closest existing parent directory.
        target_dir = posixpath.dirname(file_path)
        while target_dir != parent_dir and not seafile_api.get_dir_id_by_path(repo_id, target_dir):
            target_dir = posixpath.dirname(target_dir)

        if target_dir != parent_dir and not _can_upload_to_folder(request, repo_id, target_dir, link):
            return _offset_response(0)

        try:
            uploadedBytes = seafile_api.get_upload_tmp_file_offset(repo_id, file_path, last_modify)
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        return _offset_response(uploadedBytes)
