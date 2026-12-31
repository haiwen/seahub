import hashlib
import importlib
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from django.core.management import call_command
from django.http import Http404, HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, TestCase, override_settings
from django.urls import clear_url_caches, include, path, resolve, reverse
from django.urls.exceptions import Resolver404
from django.utils import timezone
from pysearpc import SearpcError
from rest_framework.test import APIRequestFactory, force_authenticate
from seaserv import seafile_api

from seahub.bloxberg.apis import BloxbergCertifyView, BloxbergFileDownloadView, BloxbergMetadataJsonView, \
    BloxbergPdfView, BloxbergSnapshotDirView, CanCertifyView, RepoCertificatesView
from seahub.bloxberg.manager import MSG_TYPE_BLOXBERG, _snapshot_checksums, certificate_url
from seahub.bloxberg.mock_server import make_certificates, make_pdf, make_pdf_zip
from seahub.bloxberg.models import BloxbergCertificate
from seahub.bloxberg.settings import is_bloxberg_enabled
from seahub.bloxberg.views import bloxberg_cert_view
from seahub.notifications.management.commands import send_notices
from seahub.notifications.models import UserNotification
from seahub.utils import gen_file_get_url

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
        self.member = SimpleNamespace(id=2, username='member@example.com', is_authenticated=True)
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

    def _get(self, view, data=None, user=None, **kwargs):
        request = APIRequestFactory().get(API_PATH, data=data)
        request.cloud_mode = False
        force_authenticate(request, user=user or self.owner)
        return view.as_view()(request, **kwargs)

    def _open(self, url, user=None, method='get'):
        factory = APIRequestFactory()
        request = getattr(factory, method)(url)
        request.cloud_mode = False
        request.user = user or self.owner
        force_authenticate(request, user=request.user)
        match = resolve(request.path)
        return match.func(request, **match.kwargs)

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

    def test_can_certify_is_read_only_before_worker_recovery(self):
        self._new_certificate(status='DONE')
        self.assertEqual(self._post().status_code, 400)
        self._new_certificate(content_type='child', status='FAILED')
        self.assertEqual(self._post().status_code, 400)
        BloxbergCertificate.objects.all().delete()
        pending = self._new_certificate(
            created=timezone.now() - timedelta(hours=2),
            lease_until=timezone.now() - timedelta(seconds=1),
        )
        self.assertEqual(self._post().status_code, 400)
        pending.refresh_from_db()
        self.assertEqual((pending.status, pending.error_msg), ('IN_PROGRESS', None))
        self.assertEqual(self._post(BloxbergCertifyView).status_code, 400)

        call_command('process_bloxberg_certifications', once=True)

        pending.refresh_from_db()
        self.assertEqual((pending.status, pending.attempts, pending.lease_until), ('DONE', 1, None))
        self.assertEqual(BloxbergCertificate.objects.count(), 1)
        self.assertEqual(self.http_post.call_count, 2)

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
    def test_transient_pdf_failure_is_retried(self):
        def request(url, **kwargs):
            if url.endswith('/generatePDF') and self.http_post.call_count == 2:
                raise requests.ConnectionError()
            return self._mock_bloxberg(url, **kwargs)

        self.http_post.side_effect = request
        response = self._post(BloxbergCertifyView)
        certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(certificate.status, 'DONE')
        self.assertEqual(self.http_post.call_count, 3)

    @override_settings(BLOXBERG_REQUEST_RETRIES=2)
    def test_create_certificate_connect_timeout_and_429_are_retryable_by_worker(self):
        def rate_limited_response():
            response = requests.Response()
            response.status_code = 429
            response._content = b'rate limited'
            response._content_consumed = True
            return response

        for case, failure in (
            ('connect_timeout', lambda: (_ for _ in ()).throw(requests.ConnectTimeout('timed out'))),
            ('http_429', rate_limited_response),
        ):
            with self.subTest(case=case):
                BloxbergCertificate.objects.all().delete()
                UserNotification.objects.all().delete()
                self.http_post.reset_mock()

                def request(url, **kwargs):
                    if url.endswith('/createBloxbergCertificate') and self.http_post.call_count == 1:
                        return failure()
                    return self._mock_bloxberg(url, **kwargs)

                self.http_post.side_effect = request
                response = self._post(BloxbergCertifyView)
                certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
                self.assertEqual(certificate.status, 'IN_PROGRESS')
                self.assertEqual(self.http_post.call_count, 1)

                BloxbergCertificate.objects.filter(pk=certificate.pk).update(
                    lease_until=timezone.now() - timedelta(seconds=1),
                )
                call_command('process_bloxberg_certifications', once=True)

                certificate.refresh_from_db()
                self.assertEqual((certificate.status, certificate.attempts, certificate.lease_until), ('DONE', 2, None))
                self.assertEqual(self.http_post.call_count, 3)

    @override_settings(BLOXBERG_REQUEST_RETRIES=3)
    def test_create_certificate_unknown_outcome_marks_needs_verification_without_retrying(self):
        def gateway_timeout_response():
            response = requests.Response()
            response.status_code = 504
            response._content = b'gateway timeout'
            response._content_consumed = True
            return response

        for case, failure in (
            ('read_timeout', lambda: (_ for _ in ()).throw(requests.ReadTimeout('read timed out'))),
            ('http_504', gateway_timeout_response),
        ):
            with self.subTest(case=case):
                BloxbergCertificate.objects.all().delete()
                UserNotification.objects.all().delete()
                self.email.reset_mock()
                self.http_post.reset_mock()
                self.http_post.side_effect = lambda url, **kwargs: failure()

                response = self._post(BloxbergCertifyView)
                certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
                self.assertEqual(self.http_post.call_count, 1)
                self.assertEqual((certificate.status, certificate.lease_until), ('NEEDS_VERIFICATION', None))
                self.assertEqual(self._post().status_code, 400)
                self.assertEqual(self._post(BloxbergCertifyView).status_code, 400)

                call_command('process_bloxberg_certifications', once=True)
                self.assertEqual(self.http_post.call_count, 1)
                self._assert_notices(['started', 'failed'], certificate)

    def test_worker_marks_expired_submitting_task_needs_verification_without_retrying(self):
        certificate = self._new_certificate(
            status='SUBMITTING',
            attempts=1,
            lease_until=timezone.now() - timedelta(seconds=1),
            md=json.dumps({'repo_name': self.repo.name, 'owner_name': OWNER}),
        )

        call_command('process_bloxberg_certifications', once=True)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.lease_until), ('NEEDS_VERIFICATION', None))
        self.assertEqual(self.http_post.call_count, 0)
        self.assertEqual(self._post().status_code, 400)
        self._assert_notices(['failed'], certificate)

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
        self.assertEqual(snapshot.status, 'PDF_FAILED')
        self.assertTrue(snapshot.transaction_id)
        self.assertIn('invalid path', snapshot.error_msg)
        self.assertFalse(BloxbergCertificate.objects.filter(content_type='child').exists())
        self.assertEqual(list(self.storage.iterdir()), [])
        self._assert_notices(['started', 'failed'], snapshot)

    def test_list_excludes_children_and_checks_read_permission(self):
        expected = self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM, pdf='certificate.pdf')
        self._new_certificate(content_type='child', status='DONE')
        result = self._get(RepoCertificatesView, repo_id=REPO_ID)
        self.assertEqual(result.status_code, 200)
        certificate, = result.data['certificates']
        self.assertEqual(certificate['owner'], OWNER)
        self.assertEqual(certificate['content_name'], 'notes.txt')
        self.assertEqual(certificate['status'], 'DONE')
        self.assertEqual(certificate['cert_url'], reverse('bloxberg_certificate', args=[expected.obj_id]))
        self.assertEqual(certificate['pdf_url'], reverse('bloxberg_pdf', args=[expected.obj_id]))
        self.assertTrue(certificate['explorer_url'].endswith('/tx/' + TX_ID))
        self.permission.return_value = None
        self.assertEqual(self._get(RepoCertificatesView, repo_id=REPO_ID).status_code, 403)
        self.api.get_repo.return_value = None
        self.assertEqual(self._get(RepoCertificatesView, repo_id=REPO_ID).status_code, 404)

    def test_pdf_download_rejects_unsafe_path_and_requires_permission(self):
        certificate = self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM,
                                            pdf='certificate.pdf')
        (self.storage / certificate.pdf).write_bytes(b'%PDF-1.4')
        kwargs = {'obj_id': certificate.obj_id}
        inline = self._get(BloxbergPdfView, **kwargs)
        try:
            self.assertEqual(inline['Content-Type'], 'application/pdf')
            self.assertEqual(inline['Content-Disposition'], 'inline; filename="notes.txt.pdf"')
            self.assertEqual(b''.join(inline.streaming_content), b'%PDF-1.4')
        finally:
            inline.close()
        download = self._get(BloxbergPdfView, {'dl': '1'}, **kwargs)
        try:
            self.assertTrue(download['Content-Disposition'].startswith('attachment;'))
        finally:
            download.close()
        self.permission.return_value = None
        self.assertEqual(self._get(BloxbergPdfView, **kwargs).status_code, 403)
        self.permission.return_value = 'r'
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
        certificate = self._new_certificate(content_type='child', status='DONE', checksum=CHECKSUM, transaction_id=TX_ID,
                                            md_json=json.dumps({'context': ['example'], 'crid': CHECKSUM}))
        kwargs = {'obj_id': certificate.obj_id}
        response = self._get(BloxbergMetadataJsonView, **kwargs)
        self.assertEqual(response['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(json.loads(response.content), {'@context': ['example'], 'crid': CHECKSUM})
        verifier_response = self._get(BloxbergMetadataJsonView, {'format': 'json'}, **kwargs)
        self.assertEqual(verifier_response.status_code, 200)
        self.permission.return_value = None
        self.assertEqual(self._get(BloxbergMetadataJsonView, **kwargs).status_code, 403)

    def test_certificate_pages_for_snapshot_file_and_child(self):
        snapshot = self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        child = self._new_certificate(content_type='child', path='/folder/notes.txt', status='DONE',
                                      transaction_id=TX_ID, checksum=CHECKSUM)
        file = self._new_certificate(status='DONE', transaction_id=TX_ID, checksum=CHECKSUM)
        with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
            for certificate in (snapshot, file, child):
                url = certificate_url(certificate)
                self.assertEqual(url, '/bloxberg/cert/%s/' % certificate.obj_id)
                response = self._open(url)
                self.assertEqual(response.status_code, 200)
                _, template, context = render.call_args.args
                self.assertEqual(context['cert_obj_id'], certificate.obj_id)
                if certificate.content_type == 'dir':
                    self.assertEqual(template, 'bloxberg/repo_snapshot.html')
                    self.assertEqual(context['transaction_id'], TX_ID)
                    self.assertIs(context['current_commit'], self.api.get_commit.return_value)
                else:
                    self.assertEqual(template, 'bloxberg/cert_page.html')
                    self.assertEqual(context['path'], certificate.path)
                    for key, view in (
                        ('pdf_url', 'bloxberg_pdf'),
                        ('metadata_url', 'bloxberg_metadata'),
                        ('history_file_url', 'bloxberg_file'),
                    ):
                        self.assertEqual(context[key], reverse(view, args=[certificate.obj_id]))
                get_template(template)
        with self.assertRaises(Http404):
            self._open('/bloxberg/cert/999999/')
        self.permission.return_value = None
        with patch('seahub.bloxberg.views.render_error', return_value=HttpResponse()):
            self.assertEqual(self._open(certificate_url(snapshot)).status_code, 403)

    def test_locked_encrypted_snapshot_uses_decrypt_form(self):
        certificate = self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        self.repo.encrypted = True
        self.repo.enc_version = 1
        self.api.is_password_set.return_value = False
        request = RequestFactory().get('/cert/')
        request.cloud_mode = False
        request.user = self.owner
        with patch('seahub.bloxberg.views.render') as render:
            bloxberg_cert_view(request, certificate.obj_id)
            self.assertEqual(render.call_args.args[1:], ('decrypt_repo_form.html', {'repo': self.repo, 'next': '/cert/'}))

    def test_snapshot_directory_and_download_check_current_folder_permissions(self):
        snapshot = self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        child = self._new_certificate(content_type='child', status='DONE', transaction_id=TX_ID)
        self._new_certificate(content_type='child', path='/allowed/other.txt', content_name='other.txt',
                              status='DONE', transaction_id=TX_ID)
        restricted = self._new_certificate(content_type='child', path='/restricted/notes.txt',
                                           status='DONE', transaction_id=TX_ID)
        self.permission.side_effect = lambda request, repo_id, path: (
            None if path.rstrip('/') == '/restricted' else 'preview'
        )
        dir_url = certificate_url(snapshot, 'bloxberg_snapshot_dir')
        result = self._open(dir_url, self.member)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data['dirent_list'], [
            {'type': 'dir', 'name': 'allowed', 'path': '/allowed'},
            {'type': 'file', 'name': 'notes.txt', 'path': FILE_PATH, 'size': None,
             'cert_obj_id': child.obj_id, 'cert_url': certificate_url(child), 'pdf_url': '', 'file_url': ''},
        ])
        self.api.get_dir_id_by_commit_and_path.assert_not_called()
        self.api.list_dir_by_dir_id.assert_not_called()
        self.assertEqual(self._open(dir_url + '?path=restricted', self.member).status_code, 403)
        for path in ('/allowed/..', '/allowed/./', '/%00'):
            with self.subTest(path=path):
                self.assertEqual(self._open(dir_url + '?path=' + path, self.member).status_code, 400)

        file_url = certificate_url(child, 'bloxberg_file')
        self.assertEqual(self._open(file_url, self.member).status_code, 403)
        self.assertEqual(self._open(certificate_url(restricted, 'bloxberg_file'), self.member).status_code, 403)
        self.api.get_fileserver_access_token.assert_not_called()
        with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
            self.assertEqual(self._open(certificate_url(child), self.member).status_code, 200)
            self.assertEqual(render.call_args.args[2]['history_file_url'], '')
        self.permission.side_effect = None
        self.permission.return_value = 'r'
        self.api.get_fileserver_access_token.return_value = 'download-token'
        result = self._open(file_url, self.member)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result['Location'], gen_file_get_url('download-token', child.content_name))
        self.api.get_file_id_by_commit_and_path.assert_called_once_with(REPO_ID, COMMIT_ID, FILE_PATH)
        self.api.get_fileserver_access_token.assert_called_once_with(REPO_ID, FILE_ID, 'download', self.member.username)
        self.assertEqual(self._open(dir_url, self.member).data['dirent_list'][-1]['file_url'], file_url)

    def test_snapshot_and_download_require_unlocked_library(self):
        snapshot = self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        child = self._new_certificate(content_type='child', status='DONE', transaction_id=TX_ID)
        self.repo.encrypted = True
        self.api.is_password_set.return_value = False
        self.assertEqual(self._get(BloxbergSnapshotDirView, obj_id=snapshot.obj_id).status_code, 403)
        self.assertEqual(self._get(BloxbergFileDownloadView, obj_id=child.obj_id).status_code, 403)
        self.api.get_dir_id_by_commit_and_path.assert_not_called()
        self.api.get_file_id_by_commit_and_path.assert_not_called()

    def test_duplicate_checksum_artifacts_resolve_each_child_by_id(self):
        self._new_certificate(content_type='dir', path='/', status='DONE', transaction_id=TX_ID)
        children = {}
        for folder in ('allowed', 'restricted'):
            path = '/%s/same.txt' % folder
            pdf = '%s.pdf' % folder
            (self.storage / pdf).write_bytes(b'%PDF-1.4 ' + path.encode())
            children[folder] = self._new_certificate(
                content_type='child', content_name='same.txt', path=path, status='DONE',
                transaction_id=TX_ID, checksum=CHECKSUM, pdf=pdf,
                md_json=json.dumps({'crid': CHECKSUM, 'path': path}),
            )

        def permission(request, repo_id, path):
            if request.user == self.member and path.rstrip('/') == '/restricted':
                return None
            return 'r'

        self.permission.side_effect = permission
        with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render, \
                patch('seahub.bloxberg.views.render_error', return_value=HttpResponse()):
            for folder, user in (('allowed', self.member), ('allowed', self.owner), ('restricted', self.owner)):
                with self.subTest(folder=folder, user=user.username):
                    child = children[folder]
                    self.assertEqual(self._open(certificate_url(child), user).status_code, 200)
                    context = render.call_args.args[2]
                    self.assertEqual(context['cert_obj_id'], child.obj_id)
                    self.assertEqual(context['path'], child.path)
                    pdf = self._open(context['pdf_url'], user)
                    try:
                        self.assertEqual(pdf.status_code, 200)
                        self.assertEqual(b''.join(pdf.streaming_content), b'%PDF-1.4 ' + child.path.encode())
                    finally:
                        pdf.close()
                    for query in ('', '?format=json'):
                        metadata = self._open(context['metadata_url'] + query, user)
                        self.assertEqual(metadata.status_code, 200)
                        self.assertEqual(json.loads(metadata.content), {'crid': CHECKSUM, 'path': child.path})
            child = children['restricted']
            for view_name in ('bloxberg_certificate', 'bloxberg_pdf', 'bloxberg_metadata', 'bloxberg_file'):
                with self.subTest(view=view_name):
                    self.assertEqual(self._open(certificate_url(child, view_name), self.member).status_code, 403)

    def test_worker_recovers_accepted_task_after_lease_expires(self):
        with patch('seahub.bloxberg.apis.start_certification_task'):
            response = self._post(BloxbergCertifyView)
        self.assertEqual(response.status_code, 202)
        certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(certificate.status, 'IN_PROGRESS')
        certificate.lease_until = timezone.now() - timedelta(seconds=1)
        certificate.attempts = 1
        certificate.save(update_fields=['lease_until', 'attempts'])

        call_command('process_bloxberg_certifications', once=True)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.attempts, certificate.lease_until), ('DONE', 2, None))
        self.assertEqual(self.http_post.call_count, 2)
        self._assert_notices(['done'], certificate)

    def test_worker_resumes_checkpoint_without_repeating_on_chain_request(self):
        def stop_during_pdf_generation(certificates):
            raise SystemExit()

        self.generated_pdf = stop_during_pdf_generation
        with self.assertRaises(SystemExit):
            self._post(BloxbergCertifyView)
        certificate = BloxbergCertificate.objects.get()
        self.assertEqual(certificate.status, 'CERTIFIED')
        self.assertTrue(certificate.transaction_id)
        receipt = json.loads(certificate.md_json)
        self.assertEqual(receipt[0]['crid'], certificate.checksum)
        self.assertEqual([call.args[0].rsplit('/', 1)[-1] for call in self.http_post.call_args_list],
                         ['createBloxbergCertificate', 'generatePDF'])
        expired = timezone.now() - timedelta(hours=2)
        BloxbergCertificate.objects.filter(pk=certificate.pk).update(
            created=expired, updated=expired, lease_until=expired,
        )
        self.assertEqual(self._post().data['error_msg'], 'Certification is awaiting PDF generation.')

        self.generated_pdf = make_pdf_zip
        self.http_post.reset_mock()
        call_command('process_bloxberg_certifications', once=True)

        self.http_post.assert_called_once()
        self.assertTrue(self.http_post.call_args.args[0].endswith('/generatePDF'))
        self.assertEqual(self.http_post.call_args.kwargs['json'], receipt)
        transaction_id = certificate.transaction_id
        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.transaction_id, certificate.lease_until),
                         ('DONE', transaction_id, None))
        self.assertTrue((self.storage / certificate.pdf).is_file())
        self._assert_notices(['started', 'done'], certificate)

    @override_settings(BLOXBERG_MAX_ATTEMPTS=2)
    def test_worker_marks_exhausted_tasks_failed_and_leaves_active_leases(self):
        now = timezone.now()
        exhausted = self._new_certificate(attempts=2, lease_until=now - timedelta(seconds=1))
        active = self._new_certificate(attempts=2, lease_until=now + timedelta(minutes=5))

        call_command('process_bloxberg_certifications', once=True)

        exhausted.refresh_from_db()
        active.refresh_from_db()
        self.assertEqual((exhausted.status, exhausted.lease_until), ('FAILED', None))
        self.assertEqual(exhausted.error_msg, 'Exceeded maximum certification retry attempts.')
        self.assertEqual(active.status, 'IN_PROGRESS')
        self.http_post.assert_not_called()
        self._assert_notices(['failed'], exhausted)

    def test_pdf_failure_preserves_receipt_and_retry_only_regenerates_pdf(self):
        self.generated_pdf = lambda certificates: b'not a pdf or zip'
        first_response = self._post(BloxbergCertifyView)
        certificate = BloxbergCertificate.objects.get_by_obj_id(first_response.data['obj_id'])
        self.assertEqual(certificate.status, 'PDF_FAILED')
        self.assertTrue(certificate.transaction_id)
        receipt = json.loads(certificate.md_json)
        transaction_id = certificate.transaction_id
        self.assertEqual([call.args[0].rsplit('/', 1)[-1] for call in self.http_post.call_args_list],
                         ['createBloxbergCertificate', 'generatePDF'])

        self.assertEqual(self._post().status_code, 200)
        self.generated_pdf = make_pdf_zip
        self.http_post.reset_mock()

        retry_response = self._post(BloxbergCertifyView)
        self.assertEqual(retry_response.status_code, 202)
        self.assertEqual(retry_response.data['obj_id'], certificate.obj_id)
        self.assertEqual(retry_response.data['status'], 'CERTIFIED')
        self.assertEqual(BloxbergCertificate.objects.count(), 1)
        self.http_post.assert_called_once()
        self.assertTrue(self.http_post.call_args.args[0].endswith('/generatePDF'))
        self.assertEqual(self.http_post.call_args.kwargs['json'], receipt)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.transaction_id, certificate.lease_until),
                         ('DONE', transaction_id, None))
        self.assertTrue((self.storage / certificate.pdf).is_file())
        self._assert_notices(['started', 'failed', 'done'], certificate)

    @override_settings(BLOXBERG_MAX_ATTEMPTS=2)
    def test_exhausted_pdf_retries_mark_pdf_failed_and_retry_reuses_receipt(self):
        from seahub.bloxberg.protocol import decode_transaction_id

        checksum = hashlib.sha256(NOTES).hexdigest()
        receipt = make_certificates({'crid': [checksum], 'cridType': 'sha2-256', 'metadataJson': '{}'})
        transaction_id = decode_transaction_id(receipt).lower()
        certificate = self._new_certificate(
            status='CERTIFIED',
            transaction_id=transaction_id,
            checksum=checksum,
            attempts=2,
            lease_until=timezone.now() - timedelta(seconds=1),
            md=json.dumps({'repo_name': self.repo.name, 'owner_name': OWNER}),
            md_json=json.dumps(receipt),
        )

        call_command('process_bloxberg_certifications', once=True)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.transaction_id, certificate.lease_until),
                         ('PDF_FAILED', transaction_id, None))
        self.http_post.assert_not_called()

        self.assertEqual(self._post().status_code, 200)
        retry_response = self._post(BloxbergCertifyView)
        self.assertEqual(retry_response.status_code, 202)
        self.assertEqual(retry_response.data['obj_id'], certificate.obj_id)
        self.assertEqual(BloxbergCertificate.objects.count(), 1)
        self.http_post.assert_called_once()
        self.assertTrue(self.http_post.call_args.args[0].endswith('/generatePDF'))
        self.assertEqual(self.http_post.call_args.kwargs['json'], receipt)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.transaction_id, certificate.lease_until),
                         ('DONE', transaction_id, None))

    def test_retry_pdf_by_obj_id_for_file_after_repo_advances_and_path_deleted(self):
        nested_path = '/reports/notes.txt'
        self.generated_pdf = lambda certificates: b'corrupt pdf'
        first_response = self._post(BloxbergCertifyView, file_path=nested_path)
        certificate = BloxbergCertificate.objects.get_by_obj_id(first_response.data['obj_id'])
        self.assertEqual(certificate.status, 'PDF_FAILED')
        transaction_id = certificate.transaction_id
        receipt = json.loads(certificate.md_json)

        # Advance library HEAD to a new commit and delete the parent folder (/reports).
        self.repo.head_cmmt_id = 'd' * 40
        self.api.get_file_id_by_commit_and_path.return_value = None
        self.permission.side_effect = lambda request, repo_id, path: (
            None if path.rstrip('/') == '/reports' else 'rw'
        )

        owner_list = self._get(RepoCertificatesView, repo_id=REPO_ID)
        self.assertEqual(len(owner_list.data['certificates']), 1)
        self.assertTrue(owner_list.data['certificates'][0]['can_retry_pdf'])
        # Shared members still cannot see certificates under deleted/inaccessible folders.
        member_list = self._get(RepoCertificatesView, user=self.member, repo_id=REPO_ID)
        self.assertEqual(member_list.data['certificates'], [])

        retry_url = certificate_url(certificate, 'bloxberg_retry_pdf')
        self.assertEqual(self._open(retry_url, user=self.member, method='post').status_code, 403)
        self.assertEqual(self._open(reverse('bloxberg_retry_pdf', args=[999999]), method='post').status_code, 404)

        self.generated_pdf = make_pdf_zip
        self.http_post.reset_mock()
        retry_response = self._open(retry_url, method='post')
        self.assertEqual(retry_response.status_code, 202)
        self.assertEqual(retry_response.data['obj_id'], certificate.obj_id)
        self.assertEqual(retry_response.data['status'], 'CERTIFIED')
        self.assertEqual(BloxbergCertificate.objects.count(), 1)
        self.http_post.assert_called_once()
        self.assertTrue(self.http_post.call_args.args[0].endswith('/generatePDF'))
        self.assertEqual(self.http_post.call_args.kwargs['json'], receipt)

        certificate.refresh_from_db()
        self.assertEqual((certificate.status, certificate.commit_id, certificate.transaction_id, certificate.lease_until),
                         ('DONE', COMMIT_ID, transaction_id, None))
        self.assertTrue((self.storage / certificate.pdf).is_file())
        self.assertEqual(self._open(retry_url, method='post').status_code, 400)

        # Owner can still view certificate artifacts after parent folder deletion; member remains blocked.
        with patch('seahub.bloxberg.views.render', return_value=HttpResponse()), \
                patch('seahub.bloxberg.views.render_error', return_value=HttpResponse()):
            self.assertEqual(self._open(certificate_url(certificate)).status_code, 200)
            self.assertEqual(self._open(certificate_url(certificate), user=self.member).status_code, 403)
        pdf_response = self._open(certificate_url(certificate, 'bloxberg_pdf'))
        try:
            self.assertEqual(pdf_response.status_code, 200)
        finally:
            pdf_response.close()
        self.assertEqual(self._open(certificate_url(certificate, 'bloxberg_pdf'), user=self.member).status_code, 403)
        self.assertEqual(self._open(certificate_url(certificate, 'bloxberg_metadata')).status_code, 200)
        self.assertEqual(self._open(certificate_url(certificate, 'bloxberg_metadata'), user=self.member).status_code, 403)

        # Normal certification entry remains available for the new HEAD commit.
        self.api.get_file_id_by_commit_and_path.return_value = FILE_ID
        self.assertEqual(self._post().status_code, 200)

    def test_retry_pdf_by_obj_id_for_library_snapshot_with_lower_limit_and_unreadable_commit(self):
        checksum = hashlib.sha256(NOTES).hexdigest()
        for case in ('lowered_limit', 'unreadable_commit'):
            with self.subTest(case=case):
                BloxbergCertificate.objects.all().delete()
                UserNotification.objects.all().delete()
                self.http_post.reset_mock()
                self.repo.head_cmmt_id = COMMIT_ID
                commit = self._snapshot_fixture()
                self.generated_pdf = lambda certificates: b'corrupt zip'

                first_response = self._post(BloxbergCertifyView, content_type='dir')
                snapshot = BloxbergCertificate.objects.get_by_obj_id(first_response.data['obj_id'])
                self.assertEqual(snapshot.status, 'PDF_FAILED')
                transaction_id = snapshot.transaction_id
                receipt = json.loads(snapshot.md_json)
                submitted_meta = json.loads(self.http_post.call_args_list[0].kwargs['json']['metadataJson'])
                self.assertNotIn('_snapshot_checksums', submitted_meta['repo_metadata'])
                self.assertFalse(BloxbergCertificate.objects.filter(content_type='child').exists())

                # Advance library HEAD to a new commit; retry must rely on persisted manifest without re-reading commit.
                self.repo.head_cmmt_id = 'd' * 40
                commit.load_commit.reset_mock()
                self.fs.load_seafdir.reset_mock()
                if case == 'unreadable_commit':
                    commit.load_commit.side_effect = OSError('commit pruned by GC')
                self.generated_pdf = make_pdf_zip
                self.http_post.reset_mock()

                limit_ctx = override_settings(BLOXBERG_CERTS_LIMIT=1) if case == 'lowered_limit' else override_settings()
                with limit_ctx:
                    retry_response = self._open(certificate_url(snapshot, 'bloxberg_retry_pdf'), method='post')

                self.assertEqual(retry_response.status_code, 202)
                self.assertEqual(retry_response.data['obj_id'], snapshot.obj_id)
                self.assertEqual(retry_response.data['status'], 'CERTIFIED')
                self.http_post.assert_called_once()
                self.assertTrue(self.http_post.call_args.args[0].endswith('/generatePDF'))
                self.assertEqual(self.http_post.call_args.kwargs['json'], receipt)
                commit.load_commit.assert_not_called()
                self.fs.load_seafdir.assert_not_called()

                snapshot.refresh_from_db()
                self.assertEqual((snapshot.status, snapshot.commit_id, snapshot.transaction_id, snapshot.lease_until),
                                 ('DONE', COMMIT_ID, transaction_id, None))
                self.assertNotIn('_snapshot_checksums', json.loads(snapshot.md))
                children = BloxbergCertificate.objects.get_children_certificates(transaction_id, REPO_ID)
                self.assertCountEqual(children.values_list('path', 'checksum', 'status'),
                                      [(FILE_PATH, checksum, 'DONE'), ('/folder/notes.txt', checksum, 'DONE')])
                self.assertNotIn('_snapshot_checksums', json.loads(children.first().md))
                # Child records cannot be retried via retry-pdf.
                self.assertEqual(self._open(certificate_url(children.first(), 'bloxberg_retry_pdf'), method='post').status_code, 404)

                dir_url = certificate_url(snapshot, 'bloxberg_snapshot_dir')
                root_child = children.get(path=FILE_PATH)
                nested_child = children.get(path='/folder/notes.txt')

                if case == 'lowered_limit':
                    # Control case: historical commit is readable, and certificate browsing stays independent of history RPCs.
                    with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
                        self.assertEqual(self._open(certificate_url(snapshot)).status_code, 200)
                        _, template, context = render.call_args.args
                        self.assertEqual(template, 'bloxberg/repo_snapshot.html')
                        self.assertIs(context['current_commit'], self.api.get_commit.return_value)
                    readable_root = self._open(dir_url)
                    self.assertEqual(readable_root.status_code, 200)
                    self.assertEqual(readable_root.data['dirent_list'][-1]['file_url'],
                                     certificate_url(root_child, 'bloxberg_file'))
                    with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
                        self.assertEqual(self._open(certificate_url(nested_child)).status_code, 200)
                        self.assertEqual(render.call_args.args[2]['history_file_url'],
                                         certificate_url(nested_child, 'bloxberg_file'))
                    # Partial GC (commit exists, fs directory pruned): browsing & verification still return 200, download returns 404.
                    self.api.get_dir_id_by_commit_and_path.side_effect = SearpcError('directory is missing')
                    self.api.get_file_id_by_commit_and_path.side_effect = SearpcError('directory is missing')
                    self.assertEqual(self._open(dir_url).status_code, 200)
                    with patch('seahub.bloxberg.views.render', return_value=HttpResponse()):
                        self.assertEqual(self._open(certificate_url(nested_child)).status_code, 200)
                    self.assertEqual(self._open(certificate_url(nested_child, 'bloxberg_file')).status_code, 404)
                    # Unrelated RPC failures on file download must not be masked as 404.
                    self.api.get_file_id_by_commit_and_path.side_effect = SearpcError('Transport error')
                    with self.assertRaises(SearpcError):
                        self._open(certificate_url(nested_child, 'bloxberg_file'))
                    self.api.get_dir_id_by_commit_and_path.side_effect = None
                    self.api.get_file_id_by_commit_and_path.side_effect = None
                    continue

                # Full commit GC: get_commit returns None while commit/path RPCs raise SearpcError.
                self.api.get_commit.return_value = None
                self.api.get_dir_id_by_commit_and_path.reset_mock()
                self.api.get_dir_id_by_commit_and_path.side_effect = SearpcError('No such commit')
                self.api.get_file_id_by_commit_and_path.reset_mock()
                self.api.get_file_id_by_commit_and_path.side_effect = SearpcError('bad commit id')
                self.api.list_dir_by_dir_id.reset_mock()

                with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
                    self.assertEqual(self._open(certificate_url(snapshot)).status_code, 200)
                    _, template, context = render.call_args.args
                    self.assertEqual(template, 'bloxberg/repo_snapshot.html')
                    self.assertIsNone(context['current_commit'])
                    self.assertEqual((context['commit_id'], context['certified_by'], context['transaction_id']),
                                     (COMMIT_ID, OWNER, transaction_id))
                    self.assertIsInstance(context['certified_at'], int)
                    self.assertNotIn('commit_ctime', context)
                    self.assertNotIn('commit_creator', context)

                root_res = self._open(dir_url)
                self.assertEqual(root_res.status_code, 200)
                self.api.get_dir_id_by_commit_and_path.assert_not_called()
                self.api.list_dir_by_dir_id.assert_not_called()
                self.assertEqual(root_res.data['dirent_list'], [
                    {'type': 'dir', 'name': 'folder', 'path': '/folder'},
                    {'type': 'file', 'name': 'notes.txt', 'path': FILE_PATH, 'size': None,
                     'cert_obj_id': root_child.obj_id, 'cert_url': certificate_url(root_child),
                     'pdf_url': certificate_url(root_child, 'bloxberg_pdf'),
                     'file_url': certificate_url(root_child, 'bloxberg_file')},
                ])
                sub_res = self._open(dir_url + '?path=/folder')
                self.assertEqual(sub_res.status_code, 200)
                self.assertEqual(sub_res.data['dirent_list'], [
                    {'type': 'file', 'name': 'notes.txt', 'path': '/folder/notes.txt', 'size': None,
                     'cert_obj_id': nested_child.obj_id, 'cert_url': certificate_url(nested_child),
                     'pdf_url': certificate_url(nested_child, 'bloxberg_pdf'),
                     'file_url': certificate_url(nested_child, 'bloxberg_file')},
                ])
                self.assertEqual(self._open(dir_url + '?path=/missing').status_code, 404)

                # Restricted shared member still gets directory-level permission filtering.
                self.permission.side_effect = lambda request, repo_id, path: (
                    None if request.user == self.member and path.rstrip('/') == '/folder' else 'r'
                )
                member_root = self._open(dir_url, user=self.member)
                self.assertEqual(member_root.status_code, 200)
                self.assertEqual([item['path'] for item in member_root.data['dirent_list']], [FILE_PATH])
                self.assertEqual(self._open(dir_url + '?path=/folder', user=self.member).status_code, 403)
                self.permission.side_effect = None

                # End-to-end navigation to child verification page, Proof JSON, and PDF succeeds; download returns 404 on pruned history.
                entry = sub_res.data['dirent_list'][0]
                with patch('seahub.bloxberg.views.render', return_value=HttpResponse()) as render:
                    self.assertEqual(self._open(entry['cert_url']).status_code, 200)
                    self.assertEqual(render.call_args.args[2]['history_file_url'],
                                     certificate_url(nested_child, 'bloxberg_file'))
                self.api.get_file_id_by_commit_and_path.assert_not_called()
                self.assertEqual(self._open(certificate_url(nested_child, 'bloxberg_metadata')).status_code, 200)
                pdf_res = self._open(entry['pdf_url'])
                try:
                    self.assertEqual(pdf_res.status_code, 200)
                finally:
                    pdf_res.close()
                self.assertEqual(self._open(entry['file_url']).status_code, 404)
                # Still only the single generatePDF call from retry; never re-submitted on-chain.
                self.http_post.assert_called_once()

    def test_disabling_feature_preserves_certificates_and_notices(self):
        response = self._post(BloxbergCertifyView)
        certificate = BloxbergCertificate.objects.get_by_obj_id(response.data['obj_id'])
        self.assertEqual(certificate.status, 'DONE')
        self._assert_notices(['started', 'done'], certificate)
        pending = self._new_certificate()
        self.http_post.reset_mock()
        with override_settings(ENABLE_BLOXBERG=False):
            self.assertEqual(self._post().status_code, 404)
            for view_name in ('bloxberg_pdf', 'bloxberg_metadata', 'bloxberg_file'):
                self.assertEqual(self._open(certificate_url(certificate, view_name)).status_code, 404)
            with self.assertRaises(Http404):
                self._open(certificate_url(certificate))
            output = io.StringIO()
            call_command('process_bloxberg_certifications', once=True, stdout=output)
            self.assertIn('disabled', output.getvalue())

            notices = list(UserNotification.objects.filter(to_user=OWNER, msg_type=MSG_TYPE_BLOXBERG))
            command = send_notices.Command(stdout=io.StringIO())
            with patch.object(command, 'get_user_intervals_and_notices', return_value=[(OWNER, 0, notices, [], None)]), \
                    patch.object(command, 'get_user_language', return_value='en'), \
                    patch.object(send_notices.User.objects, 'get', return_value=Mock(is_active=True)), \
                    patch.object(send_notices.Profile.objects, 'get_contact_email_by_user', return_value=OWNER), \
                    patch.object(send_notices, 'seafile_api') as digest_api, \
                    patch.object(send_notices, 'send_html_email') as mail:
                command.do_action()
            digest_api.get_repo.assert_not_called()
            mail.assert_not_called()

        self.http_post.assert_not_called()
        pending.refresh_from_db()
        certificate.refresh_from_db()
        self.assertEqual((pending.status, pending.attempts), ('IN_PROGRESS', 0))
        self.assertEqual(certificate.status, 'DONE')
        self._assert_notices(['started', 'done'], certificate)


class DisabledFeatureTests(TestCase):

    def test_core_url_mount_is_conditional(self):
        import seahub.urls
        try:
            with override_settings(ENABLE_BLOXBERG=False):
                importlib.reload(seahub.urls)
                clear_url_caches()
                self.assertFalse(is_bloxberg_enabled())
                for url in (API_PATH + 'can-certify/', API_PATH + 'certificates/1/metadata/', '/bloxberg/cert/1/'):
                    with self.assertRaises(Resolver404):
                        resolve(url, urlconf='seahub.urls')
            with override_settings(ENABLE_BLOXBERG=True):
                importlib.reload(seahub.urls)
                clear_url_caches()
                self.assertEqual(resolve(API_PATH + 'can-certify/', urlconf='seahub.urls').url_name,
                                 'bloxberg_can_certify')
                self.assertEqual(resolve('/bloxberg/cert/1/', urlconf='seahub.urls').url_name, 'bloxberg_certificate')
        finally:
            importlib.reload(seahub.urls)
            clear_url_caches()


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
