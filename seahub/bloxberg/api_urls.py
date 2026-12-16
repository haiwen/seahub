from django.urls import path, re_path

from .apis import REPO_ID_PATTERN, BloxbergCertifyView, BloxbergMetadataJsonView, BloxbergPdfView, \
    CanCertifyView, RepoCertificatesView
from .protocol import CHECKSUM_PATTERN, TRANSACTION_ID_PATTERN

artifact_path = r'/(?P<transaction_id>%s)/(?P<checksum>%s)/$' % (TRANSACTION_ID_PATTERN, CHECKSUM_PATTERN)

urlpatterns = [
    path('can-certify/', CanCertifyView.as_view(), name='bloxberg_can_certify'),
    path('certify/', BloxbergCertifyView.as_view(), name='bloxberg_certify'),
    re_path(r'^repos/(?P<repo_id>%s)/certificates/$' % REPO_ID_PATTERN,
            RepoCertificatesView.as_view(), name='bloxberg_repo_certificates'),
    re_path(r'^pdf' + artifact_path, BloxbergPdfView.as_view(), name='bloxberg_pdf'),
    re_path(r'^metadata' + artifact_path, BloxbergMetadataJsonView.as_view(), name='bloxberg_metadata'),
]
