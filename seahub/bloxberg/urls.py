from django.urls import re_path

from .protocol import CHECKSUM_PATTERN, TRANSACTION_ID_PATTERN
from .views import bloxberg_cert_view

urlpatterns = [
    re_path(r'^cert/(?P<transaction_id>%s)/$' % TRANSACTION_ID_PATTERN,
            bloxberg_cert_view, name='bloxberg_certificate'),
    re_path(r'^cert/(?P<transaction_id>%s)/(?P<checksum>%s)/$' % (TRANSACTION_ID_PATTERN, CHECKSUM_PATTERN),
            bloxberg_cert_view, name='bloxberg_certificate'),
]
