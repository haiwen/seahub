from django.db import models
from django.utils import timezone


class BloxbergCertificateManager(models.Manager):

    def add_certificate(self, repo_id, commit_id, path, content_type, content_name, owner, **fields):
        fields.setdefault('created', timezone.now())
        return self.create(repo_id=repo_id, commit_id=commit_id, path=path,
                           content_type=content_type, content_name=content_name, owner=owner, **fields)

    def get_by_obj_id(self, obj_id):
        return self.filter(obj_id=obj_id).first()

    def get_latest_snapshot_certificate(self, repo_id, commit_id, path):
        certificates = self.filter(repo_id=repo_id, commit_id=commit_id, path=path).exclude(
            content_type='child').order_by('-created', '-obj_id')
        return next((certificate for certificate in certificates if certificate.path == path), None)

    def get_repo_certificates(self, repo_id):
        return self.filter(repo_id=repo_id).exclude(content_type='child').order_by('-created', '-obj_id')

    def get_children_certificates(self, transaction_id, repo_id):
        return self.filter(transaction_id=transaction_id, repo_id=repo_id, content_type='child')

    def get_certificate_for_view(self, transaction_id, checksum='', path=''):
        certificates = self.filter(transaction_id__iexact=transaction_id)
        if not checksum:
            return certificates.filter(content_type='dir').order_by('-created', '-obj_id').first()
        certificates = certificates.filter(checksum__iexact=checksum, content_type__in=('file', 'child'))
        certificates = certificates.order_by('-created', '-obj_id')
        if path:
            return next((certificate for certificate in certificates.filter(path=path) if certificate.path == path), None)
        return certificates.first()

    def get_pending_certificate(self, transaction_id, checksum):
        return self.filter(transaction_id=transaction_id, checksum=checksum,
                           status='IN_PROGRESS', pdf__isnull=True).order_by('obj_id').first()


class BloxbergCertificate(models.Model):
    obj_id = models.AutoField(primary_key=True)
    transaction_id = models.CharField(max_length=255, default='', db_index=True)
    content_type = models.CharField(max_length=16)
    content_name = models.CharField(max_length=255)
    repo_id = models.CharField(max_length=37, db_index=True)
    commit_id = models.CharField(max_length=41)
    path = models.TextField()
    created = models.DateTimeField(db_index=True)
    owner = models.CharField(max_length=255, db_index=True)
    checksum = models.CharField(max_length=64, default='', db_index=True)
    md = models.TextField(default='{}')
    md_json = models.TextField(default='')
    pdf = models.TextField(null=True, blank=True, default=None)
    status = models.CharField(max_length=30, default='IN_PROGRESS')
    error_msg = models.TextField(null=True, blank=True, default=None)

    objects = BloxbergCertificateManager()

    class Meta:
        db_table = 'bloxberg_certificate'
