# Copyright (c) 2012-2016 Seafile Ltd.
import logging
import os
import posixpath
import jwt
import re
import ipaddress
import socket
import tempfile
from io import BytesIO
from urllib.parse import quote as urlquote
from urllib.parse import unquote, urlsplit, urlunsplit
import requests
import urllib3
import json
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.http import HttpResponse

from seahub.api2.authentication import SessionCRSFCheckFreeAuthentication, TokenAuthentication
from seahub.api2.models import Token
from seahub.api2.throttling import UserRateThrottle
from seahub.api2.utils import api_error, is_valid_internal_jwt, get_user_common_info
from seahub.base.accounts import User
from seahub.repo_api_tokens.models import RepoAPITokens
from seahub.seadoc.settings import SDOC_IMAGES_DIR
from seahub.seadoc.utils import gen_seadoc_image_parent_path, get_seadoc_asset_upload_link
from seahub.settings import SEADOC_PRIVATE_KEY, SERVICE_URL, SHARE_LINK_LOGIN_REQUIRED
from seahub.share.models import UploadLinkShare, FileShare, check_share_link_access, check_share_link_access_by_scope
from seahub.share.utils import check_share_link_creator_permission, resolve_share_link_relative_path
from seaserv import seafile_api

from seahub.tags.models import FileUUIDMap
from seahub.repo_metadata.utils import FACES_SAVE_PATH
from seahub.utils.document_assets import get_asset_path, is_valid_asset_filename
from seahub.utils.file_types import IMAGE
from seahub.utils.repo import parse_repo_perm
from seahub.views.file import send_file_access_msg, FILE_TYPE_FOR_NEW_FILE_LINK
from seahub.utils import normalize_file_path, get_file_type_and_ext, gen_inner_file_get_url
from seahub.views import check_folder_permission


logger = logging.getLogger(__name__)

OP_DOWNLOAD = 'download'
OP_UPLOAD = 'upload'
AVAILABLE_OPS = [
    OP_UPLOAD,
    OP_DOWNLOAD
]

SEADOC_IMAGE_CONVERT_LIMIT = 50

class InternalUserListView(APIView):
    throttle_classes = (UserRateThrottle, )
    
    def post(self, request):
        # permission check
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        is_valid = is_valid_internal_jwt(auth)
        if not is_valid:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        # argument check
        user_id_list = request.data.get('user_id_list')
        if not isinstance(user_id_list, list):
            error_msg = 'user_id_list invalid.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)

        # main
        user_list = list()
        for user_id in user_id_list:
            if not isinstance(user_id, str):
                continue
            user_info = get_user_common_info(user_id)
            user_list.append(user_info)

        return Response({'user_list': user_list})


class InternalCheckShareLinkAccess(APIView):
    authentication_classes = (SessionCRSFCheckFreeAuthentication, )
    throttle_classes = (UserRateThrottle, )
    
    def post(self, request):
        
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        is_valid = is_valid_internal_jwt(auth)
        if not is_valid:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        link_token = request.data.get('token')
        ip_addr = request.data.get('ip_addr')
        user_agent = request.data.get('user_agent')

        share_obj = UploadLinkShare.objects.filter(token=link_token).first()
        if share_obj:
            share_obj.s_type = 'u'
        else:
            share_obj = FileShare.objects.filter(token=link_token).first()
            
        if not share_obj:
            error_msg = 'Link does not exist.'
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if share_obj.is_expired():
            error_msg = 'Link is expired.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)
        
        if share_obj.s_type != 'u':

            if share_obj.is_encrypted() and not check_share_link_access(request,
                                                                        link_token):
                error_msg = 'Permission denied.'
                return api_error(status.HTTP_403_FORBIDDEN, error_msg)

            if not check_share_link_access_by_scope(request, share_obj):
                error_msg = 'Permission denied.'
                return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        repo_id = share_obj.repo_id
        repo = seafile_api.get_repo(repo_id)
        if not repo:
            error_msg = 'Repo not found.'
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)
        file_path, parent_dir = '', ''
        share_path = share_obj.path
        share_type = share_obj.s_type
        if share_type == 'f':
            file_path = share_path
            can_download = share_obj.get_permissions()['can_download']
            if not can_download:
                # Some previews use the fileserver URL backed by the share token.
                filename = os.path.basename(file_path)
                filetype, _ = get_file_type_and_ext(filename)
                ignore_download_perms = filetype in FILE_TYPE_FOR_NEW_FILE_LINK
                if not ignore_download_perms:
                    return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
            operation = 'download' if can_download else 'view'
            if not check_share_link_creator_permission(share_obj, file_path, operation=operation):
                return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
        else:
            parent_dir = share_path
            if share_type != 'u' and not check_share_link_creator_permission(share_obj, parent_dir, operation='view'):
                return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
            
        resp_json = {
            'repo_id': repo_id,
            'file_path': file_path,
            'parent_dir': parent_dir,
            'share_type': share_type
        }
        send_file_access_msg(request, repo, file_path, 'share-link', custom_ip=ip_addr, custom_agent=user_agent)
        return Response(resp_json)


