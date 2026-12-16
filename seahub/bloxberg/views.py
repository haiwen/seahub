import json
from urllib.parse import urlencode

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from seaserv import seafile_api

from seahub.auth.decorators import login_required
from seahub.options.models import CryptoOptionNotSetError, UserOptions
from seahub.utils import render_error
from seahub.views import check_folder_permission

from .apis import can_read_certificate_path
from .manager import certificate_url, explorer_url
from .models import BloxbergCertificate
from .settings import is_bloxberg_enabled


@login_required
def bloxberg_cert_view(request, transaction_id, checksum=''):
    if not is_bloxberg_enabled():
        raise Http404
    certificate = BloxbergCertificate.objects.get_certificate_for_view(
        transaction_id, checksum, request.GET.get('p', ''),
    )
    if not certificate or certificate.status != 'DONE':
        raise Http404

    repo = seafile_api.get_repo(certificate.repo_id)
    if not repo:
        raise Http404
    if check_folder_permission(request, repo.id, '/') is None or not can_read_certificate_path(request, certificate):
        response = render_error(request, _('Permission denied'))
        response.status_code = 403
        return response

    username = request.user.username
    if repo.encrypted:
        try:
            server_crypto = UserOptions.objects.is_server_crypto(username)
        except CryptoOptionNotSetError:
            server_crypto = False
        if (repo.enc_version == 1 or (repo.enc_version == 2 and server_crypto)) and not seafile_api.is_password_set(repo.id, username):
            return render(request, 'decrypt_repo_form.html', {'repo': repo, 'next': request.get_full_path()})

    if certificate.content_type == 'dir':
        commit = seafile_api.get_commit(repo.id, repo.version, certificate.commit_id)
        if not commit:
            raise Http404
        checksums = {
            child.path: child.checksum
            for child in BloxbergCertificate.objects.get_children_certificates(certificate.transaction_id, repo.id)
            if child.status == 'DONE' and can_read_certificate_path(request, child)
        }
        return render(request, 'bloxberg/repo_snapshot.html', {
            'repo': repo,
            'current_commit': commit,
            'checksums': json.dumps(checksums),
            'transaction_id': certificate.transaction_id,
            'explorer_url': explorer_url(certificate.transaction_id),
        })

    history_file_url = ''
    file_id = seafile_api.get_file_id_by_commit_and_path(repo.id, certificate.commit_id, certificate.path)
    if file_id:
        history_file_url = reverse('download_file', args=[repo.id, file_id]) + '?' + urlencode({'p': certificate.path})
    metadata = json.loads(certificate.md)
    return render(request, 'bloxberg/cert_page.html', {
        'repo_id': repo.id,
        'repo_name': metadata.get('repo_name', repo.name),
        'repo_desc': metadata.get('repo_desc', repo.desc),
        'content_name': certificate.content_name,
        'authors': '; '.join(metadata.get('authors', [])),
        'year': metadata.get('year', ''),
        'created': certificate.created.isoformat(),
        'checksum': certificate.checksum,
        'transaction_id': certificate.transaction_id,
        'path': certificate.path,
        'pdf_url': certificate_url(certificate, 'bloxberg_pdf'),
        'metadata_url': reverse('bloxberg_metadata', args=[certificate.transaction_id, certificate.checksum]),
        'history_file_url': history_file_url,
        'explorer_url': explorer_url(certificate.transaction_id),
    })
