from django.urls import re_path

from .apis import REPO_ID_PATTERN, BloxbergCertifyView, BloxbergFileDownloadView, BloxbergMetadataJsonView, \
    BloxbergPdfView, BloxbergRetryPdfView, BloxbergSnapshotDirView, CanCertifyView, RepoCertificatesView

urlpatterns = [
    re_path(r'^can-certify/$', CanCertifyView.as_view(), name='bloxberg_can_certify'),
    re_path(r'^certify/$', BloxbergCertifyView.as_view(), name='bloxberg_certify'),
    re_path(r'^repos/(?P<repo_id>%s)/certificates/$' % REPO_ID_PATTERN,
            RepoCertificatesView.as_view(), name='bloxberg_repo_certificates'),
    re_path(r'^certificates/(?P<obj_id>\d+)/retry-pdf/$', BloxbergRetryPdfView.as_view(), name='bloxberg_retry_pdf'),
    re_path(r'^certificates/(?P<obj_id>\d+)/dir/$', BloxbergSnapshotDirView.as_view(), name='bloxberg_snapshot_dir'),
    re_path(r'^certificates/(?P<obj_id>\d+)/pdf/$', BloxbergPdfView.as_view(), name='bloxberg_pdf'),
    re_path(r'^certificates/(?P<obj_id>\d+)/metadata/$', BloxbergMetadataJsonView.as_view(), name='bloxberg_metadata'),
    re_path(r'^certificates/(?P<obj_id>\d+)/file/$', BloxbergFileDownloadView.as_view(), name='bloxberg_file'),
]
