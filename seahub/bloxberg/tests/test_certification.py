import hashlib
import importlib
import io
import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, TestCase, override_settings
from django.urls import clear_url_caches, include, path, resolve
from django.urls.exceptions import Resolver404
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from seaserv import seafile_api

from seahub.bloxberg.apis import BloxbergCertifyView, BloxbergMetadataJsonView, BloxbergPdfView, \
    CanCertifyView, RepoCertificatesView
from seahub.bloxberg.manager import MSG_TYPE_BLOXBERG, _snapshot_checksums, certificate_url
from seahub.bloxberg.mock_server import make_certificates, make_pdf, make_pdf_zip
from seahub.bloxberg.models import BloxbergCertificate
from seahub.bloxberg.settings import is_bloxberg_enabled
from seahub.bloxberg.views import bloxberg_cert_view
from seahub.notifications.management.commands import send_notices
from seahub.notifications.models import UserNotification

urlpatterns = [
    path('api/v2.1/bloxberg/', include('seahub.bloxberg.api_urls')),
    path('bloxberg/', include('seahub.bloxberg.urls')),
    path('', include('seahub.urls')),
]

OWNER = 'owner@example.com'
REPO_ID = 'b847df60-069c-4439-a749-58b7b0c55d5f'
COMMIT_ID = 'c' * 40
FILE_ID = 'f' * 40
FILE_PATH = '/notes.txt'
TX_ID = '0x' + 'a' * 64
CHECKSUM = 'b' * 64
NOTES = b'example file content'
API_PATH = '/api/v2.1/bloxberg/'


