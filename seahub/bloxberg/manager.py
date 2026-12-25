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
from datetime import timedelta
from pathlib import Path, PurePosixPath, PureWindowsPath

import requests
from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import F, Q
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
    get_bloxberg_certs_storage, get_bloxberg_explorer_url, get_bloxberg_lease_seconds, get_bloxberg_max_attempts, \
    get_bloxberg_public_key, get_bloxberg_server, is_bloxberg_enabled

logger = logging.getLogger(__name__)

MSG_TYPE_BLOXBERG = 'bloxberg_msg'
CHUNK_SIZE = 64 * 1024
SNAPSHOT_CHECKSUMS_KEY = '_snapshot_checksums'


class CertificationError(Exception):
    pass


class RetryableCertificationError(CertificationError):
    pass


class UnknownSubmissionError(CertificationError):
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


def _snapshot_checksums(certificate, repo, enforce_limit=True):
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
            if enforce_limit and len(checksums) >= limit:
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
            raise CertificationError(_('The Bloxberg server could not complete the request.'))
    raise RetryableCertificationError(_('The Bloxberg server could not complete the request.'))


def request_create_certificate(checksums, user_email, metadata):
    payload = {
        'publicKey': get_bloxberg_public_key(),
        'crid': checksums,
        'cridType': 'sha2-256',
        'enableIPFS': False,
        'metadataJson': json.dumps({'email': user_email, 'repo_metadata': metadata}),
    }
    headers = {
        'accept': 'application/json',
        'content-type': 'application/json',
        'api-key': get_bloxberg_api_key(),
    }
    url = get_bloxberg_server() + '/createBloxbergCertificate'
    try:
        response = requests.post(
            url, headers=headers, json=payload, stream=False,
            verify=get_bloxberg_ca_bundle(), timeout=(5, 300), allow_redirects=False,
        )
    except requests.ConnectTimeout as error:
        logger.warning('Bloxberg createBloxbergCertificate connection timed out before submission: %s', error)
        raise RetryableCertificationError(_('Could not connect to the Bloxberg server.')) from error
    except requests.RequestException as error:
        logger.warning('Bloxberg createBloxbergCertificate outcome unknown: %s', error)
        raise UnknownSubmissionError(
            _('The Bloxberg certification submission outcome is unknown and requires verification.')
        ) from error

    with response:
        if response.status_code == 200:
            try:
                certificates = response.json()
            except ValueError as error:
                raise UnknownSubmissionError(
                    _('The Bloxberg server returned an unreadable certification response; verification required.')
                ) from error
            if not isinstance(certificates, list) or not certificates:
                raise UnknownSubmissionError(
                    _('The Bloxberg server returned an invalid certification response; verification required.')
                )
            return certificates
        status_code = response.status_code
        logger.warning('Bloxberg createBloxbergCertificate returned HTTP %s', status_code)
        if status_code == 429:
            raise RetryableCertificationError(_('The Bloxberg server rate-limited the request.'))
        if status_code < 500:
            raise CertificationError(_('The Bloxberg server rejected the certification request.'))
        raise UnknownSubmissionError(
            _('The Bloxberg server returned an error after submission; verification required.')
        )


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
    return reverse(view_name, args=[certificate.obj_id]) if certificate.obj_id else ''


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


def _task_state(certificate):
    # A worker that lost its lease cannot overwrite a newer claim.
    return BloxbergCertificate.objects.filter(
        pk=certificate.pk, status=certificate.status,
        lease_until=certificate.lease_until, attempts=certificate.attempts,
    )


def _update_claimed_task(certificate, **fields):
    now = timezone.now()
    fields['lease_until'] = now + timedelta(seconds=get_bloxberg_lease_seconds())
    if _task_state(certificate).update(updated=now, **fields) != 1:
        return False
    for field, value in fields.items():
        setattr(certificate, field, value)
    return True