class InternalCheckFileOperationAccess(APIView):
    authentication_classes = (SessionCRSFCheckFreeAuthentication, )
    
    def _get_user_by_accont_token(self, token):
    
        if not token:
            return None
    
        try:
            token = Token.objects.get(key=token)
        except Token.DoesNotExist:
            return None
    
        try:
            user = User.objects.get(email=token.user)
        except User.DoesNotExist:
            return None
    
        return user.username

    def post(self, request, repo_id):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        is_valid = is_valid_internal_jwt(auth)
        if not is_valid:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        file_path = request.data.get('path', '/')
        file_path = normalize_file_path(file_path)
        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)

        file_id = seafile_api.get_file_id_by_path(repo_id, file_path)
        if not file_id:
            error_msg = 'File not found'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)
        
        filename = os.path.basename(file_path)
        filetype, ext = get_file_type_and_ext(filename)
        
        # The download permission can be ignored when the permission check
        # called from seaf-server for some file types such as video, markdown and pdf
        # which is viewed / downloaded directly by requesting seaf-server.
        
        ignore_download_perms = filetype in FILE_TYPE_FOR_NEW_FILE_LINK
        
        token = request.data.get('token') # account token or repo token
        ip_addr = request.data.get('ip_addr')
        user_agent = request.data.get('user_agent')
        op = request.data.get('op')
        if op not in AVAILABLE_OPS:
            error_msg = 'operation is invalid.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)
        
        username = request.user.username  # user info from cookie
        if not username:
            # take token as account token
            username = self._get_user_by_accont_token(token)
        
        if username:
            permission = seafile_api.check_permission_by_path(
                repo_id, os.path.dirname(file_path), username)
            if not permission:
                error_msg = 'Permission denied.'
                return api_error(status.HTTP_403_FORBIDDEN, error_msg)

            op_perms = parse_repo_perm(permission)

            if op == OP_DOWNLOAD:
                if not (op_perms.can_download or
                        (ignore_download_perms and op_perms.can_preview)):
                    error_msg = 'Permission denied.'
                    return api_error(status.HTTP_403_FORBIDDEN, error_msg)
            if op == OP_UPLOAD and not op_perms.can_upload:
                error_msg = 'Permission denied.'
                return api_error(status.HTTP_403_FORBIDDEN, error_msg)
            
            send_file_access_msg(request, repo, file_path, 'web', custom_ip=ip_addr, custom_agent=user_agent)
            return Response({'user': username})
        
        # if there is no username, take token as repo api token
        if not token:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        rat = RepoAPITokens.objects.filter(repo_id=repo_id, token=token).first()
        if not rat:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        if repo.encrypted:
            return api_error(status.HTTP_403_FORBIDDEN, 'Encrypted library does not support API tokens.')

        return Response({'user': rat.app_name})


