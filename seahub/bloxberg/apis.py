import hashlib
import json
import os
import posixpath
import re
import stat
from collections.abc import Mapping

from django.core.cache import cache
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from seaserv import seafile_api

from seahub.api2.authentication import TokenAuthentication
from seahub.api2.throttling import UserRateThrottle
from seahub.api2.utils import api_error
from seahub.base.templatetags.seahub_tags import email2nickname
from seahub.utils import gen_file_get_url, normalize_dir_path, normalize_file_path
from seahub.utils.repo import get_repo_owner, parse_repo_perm
from seahub.views import check_folder_permission

from .manager import certificate_url, explorer_url, start_certification_task
from .models import BloxbergCertificate
from .settings import get_bloxberg_certs_limit, get_bloxberg_certs_storage, get_bloxberg_server, is_bloxberg_enabled

REPO_ID_PATTERN = r'[-0-9a-f]{36}'


def _certification_target(request):
    if not isinstance(request.data, Mapping):
        return api_error(status.HTTP_400_BAD_REQUEST, _('Invalid certification request.'))
    repo_id = request.data.get('repo_id')
    content_type = request.data.get('type')
    if not isinstance(repo_id, str) or not re.fullmatch(REPO_ID_PATTERN, repo_id):
        return api_error(status.HTTP_400_BAD_REQUEST, _('Invalid library ID.'))
    if content_type not in ('file', 'dir'):
        return api_error(status.HTTP_400_BAD_REQUEST, _('Invalid certification type.'))

    repo = seafile_api.get_repo(repo_id)
    if not repo:
        return api_error(status.HTTP_404_NOT_FOUND, _('Library not found.'))
    if get_repo_owner(request, repo_id) != request.user.username:
        return api_error(status.HTTP_403_FORBIDDEN, _('Only the library owner can certify content.'))
    if repo.encrypted:
        return api_error(status.HTTP_400_BAD_REQUEST, _('Encrypted libraries cannot be certified.'))

    if content_type == 'dir':
        if repo.file_count == 0:
            return api_error(status.HTTP_400_BAD_REQUEST, _('The library is empty.'))
        if repo.file_count > get_bloxberg_certs_limit():
            return api_error(status.HTTP_400_BAD_REQUEST, _('The library exceeds the certification file limit.'))
        return repo, content_type, '/'

    path = request.data.get('path')
    if not isinstance(path, str) or '\x00' in path or {'.', '..'}.intersection(path.split('/')):
        return api_error(status.HTTP_400_BAD_REQUEST, _('Invalid file path.'))
    path = normalize_file_path(path)
    if not path or not seafile_api.get_file_id_by_commit_and_path(repo.id, repo.head_cmmt_id, path):
        return api_error(status.HTTP_404_NOT_FOUND, _('File not found.'))
    return repo, content_type, path


def _has_pdf_receipt(certificate):
    return bool(certificate and certificate.transaction_id and certificate.md_json)


def _check_latest_certificate(repo, path):
    certificate = BloxbergCertificate.objects.get_latest_snapshot_certificate(repo.id, repo.head_cmmt_id, path)
    if not certificate:
        return None, None
    if certificate.status == 'FAILED' and not certificate.transaction_id:
        return certificate, None
    if certificate.status == 'PDF_FAILED':
        if _has_pdf_receipt(certificate):
            return certificate, None
        return certificate, api_error(
            status.HTTP_400_BAD_REQUEST,
            _('Certification receipt is incomplete and requires verification.'),
        )
    if certificate.status == 'FAILED':
        return certificate, api_error(
            status.HTTP_400_BAD_REQUEST,
            _('Certification already has a blockchain receipt and cannot be resubmitted.'),
        )
    if certificate.status == 'DONE':
        return certificate, api_error(status.HTTP_400_BAD_REQUEST, _('This version has already been certified.'))
    if certificate.status == 'CERTIFIED':
        return certificate, api_error(status.HTTP_400_BAD_REQUEST, _('Certification is awaiting PDF generation.'))
    if certificate.status == 'NEEDS_VERIFICATION':
        return certificate, api_error(
            status.HTTP_400_BAD_REQUEST,
            _('Previous certification submission outcome is unknown and requires verification.'),
        )
    return certificate, api_error(status.HTTP_400_BAD_REQUEST, _('Certification is already in progress.'))


class BloxbergAPIView(APIView):
    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (UserRateThrottle,)

    def initial(self, request, *args, **kwargs):
        if not is_bloxberg_enabled():
            raise Http404
        super().initial(request, *args, **kwargs)