def _store_certificates(certificate, metadata, checksums, pdfs, storage):
    stored_pdfs = {}
    clean_md = json.dumps(metadata)
    try:
        with transaction.atomic():
            if not _task_state(certificate).select_for_update().first():
                return False
            for pdf, _ in pdfs.values():
                if pdf not in stored_pdfs:
                    filename = '%s-%s-%s' % (certificate.obj_id, certificate.attempts, pdf.name)
                    pdf.replace(storage / filename)
                    stored_pdfs[pdf] = filename

            certificate.status = 'DONE'
            certificate.lease_until = None
            certificate.error_msg = None
            certificate.md = clean_md
            if certificate.content_type == 'file':
                pdf, certificate.md_json = pdfs[certificate.checksum]
                certificate.pdf = stored_pdfs[pdf]
            else:
                children = []
                for path, checksum in checksums.items():
                    pdf, md_json = pdfs[checksum]
                    children.append(BloxbergCertificate(
                        repo_id=certificate.repo_id, commit_id=certificate.commit_id, path=path,
                        transaction_id=certificate.transaction_id, content_type='child', content_name=posixpath.basename(path),
                        owner=certificate.owner, created=certificate.created, checksum=checksum,
                        md=clean_md, md_json=md_json, pdf=stored_pdfs[pdf], status='DONE',
                    ))
                BloxbergCertificate.objects.bulk_create(children)
            certificate.save(update_fields=['status', 'lease_until', 'error_msg', 'md', 'md_json', 'pdf', 'updated'])
    except Exception:
        for filename in stored_pdfs.values():
            try:
                (storage / filename).unlink()
            except OSError:
                logger.exception('Could not remove a failed Bloxberg certificate PDF')
        raise
    return True


def _fail_certification(certificate, metadata, message):
    # Never downgrade a task that already has an on-chain receipt to FAILED, which would allow resubmission.
    terminal_status = 'PDF_FAILED' if (certificate.status == 'CERTIFIED' or certificate.transaction_id) else 'FAILED'
    if _task_state(certificate).update(
        status=terminal_status, error_msg=message, lease_until=None, updated=timezone.now(),
    ):
        send_failure_notification(certificate, metadata)


def _mark_needs_verification(certificate, metadata, message):
    if _task_state(certificate).update(
        status='NEEDS_VERIFICATION', error_msg=message, lease_until=None, updated=timezone.now(),
    ):
        _send_notification(certificate, metadata, 'failed', message)


def claim_certification_task(obj_id=None):
    pending = BloxbergCertificate.objects.filter(
        status__in=('IN_PROGRESS', 'SUBMITTING', 'CERTIFIED')
    ).exclude(content_type='child')
    if obj_id is not None:
        pending = pending.filter(pk=obj_id)
    max_attempts = get_bloxberg_max_attempts()
    while True:
        now = timezone.now()
        candidate = pending.filter(Q(lease_until__isnull=True) | Q(lease_until__lt=now)).order_by('obj_id').first()
        if not candidate:
            return None
        if candidate.status == 'SUBMITTING':
            # A worker crashed after sending an un-reconcilable on-chain request; do not auto-resubmit.
            _mark_needs_verification(
                candidate,
                json.loads(candidate.md or '{}'),
                _('Certification worker was interrupted while awaiting Bloxberg response; manual verification required.'),
            )
            continue
        if candidate.attempts >= max_attempts:
            _fail_certification(candidate, json.loads(candidate.md or '{}'), 'Exceeded maximum certification retry attempts.')
            continue
        lease_until = now + timedelta(seconds=get_bloxberg_lease_seconds())
        if _task_state(candidate).update(lease_until=lease_until, attempts=F('attempts') + 1, updated=now) == 1:
            candidate.attempts += 1
            candidate.lease_until = lease_until
            return candidate