class InternalBatchFileDownloadTokensView(APIView):
    authentication_classes = (SessionCRSFCheckFreeAuthentication, )
    throttle_classes = (UserRateThrottle, )

    def post(self, request, repo_id):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        if not is_valid_internal_jwt(auth):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        paths = request.data.get('paths')
        username = request.data.get('username')
        if not isinstance(paths, list) or not paths:
            return api_error(status.HTTP_400_BAD_REQUEST, 'paths invalid.')
        if not isinstance(username, str) or not username:
            return api_error(status.HTTP_400_BAD_REQUEST, 'username invalid.')

        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)

        permission = seafile_api.check_permission_by_path(repo_id, '/', username)
        if not permission:
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        files = []
        for raw_path in paths:
            if not isinstance(raw_path, str):
                continue
            path = normalize_file_path(raw_path)
            file_id = seafile_api.get_file_id_by_path(repo_id, path)
            if not file_id:
                continue
            token = seafile_api.get_fileserver_access_token(repo_id, file_id, 'download', username, use_onetime=True)
            if not token:
                continue
            files.append({
                'repo_id': repo_id,
                'path': path,
                'name': os.path.basename(path),
                'download_token': token,
                'url': '%s/library/%s/%s%s' % (
                    SERVICE_URL.rstrip('/'),
                    repo_id,
                    urlquote(repo.name),
                    urlquote(path, safe='/'),
                ),
            })

        return Response({'files': files})

class CheckThumbnailAccess(APIView):
    authentication_classes = (SessionCRSFCheckFreeAuthentication, )

    def post(self, request, repo_id):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        path = request.data.get('path')
        is_valid = is_valid_internal_jwt(auth)
        if not is_valid:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        if not path:
            error_msg = 'path invalid'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        path = normalize_file_path(path)
        
        file_id = seafile_api.get_file_id_by_path(repo_id, path)
        if not file_id:
            error_msg = 'Thumbnail file not found'
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)
        
        parent_dir = os.path.dirname(path)
        
        if check_folder_permission(request, repo_id, parent_dir) is None:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        return Response({'success': True})