class CanCertifyView(BloxbergAPIView):

    def post(self, request):
        target = _certification_target(request)
        if isinstance(target, Response):
            return target
        repo, _, path = target
        _, error = _check_latest_certificate(repo, path)
        if error is not None:
            return error
        return Response({'status': 'success'})


def _requeue_pdf_generation(certificate):
    return BloxbergCertificate.objects.filter(
        pk=certificate.pk, status='PDF_FAILED',
    ).update(
        status='CERTIFIED', attempts=0, lease_until=None, error_msg=None,
        updated=timezone.now(),
    ) == 1


@method_decorator(transaction.non_atomic_requests, name='dispatch')
class BloxbergCertifyView(BloxbergAPIView):

    def post(self, request):
        target = _certification_target(request)
        if isinstance(target, Response):
            return target
        repo, content_type, path = target
        if not get_bloxberg_server():
            return api_error(status.HTTP_503_SERVICE_UNAVAILABLE, _('The Bloxberg server is not configured.'))

        target_hash = hashlib.sha256(path.encode('utf-8')).hexdigest()
        lock_key = 'bloxberg-certify:%s:%s:%s' % (repo.id, repo.head_cmmt_id, target_hash)
        if not cache.add(lock_key, True, timeout=30):
            return api_error(status.HTTP_400_BAD_REQUEST, _('Certification is already in progress.'))
        try:
            latest, error = _check_latest_certificate(repo, path)
            if error is not None:
                return error
            if latest and latest.status == 'PDF_FAILED' and _has_pdf_receipt(latest):
                # Reuse the persisted on-chain receipt and only retry PDF generation.
                if not _requeue_pdf_generation(latest):
                    return api_error(status.HTTP_400_BAD_REQUEST, _('Certification is already in progress.'))
                certificate = latest
                response_status = 'CERTIFIED'
            else:
                name = repo.name if content_type == 'dir' else posixpath.basename(path)
                certificate = BloxbergCertificate.objects.add_certificate(
                    repo.id, repo.head_cmmt_id, path, content_type, name, request.user.username,
                )
                response_status = 'IN_PROGRESS'
        finally:
            cache.delete(lock_key)

        start_certification_task(certificate.obj_id)
        return Response({
            'obj_id': certificate.obj_id,
            'status': response_status,
            'repo_id': repo.id,
            'path': path,
            'type': content_type,
        }, status=status.HTTP_202_ACCEPTED)


@method_decorator(transaction.non_atomic_requests, name='dispatch')
class BloxbergRetryPdfView(BloxbergAPIView):

    def post(self, request, obj_id):
        certificate = BloxbergCertificate.objects.get_by_obj_id(obj_id)
        if not certificate or certificate.content_type not in ('file', 'dir'):
            return api_error(status.HTTP_404_NOT_FOUND, _('Certificate not found.'))
        repo = seafile_api.get_repo(certificate.repo_id)
        if not repo:
            return api_error(status.HTTP_404_NOT_FOUND, _('Library not found.'))
        if get_repo_owner(request, certificate.repo_id) != request.user.username:
            return api_error(status.HTTP_403_FORBIDDEN, _('Only the library owner can retry PDF generation.'))
        if not get_bloxberg_server():
            return api_error(status.HTTP_503_SERVICE_UNAVAILABLE, _('The Bloxberg server is not configured.'))
        if certificate.status != 'PDF_FAILED':
            return api_error(status.HTTP_400_BAD_REQUEST, _('Only failed PDF certifications can be retried.'))
        if not _has_pdf_receipt(certificate):
            return api_error(
                status.HTTP_400_BAD_REQUEST,
                _('Certification receipt is incomplete and requires verification.'),
            )
        # Re-queue using the persisted on-chain receipt regardless of the current library HEAD.
        if not _requeue_pdf_generation(certificate):
            return api_error(status.HTTP_400_BAD_REQUEST, _('Certification is already in progress.'))

        start_certification_task(certificate.obj_id)
        return Response({
            'obj_id': certificate.obj_id,
            'status': 'CERTIFIED',
            'repo_id': certificate.repo_id,
            'path': certificate.path,
            'type': certificate.content_type,
        }, status=status.HTTP_202_ACCEPTED)


