import hashlib
import json
import logging
import os
import posixpath
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.db import close_old_connections, transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from seafobj import commit_mgr, fs_mgr
from seaserv import seafile_api

from seahub.base.templatetags.seahub_tags import email2contact_email, email2nickname
from seahub.notifications.models import UserNotification
from seahub.utils import get_site_scheme_and_netloc, send_html_email

from .models import BloxbergCertificate
from .protocol import CHECKSUM_PATTERN, TRANSACTION_ID_PATTERN, decode_transaction_id, extract_pdf_attachments
from .settings import get_bloxberg_api_key, get_bloxberg_ca_bundle, get_bloxberg_certs_limit, \
    get_bloxberg_certs_storage, get_bloxberg_explorer_url, get_bloxberg_public_key, get_bloxberg_server

logger = logging.getLogger(__name__)

MSG_TYPE_BLOXBERG = 'bloxberg_msg'
CHUNK_SIZE = 64 * 1024


class CertificationError(Exception):
    pass


def build_repo_metadata(repo_id):
    repo = seafile_api.get_repo(repo_id)
    if not repo:
        raise CertificationError(_('Library not found.'))
    owner = seafile_api.get_repo_owner(repo_id) or seafile_api.get_org_repo_owner(repo_id)
    owner_name = email2nickname(owner)
    return {
        'repo_name': repo.name,
        'repo_desc': repo.desc or '',
        'owner': owner or '',
        'owner_name': owner_name,
        'authors': [owner_name] if owner_name else [],
        'year': timezone.now().year,
    }


def hash_file(file):
    digest = hashlib.sha256()
    stream = file.get_stream()
    for data in iter(lambda: stream.read(CHUNK_SIZE), b''):
        digest.update(data)
    return digest.hexdigest()


def _snapshot_checksums(certificate, repo):
    if certificate.content_type == 'file':
        file_id = seafile_api.get_file_id_by_commit_and_path(repo.id, certificate.commit_id, certificate.path)
        if not file_id:
            raise CertificationError(_('File not found in the selected snapshot.'))
        return {certificate.path: hash_file(fs_mgr.load_seafile(repo.store_id, repo.version, file_id))}

    commit = commit_mgr.load_commit(repo.id, repo.version, certificate.commit_id)
    directories = [('/', commit.root_id)]
    hashes = {}
    checksums = {}
    limit = get_bloxberg_certs_limit()
    while directories:
        path, dir_id = directories.pop()
        directory = fs_mgr.load_seafdir(repo.store_id, repo.version, dir_id)
        for entry in directory.get_files_list():
            if len(checksums) >= limit:
                raise CertificationError(_('The library exceeds the certification file limit.'))
            if entry.id not in hashes:
                hashes[entry.id] = hash_file(fs_mgr.load_seafile(repo.store_id, repo.version, entry.id))
            checksums[posixpath.join(path, entry.name)] = hashes[entry.id]
        directories.extend((posixpath.join(path, entry.name), entry.id) for entry in directory.get_subdirs_list())
    if not checksums:
        raise CertificationError(_('The library is empty.'))
    return checksums


def _post(endpoint, payload, stream=False):
    headers = {
        'accept': 'application/json',
        'content-type': 'application/json',
        'api-key': get_bloxberg_api_key(),
    }
    url = get_bloxberg_server() + '/' + endpoint
    attempts = max(1, int(getattr(settings, 'BLOXBERG_REQUEST_RETRIES', 3)))
    for attempt in range(attempts):
        try:
            response = requests.post(url, headers=headers, json=payload, stream=stream,
                                     verify=get_bloxberg_ca_bundle(), timeout=(5, 300), allow_redirects=False)
        except requests.RequestException:
            logger.warning('Bloxberg %s request failed on attempt %s', endpoint, attempt + 1)
            continue
        if response.status_code == 200:
            return response

        status_code = response.status_code
        response.close()
        logger.warning('Bloxberg %s returned HTTP %s on attempt %s', endpoint, status_code, attempt + 1)
        if status_code < 500 and status_code != 429:
            break
    raise CertificationError(_('The Bloxberg server could not complete the request.'))


def request_create_certificate(checksums, user_email, metadata):
    payload = {
        'publicKey': get_bloxberg_public_key(),
        'crid': checksums,
        'cridType': 'sha2-256',
        'enableIPFS': False,
        'metadataJson': json.dumps({'email': user_email, 'repo_metadata': metadata}),
    }
    with _post('createBloxbergCertificate', payload) as response:
        certificates = response.json()
    if not isinstance(certificates, list) or not certificates:
        raise CertificationError(_('The Bloxberg server returned an invalid certificate.'))
    return certificates