class InternalConverterFile(APIView):
    authentication_classes = ()
    permission_classes = ()
    throttle_classes = (UserRateThrottle,)

    def _claims(self, request):
        auth = request.headers.get('Authorization', '').split()
        if len(auth) != 2 or auth[0].lower() != 'token':
            return None
        try:
            return jwt.decode(
                auth[1], SEADOC_PRIVATE_KEY, algorithms=['HS256'],
                audience='seadoc-converter-file',
                options={'require': ['exp', 'aud', 'repo_id', 'file_id', 'filename', 'username']})
        except jwt.InvalidTokenError:
            return None

    def get(self, request):
        claims = self._claims(request)
        if claims is None:
            return api_error(403, 'Permission denied.')
        try:
            repo_id, file_id, filename = claims['repo_id'], claims['file_id'], claims['filename']
            image_name = request.query_params.get('image_name')
            if image_name is not None:
                if (not image_name or any(c in image_name for c in ('/', '\\', '\x00'))
                        or image_name in ('.', '..')):
                    return api_error(400, 'image_name invalid.')
                doc_uuid = claims.get('doc_uuid')
                uuid_map = FileUUIDMap.objects.get_fileuuidmap_by_uuid(doc_uuid) if doc_uuid else None
                repo = seafile_api.get_repo(repo_id)
                if repo and repo.is_virtual:
                    repo_id = repo.origin_repo_id
                if not uuid_map or uuid_map.repo_id != repo_id:
                    return api_error(403, 'Permission denied.')
                image_path = posixpath.join(SDOC_IMAGES_DIR, str(doc_uuid), image_name)
                file_id = seafile_api.get_file_id_by_path(repo_id, image_path)
                filename = image_name
            if not file_id:
                return api_error(404, 'File not found.')
            token = seafile_api.get_fileserver_access_token(
                repo_id, file_id, 'download', claims['username'], use_onetime=True)
            if not token:
                return api_error(404, 'File not found.')
            # Only this configured internal fileserver is contacted; never follow redirects.
            resp = requests.get(gen_inner_file_get_url(token, filename),
                                timeout=30, allow_redirects=False)
            if resp.status_code != 200:
                logger.error('Converter source download failed: %s', resp.status_code)
                return api_error(502, 'Failed to read conversion file.')
            return HttpResponse(resp.content, content_type='application/octet-stream')
        except Exception:
            logger.exception('Failed to read conversion file')
            return api_error(500, 'Internal Server Error')

    def post(self, request):
        claims = self._claims(request)
        if claims is None or not claims.get('output_path'):
            return api_error(403, 'Permission denied.')
        uploaded = request.FILES.get('file')
        if uploaded is None:
            return api_error(400, 'file invalid.')
        # Destination and author come exclusively from the upstream-signed grant.
        output_path = claims['output_path']
        parent_dir, filename = posixpath.split(output_path)
        if (not output_path.startswith('/') or not filename or filename in ('.', '..')
                or '\\' in output_path or '\x00' in output_path
                or '..' in output_path.split('/')):
            return api_error(400, 'output_path invalid.')
        tmp_path = None
        try:
            if seafile_api.check_quota(claims['repo_id'], uploaded.size) < 0:
                return api_error(400, 'Out of quota.')
            with tempfile.NamedTemporaryFile(prefix='converter-', delete=False) as tmp:
                tmp_path = tmp.name
                for chunk in uploaded.chunks():
                    tmp.write(chunk)
            seafile_api.post_file(claims['repo_id'], tmp_path, parent_dir,
                                 filename, claims['username'])
            return Response({'success': True})
        except Exception:
            logger.exception('Failed to save conversion result')
            return api_error(500, 'Internal Server Error')
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
    
class CheckThumbnailAccessByUserToken(APIView):
    authentication_classes = (TokenAuthentication, )
    
    def post(self, request, repo_id):
        path = request.data.get('path')
        if not path:
            error_msg = 'path invalid'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        path = normalize_file_path(path)
        
        file_id = seafile_api.get_file_id_by_path(repo_id, path)
        if not file_id:
            error_msg = 'Thumbnail file not found'
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)
        
        parent_dir = os.path.dirname(path)
        
        if check_folder_permission(request, repo_id, parent_dir) is None:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        return Response({'success': True})


class SeafileSaveFaceView(APIView):
    authentication_classes = ()
    throttle_classes = (UserRateThrottle,)

    def post(self, request, repo_id):
        auth = request.headers.get('authorization', '').split()
        if not is_valid_internal_jwt(auth):
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        image = request.FILES.get('image', None)
        if not image:
            return api_error(status.HTTP_400_BAD_REQUEST, 'image invalid')

        filename = request.data.get('filename', '')
        if not filename or filename != os.path.basename(filename):
            return api_error(status.HTTP_400_BAD_REQUEST, 'filename invalid')

        replace = request.data.get('replace', False)
        if isinstance(replace, str):
            replace = replace.lower() in ('1', 'true', 't')
        else:
            replace = bool(replace)

        repo = seafile_api.get_repo(repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, 'Library %s not found.' % repo_id)

        tmp_file_path = ''
        try:
            with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
                for chunk in image.chunks():
                    tmp_file.write(chunk)
                tmp_file_path = tmp_file.name

            if replace:
                seafile_api.del_file(repo_id, FACES_SAVE_PATH, json.dumps([filename]), 'system')
            seafile_api.post_file(repo_id, tmp_file_path, FACES_SAVE_PATH, filename, 'system')
        except Exception as e:
            logger.error(e)
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, 'Internal Server Error')
        finally:
            if tmp_file_path and os.path.exists(tmp_file_path):
                os.remove(tmp_file_path)

        return Response({'success': True})

