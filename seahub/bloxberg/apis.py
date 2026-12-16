import hashlib
import json
import os
import posixpath
import re
from collections.abc import Mapping
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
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
from seahub.utils import normalize_file_path
from seahub.utils.repo import get_repo_owner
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


def _check_latest_certificate(repo, path):
    certificate = BloxbergCertificate.objects.get_latest_snapshot_certificate(repo.id, repo.head_cmmt_id, path)
    if not certificate or certificate.status == 'FAILED':
        return None
    if certificate.status == 'IN_PROGRESS' and timezone.now() - certificate.created > timedelta(seconds=3600):
        updated = BloxbergCertificate.objects.filter(pk=certificate.pk, status='IN_PROGRESS').update(
            status='FAILED', error_msg='timeout(lazy update)',
        )
        if updated:
            return None
        certificate.refresh_from_db(fields=['status'])
        if certificate.status == 'FAILED':
            return None
    if certificate.status == 'DONE':
        return api_error(status.HTTP_400_BAD_REQUEST, _('This version has already been certified.'))
    return api_error(status.HTTP_400_BAD_REQUEST, _('Certification is already in progress.'))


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
        error = _check_latest_certificate(repo, path)
        if error is not None:
            return error
        return Response({'status': 'success'})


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
            error = _check_latest_certificate(repo, path)
            if error is not None:
                return error
            name = repo.name if content_type == 'dir' else posixpath.basename(path)
            certificate = BloxbergCertificate.objects.add_certificate(
                repo.id, repo.head_cmmt_id, path, content_type, name, request.user.username,
            )
        finally:
            cache.delete(lock_key)

        start_certification_task(certificate.obj_id, repo)
        return Response({
            'obj_id': certificate.obj_id,
            'status': 'IN_PROGRESS',
            'repo_id': repo.id,
            'path': path,
            'type': content_type,
        }, status=status.HTTP_202_ACCEPTED)


class RepoCertificatesView(BloxbergAPIView):

    def get(self, request, repo_id):
        if not seafile_api.get_repo(repo_id):
            return api_error(status.HTTP_404_NOT_FOUND, _('Library not found.'))
        if check_folder_permission(request, repo_id, '/') is None:
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))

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
                'cert_url': certificate_url(certificate) if done else '',
                'pdf_url': certificate_url(certificate, 'bloxberg_pdf') if done and certificate.pdf else '',
                'explorer_url': explorer_url(certificate.transaction_id),
            })
        return Response({'certificates': certificates})


def can_read_certificate_path(request, certificate):
    folder = posixpath.dirname(certificate.path)
    return folder in ('', '/') or check_folder_permission(request, certificate.repo_id, folder) is not None


def _get_artifact_certificate(request, transaction_id, checksum):
    raw_path = request.query_params.get('p', '')
    if '?format=json' in raw_path:
        raw_path = raw_path.split('?format=json', 1)[0]
    certificate = BloxbergCertificate.objects.get_certificate_for_view(
        transaction_id, checksum, raw_path,
    )
    if not certificate or certificate.status != 'DONE' or not seafile_api.get_repo(certificate.repo_id):
        raise Http404
    return certificate


class BloxbergPdfView(BloxbergAPIView):

    def get(self, request, transaction_id, checksum):
        certificate = _get_artifact_certificate(request, transaction_id, checksum)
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

    def get(self, request, transaction_id, checksum):
        certificate = _get_artifact_certificate(request, transaction_id, checksum)
        if check_folder_permission(request, certificate.repo_id, '/') is None or not can_read_certificate_path(request, certificate):
            return api_error(status.HTTP_403_FORBIDDEN, _('Permission denied.'))
        if not certificate.md_json:
            raise Http404

        metadata = json.loads(certificate.md_json)
        if 'context' in metadata and '@context' not in metadata:
            metadata['@context'] = metadata.pop('context')
        return HttpResponse(json.dumps(metadata), content_type='application/json; charset=utf-8')