def request_generate_pdf(certificates):
    return _post('generatePDF', certificates, stream=True)


def _download_pdfs(certificates, directory):
    with request_generate_pdf(certificates) as response, tempfile.TemporaryFile() as file:
        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
            file.write(chunk)
        file.seek(0)
        magic = file.read(5)
        file.seek(0)
        if magic == b'%PDF-':
            with (directory / '0.pdf').open('wb') as pdf:
                shutil.copyfileobj(file, pdf)
        elif magic.startswith(b'PK\x03\x04'):
            with zipfile.ZipFile(file) as archive:
                for index, entry in enumerate(archive.infolist()):
                    name = PurePosixPath(entry.filename)
                    if name.is_absolute() or '..' in name.parts or '\\' in entry.filename or PureWindowsPath(entry.filename).drive:
                        raise CertificationError(_('The certificate archive contains an invalid path.'))
                    if entry.is_dir() or name.suffix.lower() != '.pdf':
                        continue
                    with archive.open(entry) as contents, (directory / ('%s.pdf' % index)).open('wb') as pdf:
                        shutil.copyfileobj(contents, pdf)
        else:
            raise CertificationError(_('The Bloxberg server did not return a PDF or ZIP archive.'))


def scan_certificates(directory, transaction_id, checksums):
    results = {}
    for pdf in directory.glob('*.pdf'):
        with pdf.open('rb') as file:
            if file.read(5) != b'%PDF-':
                raise CertificationError(_('The certificate archive contains an invalid PDF.'))
        for attachment in extract_pdf_attachments(pdf).values():
            try:
                metadata = json.loads(attachment)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(metadata, dict) or not isinstance(metadata.get('crid'), str):
                continue
            checksum = metadata['crid'].lower()
            if checksum in checksums and decode_transaction_id(metadata).lower() == transaction_id:
                results[checksum] = (pdf, json.dumps(metadata))
    if results.keys() != checksums:
        raise CertificationError(_('The Bloxberg server did not return all requested PDF certificates.'))
    return results


def certificate_url(certificate, view_name='bloxberg_certificate'):
    if not certificate.transaction_id:
        return ''
    if certificate.content_type == 'dir':
        return reverse(view_name, args=[certificate.transaction_id])
    if not certificate.checksum:
        return ''
    url = reverse(view_name, args=[certificate.transaction_id, certificate.checksum])
    return url + '?' + urlencode({'p': certificate.path})


def explorer_url(transaction_id):
    base_url = get_bloxberg_explorer_url()
    return base_url + '/tx/' + transaction_id if base_url and transaction_id else ''


def _send_notification(certificate, metadata, status, message):
    try:
        detail = {
            'status': status,
            'content_type': certificate.content_type,
            'repo_id': certificate.repo_id,
            'repo_name': metadata.get('repo_name', certificate.content_name),
            'path': certificate.path,
            'file_name': certificate.content_name,
            'transaction_id': certificate.transaction_id,
            'checksum': certificate.checksum,
            'cert_url': certificate_url(certificate) if status == 'done' else '',
            'author_name': metadata.get('owner_name', ''),
            'message': message,
        }
        UserNotification.objects._add_user_notification(certificate.owner, MSG_TYPE_BLOXBERG, json.dumps(detail))
    except Exception:
        logger.exception('Could not create a Bloxberg notification for certificate %s', certificate.obj_id)
        return
    try:
        contact_email = email2contact_email(certificate.owner)
        if contact_email:
            context = {**detail, 'site_origin': get_site_scheme_and_netloc()}
            send_html_email(message, 'bloxberg/email_notice.html', context, None, [contact_email])
    except Exception:
        logger.exception('Could not send the Bloxberg email for certificate %s', certificate.obj_id)


def send_start_notification(certificate, metadata):
    _send_notification(certificate, metadata, 'started', _('Blockchain certification started'))


def send_success_notification(certificate, metadata):
    _send_notification(certificate, metadata, 'done', _('Blockchain certification completed'))


def send_failure_notification(certificate, metadata):
    _send_notification(certificate, metadata, 'failed', _('Blockchain certification failed'))