def _certify(certificate):
    metadata = {}
    try:
        repo = seafile_api.get_repo(certificate.repo_id)
        if not repo:
            raise CertificationError(_('Library not found.'))
        if certificate.status == 'IN_PROGRESS':
            metadata = build_repo_metadata(certificate.repo_id)
            if certificate.attempts == 1:
                send_start_notification(certificate, metadata)
            checksums = _snapshot_checksums(certificate, repo)
        else:
            metadata = json.loads(certificate.md or '{}')
            saved_checksums = metadata.pop(SNAPSHOT_CHECKSUMS_KEY, None)
            if certificate.content_type == 'file' and certificate.checksum:
                checksums = {certificate.path: certificate.checksum}
            elif certificate.content_type == 'dir' and isinstance(saved_checksums, dict) and saved_checksums:
                checksums = saved_checksums
            else:
                checksums = _snapshot_checksums(certificate, repo, enforce_limit=False)
        unique_checksums = set(checksums.values())
        if not _update_claimed_task(certificate):
            return
        if certificate.status == 'IN_PROGRESS':
            # Persist SUBMITTING before calling the non-idempotent on-chain endpoint.
            if not _update_claimed_task(certificate, status='SUBMITTING', md=json.dumps(metadata)):
                return
            try:
                certificates = request_create_certificate(
                    list(dict.fromkeys(checksums.values())), certificate.owner, metadata,
                )
            except RetryableCertificationError:
                _update_claimed_task(certificate, status='IN_PROGRESS')
                raise
            try:
                transaction_id = decode_transaction_id(certificates).lower()
            except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
                raise UnknownSubmissionError(
                    _('The Bloxberg server returned an invalid transaction ID; verification required.')
                ) from error
            if not re.fullmatch(TRANSACTION_ID_PATTERN, transaction_id):
                raise UnknownSubmissionError(_('The Bloxberg server returned an invalid transaction ID; verification required.'))
            for item in certificates:
                try:
                    item_tx_id = decode_transaction_id(item).lower()
                except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
                    raise UnknownSubmissionError(
                        _('The Bloxberg server returned inconsistent certificate data; verification required.')
                    ) from error
                if not isinstance(item, dict) or not isinstance(item.get('crid'), str) or \
                        not re.fullmatch(CHECKSUM_PATTERN, item['crid']) or item_tx_id != transaction_id:
                    raise UnknownSubmissionError(_('The Bloxberg server returned inconsistent certificate data; verification required.'))
            if {item['crid'].lower() for item in certificates} != unique_checksums:
                raise UnknownSubmissionError(_('The Bloxberg server returned inconsistent certificate data; verification required.'))
            # Save the on-chain receipt (and snapshot manifest for dir) before requesting PDFs.
            persisted_md = {**metadata, SNAPSHOT_CHECKSUMS_KEY: checksums} if certificate.content_type == 'dir' else metadata
            if not _update_claimed_task(
                certificate, status='CERTIFIED', transaction_id=transaction_id,
                md=json.dumps(persisted_md), md_json=json.dumps(certificates),
                checksum=checksums[certificate.path] if certificate.content_type == 'file' else '',
            ):
                return
        else:
            certificates = json.loads(certificate.md_json)

        storage = Path(get_bloxberg_certs_storage()).resolve()
        storage.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=storage) as directory:
            directory = Path(directory)
            _download_pdfs(certificates, directory)
            pdfs = scan_certificates(directory, certificate.transaction_id, unique_checksums)
            if _store_certificates(certificate, metadata, checksums, pdfs, storage):
                send_success_notification(certificate, metadata)
    except UnknownSubmissionError as error:
        logger.warning('Bloxberg certification %s requires manual verification: %s', certificate.obj_id, error)
        _mark_needs_verification(certificate, metadata, str(error))
    except RetryableCertificationError as error:
        logger.warning('Bloxberg certification %s will be retried: %s', certificate.obj_id, error)
    except CertificationError as error:
        logger.exception('Bloxberg certification %s failed', certificate.obj_id)
        _fail_certification(certificate, metadata, str(error))
    except Exception:
        logger.exception('Bloxberg certification %s will be retried after its lease expires', certificate.obj_id)


def process_pending_certifications(target_obj_id=None, max_tasks=None):
    processed = 0
    while is_bloxberg_enabled() and (max_tasks is None or processed < max_tasks):
        certificate = None
        if target_obj_id is not None:
            certificate = claim_certification_task(target_obj_id)
            target_obj_id = None
        if certificate is None:
            certificate = claim_certification_task()
        if certificate is None:
            break
        _certify(certificate)
        processed += 1
    return processed


def start_certification_task(obj_id, repo=None):
    if getattr(settings, 'BLOXBERG_SYNC_EXECUTION', False):
        process_pending_certifications(target_obj_id=obj_id, max_tasks=1)
        return

    language = translation.get_language()

    def run():
        close_old_connections()
        try:
            with translation.override(language):
                process_pending_certifications(target_obj_id=obj_id)
        finally:
            close_old_connections()

    try:
        threading.Thread(target=run, daemon=True).start()
    except RuntimeError:
        logger.exception('Could not start Bloxberg certification %s', obj_id)