@override_settings(
    ROOT_URLCONF=__name__,
    ENABLE_BLOXBERG=True,
    BLOXBERG_SERVER='https://mock.example.com',
    BLOXBERG_API_KEY='test-api-key',
    BLOXBERG_PUBLIC_KEY='test-public-key',
    BLOXBERG_CA_BUNDLE='/test-ca.pem',
    BLOXBERG_SYNC_EXECUTION=True,
    BLOXBERG_REQUEST_RETRIES=1,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
)
class CertificationTests(TestCase):

    def setUp(self):
        self.owner = SimpleNamespace(id=1, username=OWNER, is_authenticated=True)
        self.repo = SimpleNamespace(id=REPO_ID, version=1, store_id=REPO_ID, encrypted=False,
                                    head_cmmt_id=COMMIT_ID, file_count=2, name='Research', desc='Example')
        self.storage = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(BLOXBERG_CERTS_STORAGE=self.storage))
        self.api = self.enterContext(patch('seahub.bloxberg.apis.seafile_api'))
        self.enterContext(patch('seahub.utils.repo.seafile_api', self.api))
        self.enterContext(patch('seahub.bloxberg.manager.seafile_api', self.api))
        self.enterContext(patch('seahub.bloxberg.views.seafile_api', self.api))
        self.api.get_repo.return_value = self.repo
        self.api.get_repo_owner.return_value = OWNER
        self.api.get_file_id_by_commit_and_path.return_value = FILE_ID

        self.permission = self.enterContext(patch('seahub.bloxberg.apis.check_folder_permission', return_value='r'))
        self.enterContext(patch('seahub.bloxberg.views.check_folder_permission', self.permission))
        self.email = self.enterContext(patch('seahub.bloxberg.manager.send_html_email'))
        self.enterContext(patch('django.http.response.signals.request_finished.send'))
        self.http_post = self.enterContext(patch('seahub.bloxberg.manager.requests.post', side_effect=self._mock_bloxberg))
        self.fs = self.enterContext(patch('seahub.bloxberg.manager.fs_mgr'))
        self.fs.load_seafile.return_value.get_stream.side_effect = lambda: io.BytesIO(NOTES)
        self.generated_pdf = make_pdf_zip

    def _mock_bloxberg(self, url, **kwargs):
        response = requests.Response()
        response.status_code = 200
        self.assertEqual(kwargs['headers'], {'accept': 'application/json', 'content-type': 'application/json',
                                             'api-key': 'test-api-key'})
        self.assertEqual(kwargs['verify'], '/test-ca.pem')
        if url.endswith('/createBloxbergCertificate'):
            self.assertFalse(kwargs['stream'])
            data = kwargs['json']
            self.assertEqual(data['publicKey'], 'test-public-key')
            self.assertEqual(data['cridType'], 'sha2-256')
            self.assertIs(data['enableIPFS'], False)
            metadata = json.loads(data['metadataJson'])
            self.assertEqual(metadata['email'], OWNER)
            self.assertEqual(metadata['repo_metadata']['repo_name'], self.repo.name)
            response._content = json.dumps(make_certificates(data)).encode('utf-8')
        else:
            self.assertTrue(url.endswith('/generatePDF'))
            self.assertTrue(kwargs['stream'])
            response._content = self.generated_pdf(kwargs['json'])
        response._content_consumed = True
        return response

    def _post(self, view=CanCertifyView, content_type='file', user=None, file_path=FILE_PATH):
        request = APIRequestFactory().post(API_PATH, {'repo_id': REPO_ID, 'type': content_type, 'path': file_path},
                                           format='json')
        request.cloud_mode = False
        force_authenticate(request, user=user or self.owner)
        return view.as_view()(request)

    def _get(self, view, data=None, **kwargs):
        request = APIRequestFactory().get(API_PATH, data=data)
        force_authenticate(request, user=self.owner)
        return view.as_view()(request, **kwargs)

    def _new_certificate(self, **kwargs):
        values = {'repo_id': REPO_ID, 'commit_id': COMMIT_ID, 'content_type': 'file', 'content_name': 'notes.txt',
                  'path': FILE_PATH, 'owner': OWNER}
        values.update(kwargs)
        return BloxbergCertificate.objects.add_certificate(**values)

    def _snapshot_fixture(self):
        commit = self.enterContext(patch('seahub.bloxberg.manager.commit_mgr'))
        commit.load_commit.return_value.root_id = 'root'
        file = SimpleNamespace(id=FILE_ID, name='notes.txt')
        subdir = SimpleNamespace(id='subdir', name='folder')
        self.fs.load_seafdir.side_effect = [
            SimpleNamespace(get_files_list=lambda: [file], get_subdirs_list=lambda: [subdir]),
            SimpleNamespace(get_files_list=lambda: [file], get_subdirs_list=lambda: []),
        ]
        return commit

    def test_can_certify_checks_ownership_type_and_current_file(self):
        self.assertEqual(self._post().data, {'status': 'success'})
        self.api.get_file_id_by_commit_and_path.assert_called_with(REPO_ID, COMMIT_ID, FILE_PATH)
        other = SimpleNamespace(id=2, username='other@example.com', is_authenticated=True)
        self.assertEqual(self._post(user=other).status_code, 403)
        self.assertEqual(self._post(content_type='child').status_code, 400)
        self.assertEqual(self._post(file_path='/tests/../notes.txt').status_code, 400)
        self.api.get_file_id_by_commit_and_path.return_value = None
        self.assertEqual(self._post().status_code, 404)
        self.api.get_repo.return_value = None
        self.assertEqual(self._post().status_code, 404)

    @override_settings(BLOXBERG_CERTS_LIMIT=2)
    def test_empty_library_and_file_count_limit(self):
        self.assertEqual(self._post(content_type='dir').status_code, 200)
        self.repo.file_count = 0
        self.assertEqual(self._post(content_type='dir').status_code, 400)
        self.repo.file_count = 3
        self.assertEqual(self._post(content_type='dir').status_code, 400)

    def test_completed_in_progress_and_expired_certificates(self):
        self._new_certificate(status='DONE')
        self.assertEqual(self._post().status_code, 400)
        self._new_certificate(content_type='child', status='FAILED')
        self.assertEqual(self._post().status_code, 400)
        BloxbergCertificate.objects.all().delete()
        pending = self._new_certificate(created=timezone.now() - timedelta(minutes=59))
        self.assertEqual(self._post().status_code, 400)
        pending.created -= timedelta(minutes=2)
        pending.save(update_fields=['created'])
        self.assertEqual(self._post().status_code, 200)
        pending.refresh_from_db()
        self.assertEqual((pending.status, pending.error_msg), ('FAILED', 'timeout(lazy update)'))

    @override_settings(BLOXBERG_SERVER='')
    def test_missing_server(self):
        self.assertEqual(self._post(BloxbergCertifyView).status_code, 503)
        self.assertFalse(BloxbergCertificate.objects.exists())

    def test_encrypted_library_is_rejected(self):
        self.repo.encrypted = True
        self.assertEqual(self._post().status_code, 400)
        self.assertEqual(self._post(BloxbergCertifyView).status_code, 400)

    def test_single_file_certification_with_standalone_pdf(self):
        self.generated_pdf = lambda certificates: make_pdf(certificates[0])
        response = self._post(BloxbergCertifyView)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data, {'obj_id': response.data['obj_id'], 'status': 'IN_PROGRESS',
                                         'repo_id': REPO_ID, 'path': FILE_PATH, 'type': 'file'})
        certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(certificate.status, 'DONE')
        self.assertEqual(certificate.checksum, hashlib.sha256(NOTES).hexdigest())
        self.assertTrue((self.storage / certificate.pdf).read_bytes().startswith(b'%PDF-'))
        self.assertEqual(json.loads(certificate.md_json)['crid'], certificate.checksum)
        self.assertEqual(self._post(BloxbergCertifyView).status_code, 400)
        self.assertEqual(self.http_post.call_count, 2)
        self._assert_notices(['started', 'done'], certificate)

    @override_settings(BLOXBERG_REQUEST_RETRIES=2)
    def test_transient_service_failure_is_retried(self):
        def request(url, **kwargs):
            if self.http_post.call_count == 1:
                raise requests.ConnectionError()
            return self._mock_bloxberg(url, **kwargs)

        self.http_post.side_effect = request
        response = self._post(BloxbergCertifyView)
        certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(certificate.status, 'DONE')
        self.assertEqual(self.http_post.call_count, 3)

    def test_library_snapshot_and_duplicate_contents(self):
        commit = self._snapshot_fixture()
        response = self._post(BloxbergCertifyView, content_type='dir')
        self.assertEqual(response.status_code, 202)
        snapshot = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(snapshot.status, 'DONE')
        commit.load_commit.assert_called_once_with(REPO_ID, self.repo.version, COMMIT_ID)
        self.fs.load_seafile.assert_called_once_with(REPO_ID, self.repo.version, FILE_ID)
        children = BloxbergCertificate.objects.get_children_certificates(snapshot.transaction_id, REPO_ID)
        checksum = hashlib.sha256(NOTES).hexdigest()
        self.assertCountEqual(children.values_list('path', 'checksum', 'status'),
                              [(FILE_PATH, checksum, 'DONE'), ('/folder/notes.txt', checksum, 'DONE')])
        self.assertEqual(len(self.http_post.call_args_list[0].kwargs['json']['crid']), 1)
        chosen = BloxbergCertificate.objects.get_certificate_for_view(snapshot.transaction_id, checksum, FILE_PATH)
        self.assertEqual(chosen.path, FILE_PATH)
        self._assert_notices(['started', 'done'], snapshot)

    def _assert_notices(self, expected_statuses, certificate):
        notices = UserNotification.objects.filter(to_user=OWNER, msg_type=MSG_TYPE_BLOXBERG).order_by('id')
        details = [json.loads(notice.detail) for notice in notices]
        self.assertEqual([detail['status'] for detail in details], expected_statuses)
        self.assertEqual(details[-1]['repo_id'], REPO_ID)
        self.assertEqual(details[-1]['content_type'], certificate.content_type)
        self.assertEqual(details[-1]['cert_url'], certificate_url(certificate) if certificate.status == 'DONE' else '')
        self.assertEqual(self.email.call_count, len(expected_statuses))

    def test_archive_traversal_fails_snapshot_without_children_or_artifacts(self):
        def unsafe_archive(certificates):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, 'w') as archive:
                archive.writestr('valid.pdf', make_pdf(certificates[0]))
                archive.writestr('../escape.pdf', make_pdf(certificates[0]))
            return buffer.getvalue()

        self._snapshot_fixture()
        self.generated_pdf = unsafe_archive
        response = self._post(BloxbergCertifyView, content_type='dir')
        snapshot = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(snapshot.status, 'FAILED')
        self.assertIn('invalid path', snapshot.error_msg)
        self.assertFalse(BloxbergCertificate.objects.filter(content_type='child').exists())
        self.assertEqual(list(self.storage.iterdir()), [])
        self._assert_notices(['started', 'failed'], snapshot)

    def test_list_excludes_children_and_checks_read_permission(self):
        self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM, pdf='certificate.pdf')
        self._new_certificate(content_type='child', status='DONE')
        result = self._get(RepoCertificatesView, repo_id=REPO_ID)
        self.assertEqual(result.status_code, 200)
        certificate, = result.data['certificates']
        self.assertEqual(certificate['owner'], OWNER)
        self.assertEqual(certificate['content_name'], 'notes.txt')
        self.assertEqual(certificate['status'], 'DONE')
        self.assertIn('p=%2Fnotes.txt', certificate['pdf_url'])
        self.assertTrue(certificate['explorer_url'].endswith('/tx/' + TX_ID))
        self.permission.return_value = None
        self.assertEqual(self._get(RepoCertificatesView, repo_id=REPO_ID).status_code, 403)
        self.api.get_repo.return_value = None
        self.assertEqual(self._get(RepoCertificatesView, repo_id=REPO_ID).status_code, 404)

    def test_pdf_download_rejects_unsafe_path_and_requires_permission(self):
        certificate = self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM,
                                            pdf='certificate.pdf')
        (self.storage / certificate.pdf).write_bytes(b'%PDF-1.4')
        kwargs = {'transaction_id': TX_ID, 'checksum': CHECKSUM}
        inline = self._get(BloxbergPdfView, **kwargs)
        try:
            self.assertEqual(inline['Content-Type'], 'application/pdf')
            self.assertEqual(inline['Content-Disposition'], 'inline; filename="notes.txt.pdf"')
            self.assertEqual(b''.join(inline.streaming_content), b'%PDF-1.4')
        finally:
            inline.close()
        download = self._get(BloxbergPdfView, {'dl': '1', 'p': FILE_PATH}, **kwargs)
        try:
            self.assertTrue(download['Content-Disposition'].startswith('attachment;'))
        finally:
            download.close()
        self.permission.return_value = None
        self.assertEqual(self._get(BloxbergPdfView, **kwargs).status_code, 403)
        self.permission.return_value = 'r'
        self.assertEqual(self._get(BloxbergPdfView, {'p': '/other'}, **kwargs).status_code, 404)
        with TemporaryDirectory() as outside:
            outside_pdf = Path(outside) / 'outside.pdf'
            outside_pdf.write_bytes(b'%PDF-1.4')
            (self.storage / 'link.pdf').symlink_to(outside_pdf)
            for path in ('link.pdf', '../certificate.pdf', str(outside_pdf), 'missing.pdf'):
                with self.subTest(path=path):
                    certificate.pdf = path
                    certificate.save(update_fields=['pdf'])
                    self.assertEqual(self._get(BloxbergPdfView, **kwargs).status_code, 404)

    def test_metadata_normalizes_context_and_checks_permissions(self):
        self._new_certificate(content_type='child', status='DONE', checksum=CHECKSUM, transaction_id=TX_ID,
                              md_json=json.dumps({'context': ['example'], 'crid': CHECKSUM}))
        kwargs = {'transaction_id': TX_ID, 'checksum': CHECKSUM}
        response = self._get(BloxbergMetadataJsonView, {'p': FILE_PATH}, **kwargs)
        self.assertEqual(response['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(json.loads(response.content), {'@context': ['example'], 'crid': CHECKSUM})
        verifier_response = self._get(BloxbergMetadataJsonView, {'p': FILE_PATH + '?format=json'}, **kwargs)
        self.assertEqual(verifier_response.status_code, 200)
        self.permission.return_value = None
        self.assertEqual(self._get(BloxbergMetadataJsonView, **kwargs).status_code, 403)

    def test_certificate_pages_for_snapshot_file_and_child(self):
        self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        self._new_certificate(content_type='child', path='/folder/notes.txt', status='DONE',
                              transaction_id=TX_ID, checksum=CHECKSUM)
        self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM)
        snapshots = {
            '': ('bloxberg/repo_snapshot.html', {'/folder/notes.txt': CHECKSUM}),
            FILE_PATH: ('bloxberg/cert_page.html', FILE_PATH),
            '/folder/notes.txt': ('bloxberg/cert_page.html', '/folder/notes.txt'),
        }
        with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
            for certificate_path, (template, expected) in snapshots.items():
                request = RequestFactory().get('/cert/', {'p': certificate_path})
                request.user = self.owner
                response = bloxberg_cert_view(request, TX_ID, CHECKSUM if certificate_path else '')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(render.call_args.args[1], template)
                context = render.call_args.args[2]
                if certificate_path:
                    self.assertEqual(context['path'], expected)
                    self.assertIn('p=', context['pdf_url'])
                    self.assertIn(FILE_ID, context['history_file_url'])
                else:
                    self.assertEqual(json.loads(context['checksums']), expected)
                get_template(template)
        request = RequestFactory().get('/cert/')
        request.user = self.owner
        with self.assertRaises(Http404):
            bloxberg_cert_view(request, '0x' + 'd' * 64)
        self.permission.return_value = None
        with patch('seahub.bloxberg.views.render_error', return_value=HttpResponse()):
            self.assertEqual(bloxberg_cert_view(request, TX_ID).status_code, 403)

    def test_locked_encrypted_snapshot_uses_decrypt_form(self):
        self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        self.repo.encrypted = True
        self.repo.enc_version = 1
        self.api.is_password_set.return_value = False
        request = RequestFactory().get('/cert/')
        request.user = self.owner
        with patch('seahub.bloxberg.views.render') as render:
            bloxberg_cert_view(request, TX_ID)
            self.assertEqual(render.call_args.args[1:], ('decrypt_repo_form.html', {'repo': self.repo, 'next': '/cert/'}))


class DisabledFeatureTests(TestCase):

    def test_core_url_mount_is_conditional(self):
        import seahub.urls
        try:
            with override_settings(ENABLE_BLOXBERG=False):
                importlib.reload(seahub.urls)
                clear_url_caches()
                self.assertFalse(is_bloxberg_enabled())
                for url in (API_PATH + 'can-certify/', '/bloxberg/cert/' + TX_ID + '/'):
                    with self.assertRaises(Resolver404):
                        resolve(url, urlconf='seahub.urls')
            with override_settings(ENABLE_BLOXBERG=True):
                importlib.reload(seahub.urls)
                clear_url_caches()
                self.assertEqual(resolve(API_PATH + 'can-certify/', urlconf='seahub.urls').url_name,
                                 'bloxberg_can_certify')
                self.assertEqual(resolve('/bloxberg/cert/' + TX_ID + '/' + CHECKSUM + '/',
                                         urlconf='seahub.urls').url_name, 'bloxberg_certificate')
        finally:
            importlib.reload(seahub.urls)
            clear_url_caches()

    @override_settings(ENABLE_BLOXBERG=False)
    def test_digest_skips_bloxberg_notices_even_when_feature_is_disabled(self):
        notice = SimpleNamespace(msg_type=MSG_TYPE_BLOXBERG, to_user=OWNER,
                                 timestamp=datetime.now() + timedelta(seconds=1), detail='invalid JSON')
        command = send_notices.Command()
        with patch.object(command, 'get_user_intervals_and_notices', return_value=[(OWNER, 0, [notice], [], None)]), \
                patch.object(command, 'get_user_language', return_value='en'), \
                patch.object(send_notices.User.objects, 'get', return_value=Mock(is_active=True)), \
                patch.object(send_notices.Profile.objects, 'get_contact_email_by_user', return_value=OWNER), \
                patch.object(send_notices, 'send_html_email') as mail:
            command.do_action()
        mail.assert_not_called()


class SnapshotStorageTests(TestCase):

    def test_hashes_file_and_library_contents_from_real_seafile_objects(self):
        repo_id = seafile_api.create_repo('Bloxberg research', 'Test library', OWNER)
        self.addCleanup(seafile_api.remove_repo, repo_id)
        seafile_api.mkdir_with_parents(repo_id, '/', 'folder', OWNER)
        with TemporaryDirectory() as directory:
            contents = b'Bloxberg' * 10000
            upload = Path(directory) / 'upload'
            upload.write_bytes(contents)
            seafile_api.post_file(repo_id, str(upload), '/folder', 'research.txt', OWNER)
        repo = seafile_api.get_repo(repo_id)
        seafile_api.post_empty_file(repo_id, '/', 'later.txt', OWNER)

        path = '/folder/research.txt'
        certificate = BloxbergCertificate(repo_id=repo_id, commit_id=repo.head_cmmt_id,
                                          content_type='file', path=path)
        expected = {path: hashlib.sha256(contents).hexdigest()}
        self.assertEqual(_snapshot_checksums(certificate, repo), expected)
        certificate.content_type = 'dir'
        certificate.path = '/'
        self.assertEqual(_snapshot_checksums(certificate, repo), expected)