class RepoCertificatesView(BloxbergAPIView):

    def get(self, request, repo_id):
        if not seafile_api.get_repo(repo_id):
            return api_error(status.HTTP_404_NOT_FOUND, _('Library not found.'))
        if check_folder_permission(request, repo_id, '/') is None:
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))

        is_owner = get_repo_owner(request, repo_id) == request.user.username
        certificates = []
        for certificate in BloxbergCertificate.objects.get_repo_certificates(repo_id):
            if not can_read_certificate_path(request, certificate):
                continue
            done = certificate.status == 'DONE'
            certificates.append({
                'obj_id': certificate.obj_id,
                'transaction_id': certificate.transaction_id,
                'content_type': certificate.content_type,
                'content_name': certificate.content_name,
                'repo_id': certificate.repo_id,
                'commit_id': certificate.commit_id,
                'path': certificate.path,
                'checksum': certificate.checksum,
                'owner': certificate.owner,
                'owner_name': email2nickname(certificate.owner),
                'created': certificate.created.isoformat(),
                'status': certificate.status,
                'error_msg': certificate.error_msg,
                'can_retry_pdf': is_owner and certificate.status == 'PDF_FAILED' and _has_pdf_receipt(certificate),
                'cert_url': certificate_url(certificate) if done else '',
                'pdf_url': certificate_url(certificate, 'bloxberg_pdf') if done and certificate.pdf else '',
                'explorer_url': explorer_url(certificate.transaction_id),
            })
        return Response({'certificates': certificates})


def certificate_folder_permission(request, repo_id, path):
    root_perm = check_folder_permission(request, repo_id, '/')
    if root_perm is None:
        return None
    # Deleted or moved folders fail path lookup in seafile-server even for the library owner.
    if get_repo_owner(request, repo_id) == request.user.username:
        return root_perm
    return check_folder_permission(request, repo_id, path)


def can_read_certificate_path(request, certificate):
    folder = posixpath.dirname(certificate.path) or '/'
    return certificate_folder_permission(request, certificate.repo_id, folder) is not None


def _get_completed_certificate(obj_id, content_types):
    certificate = BloxbergCertificate.objects.get_by_obj_id(obj_id)
    if not certificate or certificate.status != 'DONE' or certificate.content_type not in content_types:
        raise Http404
    repo = seafile_api.get_repo(certificate.repo_id)
    if not repo:
        raise Http404
    return certificate, repo


class BloxbergSnapshotDirView(BloxbergAPIView):

    def get(self, request, obj_id):
        certificate, repo = _get_completed_certificate(obj_id, ('dir',))
        path = request.query_params.get('path', '/')
        if not isinstance(path, str) or '\x00' in path or {'.', '..'}.intersection(path.split('/')):
            return api_error(status.HTTP_400_BAD_REQUEST, _('Invalid directory path.'))
        path = normalize_dir_path(normalize_file_path(path))
        root_perm = check_folder_permission(request, repo.id, '/')
        if root_perm is None:
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        is_owner = get_repo_owner(request, repo.id) == request.user.username
        dir_perm = root_perm if is_owner else check_folder_permission(request, repo.id, path)
        if dir_perm is None:
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        if repo.encrypted and not seafile_api.is_password_set(repo.id, request.user.username):
            return api_error(status.HTTP_403_FORBIDDEN, _('Library password is not set.'))

        children = BloxbergCertificate.objects.get_children_certificates(certificate.transaction_id, repo.id)
        children_by_path = {child.path: child for child in children.filter(status='DONE')}
        if not seafile_api.get_commit(repo.id, repo.version, certificate.commit_id):
            return Response({'dirent_list': _build_snapshot_dir_from_children(
                request, repo.id, path, children_by_path, is_owner
            )})
        dir_id = seafile_api.get_dir_id_by_commit_and_path(repo.id, certificate.commit_id, path)
        if not dir_id:
            raise Http404
        entries = seafile_api.list_dir_by_dir_id(repo.id, dir_id)
        if entries is None:
            return Response({'dirent_list': _build_snapshot_dir_from_children(
                request, repo.id, path, children_by_path, is_owner
            )})
        can_download = parse_repo_perm(dir_perm).can_download is True
        dirent_list = []
        for entry in entries:
            entry_path = posixpath.join(path, entry.obj_name)
            if stat.S_ISDIR(entry.mode):
                if is_owner or check_folder_permission(request, repo.id, entry_path) is not None:
                    dirent_list.append({'type': 'dir', 'name': entry.obj_name, 'path': entry_path})
                continue
            child = children_by_path.get(entry_path)
            dirent_list.append({
                'type': 'file',
                'name': entry.obj_name,
                'path': entry_path,
                'size': entry.size,
                'cert_obj_id': child.obj_id if child else None,
                'cert_url': certificate_url(child) if child else '',
                'pdf_url': certificate_url(child, 'bloxberg_pdf') if child and child.pdf else '',
                'file_url': certificate_url(child, 'bloxberg_file') if child and can_download else '',
            })
        return Response({'dirent_list': dirent_list})