class CheckShareLinkThumbnailAccess(APIView):
    authentication_classes = (SessionCRSFCheckFreeAuthentication,)
    
    def post(self, request):
        auth = request.META.get('HTTP_AUTHORIZATION', '').split()
        link_token = request.data.get('token')
        is_valid = is_valid_internal_jwt(auth)
        if not is_valid:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        
        share_obj = FileShare.objects.filter(token=link_token).first()

        if not share_obj:
            error_msg = 'Link does not exist.'
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if share_obj.is_expired():
            error_msg = 'Link is expired.'
            return api_error(status.HTTP_400_BAD_REQUEST, error_msg)

        if SHARE_LINK_LOGIN_REQUIRED and not request.user.is_authenticated:
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        if share_obj.is_encrypted() and not check_share_link_access(request,
                                                                    link_token):
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        if not check_share_link_access_by_scope(request, share_obj):
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)

        if share_obj.s_type == 'f':
            file_path = normalize_file_path(share_obj.path)
        elif share_obj.s_type == 'd':
            relative_path = request.data.get('path')
            file_path = resolve_share_link_relative_path(share_obj.path, relative_path)
            if not file_path or not relative_path.strip('/'):
                return api_error(status.HTTP_400_BAD_REQUEST, 'Invalid file path.')
        else:
            return api_error(status.HTTP_400_BAD_REQUEST, 'Invalid share link type.')

        if not check_share_link_creator_permission(share_obj, file_path, operation='view'):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        resp_json = {
            'success': True,
            'repo_id': share_obj.repo_id,
            'share_path': share_obj.path,
            'share_type': share_obj.s_type,
            'file_path': file_path,
        }
        return Response(resp_json)


