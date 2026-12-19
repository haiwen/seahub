from django.urls import re_path

from .views import bloxberg_cert_view

urlpatterns = [
    re_path(r'^cert/(?P<obj_id>\d+)/$', bloxberg_cert_view, name='bloxberg_certificate'),
]