def _store_certificates(certificate, metadata, transaction_id, checksums, pdfs, storage):
    stored_pdfs = {}
    try:
        with transaction.atomic():
            current = BloxbergCertificate.objects.select_for_update().get(pk=certificate.pk)
            if current.status != 'IN_PROGRESS':
                return False
            for pdf, _ in pdfs.values():
                if pdf not in stored_pdfs:
                    filename = '%s-%s' % (certificate.obj_id, pdf.name)
                    pdf.replace(storage / filename)
                    stored_pdfs[pdf] = filename

            certificate.transaction_id = transaction_id
            certificate.md = json.dumps(metadata)
            certificate.status = 'DONE'
            if certificate.content_type == 'file':
                certificate.checksum = checksums[certificate.path]
                pdf, certificate.md_json = pdfs[certificate.checksum]
                certificate.pdf = stored_pdfs[pdf]
            else:
                children = []
                for path, checksum in checksums.items():
                    pdf, md_json = pdfs[checksum]
                    children.append(BloxbergCertificate(
                        repo_id=certificate.repo_id, commit_id=certificate.commit_id, path=path,
                        transaction_id=transaction_id, content_type='child', content_name=posixpath.basename(path),
                        owner=certificate.owner, created=certificate.created, checksum=checksum,
                        md=certificate.md, md_json=md_json, pdf=stored_pdfs[pdf], status='DONE',
                    ))
                BloxbergCertificate.objects.bulk_create(children)
            certificate.save(update_fields=['transaction_id', 'md', 'status', 'checksum', 'md_json', 'pdf'])
    except Exception:
        for filename in stored_pdfs.values():
            try:
                (storage / filename).unlink()
            except OSError:
                logger.exception('Could not remove a failed Bloxberg certificate PDF')
        raise
    return True


def _fail_certification(obj_id, metadata, error):
    try:
        message = str(error) if isinstance(error, CertificationError) else _('Blockchain certification could not be completed.')
        updated = BloxbergCertificate.objects.filter(pk=obj_id, status='IN_PROGRESS').update(
            status='FAILED', error_msg=message,
        )
        if updated:
            send_failure_notification(BloxbergCertificate.objects.get(pk=obj_id), metadata)
    except Exception:
        logger.exception('Could not mark Bloxberg certificate %s as failed', obj_id)


def _certify(obj_id, repo):
    metadata = {'repo_name': repo.name}
    try:
        certificate = BloxbergCertificate.objects.get(pk=obj_id, status='IN_PROGRESS')
        metadata = build_repo_metadata(certificate.repo_id)
        send_start_notification(certificate, metadata)

        checksums = _snapshot_checksums(certificate, repo)
        unique_checksums = set(checksums.values())
        certificates = request_create_certificate(list(dict.fromkeys(checksums.values())), certificate.owner, metadata)
        transaction_id = decode_transaction_id(certificates).lower()
        if not re.fullmatch(TRANSACTION_ID_PATTERN, transaction_id):
            raise CertificationError(_('The Bloxberg server returned an invalid transaction ID.'))
        for item in certificates:
            if not re.fullmatch(CHECKSUM_PATTERN, item['crid']) or decode_transaction_id(item).lower() != transaction_id:
                raise CertificationError(_('The Bloxberg server returned inconsistent certificate data.'))
        if {item['crid'].lower() for item in certificates} != unique_checksums:
            raise CertificationError(_('The Bloxberg server returned inconsistent certificate data.'))

        storage = Path(get_bloxberg_certs_storage()).resolve()
        storage.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=storage) as directory:
            directory = Path(directory)
            _download_pdfs(certificates, directory)
            pdfs = scan_certificates(directory, transaction_id, unique_checksums)
            if _store_certificates(certificate, metadata, transaction_id, checksums, pdfs, storage):
                send_success_notification(certificate, metadata)
    except Exception as error:
        logger.exception('Bloxberg certification %s failed', obj_id)
        _fail_certification(obj_id, metadata, error)


def start_certification_task(obj_id, repo):
    if getattr(settings, 'BLOXBERG_SYNC_EXECUTION', False):
        _certify(obj_id, repo)
        return

    language = translation.get_language()

    def run():
        try:
            with translation.override(language):
                _certify(obj_id, repo)
        finally:
            close_old_connections()

    try:
        threading.Thread(target=run, daemon=True).start()
    except RuntimeError as error:
        logger.exception('Could not start Bloxberg certification %s', obj_id)
        _fail_certification(obj_id, {'repo_name': repo.name}, error)