class InternalConvertSeadocImage(APIView):
    authentication_classes = ()
    throttle_classes = (UserRateThrottle,)

    @staticmethod
    def _origin(url):
        default_port = {'http': 80, 'https': 443}.get(url.scheme)
        return url.scheme, url.hostname, url.port if url.port is not None else default_port

    def _handle_outer_image(self, repo_id, doc_uuid, image_url, image_name):
        url = urlsplit(image_url)
        if (url.scheme not in ('http', 'https') or not url.hostname
                or url.username is not None or url.password is not None):
            raise ValueError('Invalid image URL.')

        port = url.port or (443 if url.scheme == 'https' else 80)
        addresses = socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError('Image host could not be resolved.')
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            ip = getattr(ip, 'ipv4_mapped', None) or ip
            if not ip.is_global:
                raise ValueError('Non-public image address is not allowed.')

        # Connect to the checked IP without resolving the host again.
        pool_class = urllib3.HTTPConnectionPool
        tls_options = {}
        if url.scheme == 'https':
            pool_class = urllib3.HTTPSConnectionPool
            tls_options = {'server_hostname': url.hostname, 'assert_hostname': url.hostname}
        target = urlunsplit(('', '', url.path or '/', url.query, ''))
        with pool_class(addresses[0][4][0], port=port, **tls_options) as pool:
            resp = pool.request('GET', target, headers={'Host': url.netloc},
                                redirect=False, retries=False,
                                timeout=urllib3.Timeout(connect=5, read=30))
            if resp.status != 200:
                raise ValueError('Failed to download image.')
            image_content = resp.data
        parent_path = gen_seadoc_image_parent_path(doc_uuid, repo_id, '')

        upload_link = get_seadoc_asset_upload_link(repo_id, parent_path, '')
        files = {'file': (f'{image_name}', BytesIO(image_content))}
        data = {'parent_dir': parent_path}
        requests.post(upload_link, files=files, data=data)
        
    def _handle_inner_image(self, repo_id, doc_uuid, image_path, image_name, username):
        md_match = re.fullmatch(r'/lib/([-a-f0-9]{36})/file/images/auto-upload/([^/]+)', image_path)
        seadoc_match = re.fullmatch(r'/api/v2.1/seadoc/download-image/([-a-f0-9]{36})/([^/]+)', image_path)
        if md_match:
            src_repo_id, filename = md_match.groups()
            src_dir = '/images/auto-upload'
        elif seadoc_match:
            src_doc_uuid, filename = seadoc_match.groups()
            src_uuid_map = FileUUIDMap.objects.get_fileuuidmap_by_uuid(src_doc_uuid)
            if not src_uuid_map or src_uuid_map.is_dir or not src_uuid_map.filename.lower().endswith('.sdoc'):
                return

            src_repo_id = src_uuid_map.repo_id
            src_doc_path = os.path.join(src_uuid_map.parent_path, src_uuid_map.filename)
            perm = seafile_api.check_permission_by_path(src_repo_id, src_doc_path, username)
            if not perm or not parse_repo_perm(perm).can_download:
                return
            src_dir = SDOC_IMAGES_DIR + src_doc_uuid
        else:
            return

        src_file_name = unquote(filename)
        src_file_path = get_asset_path(src_dir, src_file_name)
        if not src_file_path or get_file_type_and_ext(src_file_name)[0] != IMAGE:
            return
        perm = seafile_api.check_permission_by_path(src_repo_id, src_file_path, username)
        if not perm or not parse_repo_perm(perm).can_download:
            return
        if not seafile_api.get_file_id_by_path(src_repo_id, src_file_path):
            return

        dst_dir = gen_seadoc_image_parent_path(doc_uuid, repo_id, username)
        seafile_api.copy_file(
            src_repo_id, src_dir,
            json.dumps([src_file_name]),
            repo_id, dst_dir,
            json.dumps([image_name]),
            username, 0, synchronous=1
        )
        
    def post(self, request, doc_uuid):
        auth = request.headers.get('authorization', '').split()
        if len(auth) != 2 or auth[0].lower() != 'token':
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
        try:
            claims = jwt.decode(auth[1], SEADOC_PRIVATE_KEY, algorithms=['HS256'], options={'require': ['exp']})
        except jwt.InvalidTokenError:
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        username = claims.get('username')
        if (claims.get('is_internal') is not True or claims.get('purpose') != 'convert-seadoc-image'
                or claims.get('file_uuid') != doc_uuid or not isinstance(username, str) or not username.strip()):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        image_name_url_map = request.data.get('image_name_url_map')
        if not image_name_url_map:
            return Response({'success': True})
        if not isinstance(image_name_url_map, dict):
            return api_error(status.HTTP_400_BAD_REQUEST, 'Invalid image map.')

        uuid_map = FileUUIDMap.objects.get_fileuuidmap_by_uuid(doc_uuid)
        if not uuid_map or uuid_map.is_dir or not uuid_map.filename.lower().endswith('.sdoc'):
            error_msg = 'seadoc uuid %s not found.' % doc_uuid
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        repo_id = uuid_map.repo_id
        dst_path = os.path.join(uuid_map.parent_path, uuid_map.filename)
        perm = seafile_api.check_permission_by_path(repo_id, dst_path, username)
        if (not perm or not parse_repo_perm(perm).can_edit_on_web
                or seafile_api.get_repo_status(repo_id) == 1):
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        service_url = urlsplit(SERVICE_URL)
        service_path = service_url.path.rstrip('/')
        count = 0
        for image_name, image_url in image_name_url_map.items():
            try:
                if not is_valid_asset_filename(image_name) or not isinstance(image_url, str):
                    continue
                url = urlsplit(image_url)
                if self._origin(url) == self._origin(service_url):
                    if url.username is not None or url.password is not None or not url.path.startswith(service_path + '/'):
                        continue
                    self._handle_inner_image(repo_id, doc_uuid, url.path[len(service_path):], image_name, username)
                else:
                    self._handle_outer_image(repo_id, doc_uuid, image_url, image_name)
                count += 1
            except Exception as e:
                logger.error(e)
                continue
            if count >= SEADOC_IMAGE_CONVERT_LIMIT:
                break
            
        return Response({'success': True})