def _build_snapshot_dir_from_children(request, repo_id, path, children_by_path, is_owner):
    # Reconstruct the certified directory listing from persisted child records when the historical commit is unavailable.
    dirs = {}
    files = []
    for raw_path, child in children_by_path.items():
        child_path = normalize_file_path(raw_path)
        if not child_path.startswith(path):
            continue
        rel = child_path[len(path):]
        if not rel:
            continue
        if '/' in rel:
            dir_name = rel.split('/', 1)[0]
            dirs[dir_name] = posixpath.join(path, dir_name)
        else:
            files.append((rel, child_path, child))
    if not dirs and not files and path != '/':
        raise Http404

    dirent_list = []
    for dir_name in sorted(dirs):
        entry_path = dirs[dir_name]
        if is_owner or check_folder_permission(request, repo_id, entry_path) is not None:
            dirent_list.append({'type': 'dir', 'name': dir_name, 'path': entry_path})
    for file_name, child_path, child in sorted(files, key=lambda item: item[0]):
        dirent_list.append({
            'type': 'file',
            'name': file_name,
            'path': child_path,
            'size': None,
            'cert_obj_id': child.obj_id,
            'cert_url': certificate_url(child),
            'pdf_url': certificate_url(child, 'bloxberg_pdf') if child.pdf else '',
            'file_url': '',
        })
    return dirent_list


class BloxbergFileDownloadView(BloxbergAPIView):

    def get(self, request, obj_id):
        certificate, repo = _get_completed_certificate(obj_id, ('file', 'child'))
        folder = posixpath.dirname(certificate.path) or '/'
        perm = certificate_folder_permission(request, repo.id, folder)
        if perm is None or parse_repo_perm(perm).can_download is not True:
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        username = request.user.username
        if repo.encrypted and not seafile_api.is_password_set(repo.id, username):
            return api_error(status.HTTP_403_FORBIDDEN, _('Library password is not set.'))

        if not seafile_api.get_commit(repo.id, repo.version, certificate.commit_id):
            raise Http404
        file_id = seafile_api.get_file_id_by_commit_and_path(repo.id, certificate.commit_id, certificate.path)
        if not file_id:
            raise Http404
        token = seafile_api.get_fileserver_access_token(repo.id, file_id, 'download', username)
        if not token:
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, _('Failed to get a download token.'))
        return HttpResponseRedirect(gen_file_get_url(token, certificate.content_name))


class BloxbergPdfView(BloxbergAPIView):

    def get(self, request, obj_id):
        certificate, _repo = _get_completed_certificate(obj_id, ('file', 'child'))
        if check_folder_permission(request, certificate.repo_id, '/') is None or not can_read_certificate_path(request, certificate):
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        if not certificate.pdf:
            raise Http404

        storage = os.path.realpath(get_bloxberg_certs_storage())
        pdf_name = os.path.basename(certificate.pdf)
        pdf_path = os.path.realpath(os.path.join(storage, pdf_name))
        if not pdf_name or pdf_name != certificate.pdf or pdf_path == storage or os.path.commonpath([storage, pdf_path]) != storage:
            raise Http404
        try:
            pdf = open(pdf_path, 'rb')
        except OSError as error:
            raise Http404 from error
        return FileResponse(pdf, content_type='application/pdf',
                            as_attachment=request.query_params.get('dl') == '1',
                            filename=certificate.content_name + '.pdf')


class BloxbergMetadataJsonView(BloxbergAPIView):

    def get(self, request, obj_id):
        certificate, _repo = _get_completed_certificate(obj_id, ('file', 'child'))
        if check_folder_permission(request, certificate.repo_id, '/') is None or not can_read_certificate_path(request, certificate):
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        if not certificate.md_json:
            raise Http404

        metadata = json.loads(certificate.md_json)
        if 'context' in metadata and '@context' not in metadata:
            metadata['@context'] = metadata.pop('context')
        return HttpResponse(json.dumps(metadata), content_type='application/json; charset=utf-8')
