import json
import posixpath

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from seaserv import seafile_api

from seahub.auth.decorators import login_required
from seahub.options.models import CryptoOptionNotSetError, UserOptions
from seahub.utils import render_error
from seahub.utils.repo import parse_repo_perm
from seahub.views import check_folder_permission

from .apis import can_read_certificate_path, certificate_folder_permission
from .manager import explorer_url
from .models import BloxbergCertificate
from .settings import is_bloxberg_enabled


@login_required
def bloxberg_cert_view(request, obj_id):
    if not is_bloxberg_enabled():
        raise Http404
    certificate = BloxbergCertificate.objects.get_by_obj_id(obj_id)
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
        return render(request, 'bloxberg/repo_snapshot.html', {
            'cert_obj_id': certificate.obj_id,
            'repo': repo,
            'current_commit': commit,
            'commit_id': commit.id if commit else certificate.commit_id,
            'commit_ctime': commit.props.ctime if commit else int(certificate.created.timestamp()),
            'commit_desc': (commit.props.desc or '') if commit else '',
            'commit_creator': (commit.props.creator_name or '') if commit else certificate.owner,
            'transaction_id': certificate.transaction_id,
            'explorer_url': explorer_url(certificate.transaction_id),
        })

    history_file_url = ''
    folder = posixpath.dirname(certificate.path) or '/'
    perm = certificate_folder_permission(request, repo.id, folder)
    if perm is not None and parse_repo_perm(perm).can_download is True and \
            seafile_api.get_file_id_by_commit_and_path(repo.id, certificate.commit_id, certificate.path):
        history_file_url = reverse('bloxberg_file', args=[certificate.obj_id])
    metadata = json.loads(certificate.md)
    return render(request, 'bloxberg/cert_page.html', {
        'cert_obj_id': certificate.obj_id,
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
        'pdf_url': reverse('bloxberg_pdf', args=[certificate.obj_id]),
        'metadata_url': reverse('bloxberg_metadata', args=[certificate.obj_id]),
        'history_file_url': history_file_url,
        'explorer_url': explorer_url(certificate.transaction_id),
    })
