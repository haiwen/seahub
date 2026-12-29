from unittest.mock import mock_open, patch

from django.test import SimpleTestCase

from seahub.utils import mail


class SmimeEmailMessageTest(SimpleTestCase):
    def test_signed_message_preserves_outer_reply_to_header(self):
        reply_to = 'sharer@example.com'
        message = mail.SmimeEmailMessage(
            from_email='server@example.com',
            to=['recipient@example.com'],
            headers={'Reply-To': reply_to},
        )

        with (
            patch.object(mail, 'ENABLE_SMIME', True),
            patch.object(mail.os.path, 'exists', return_value=True),
            patch.object(mail, 'open', mock_open(read_data=b'test PEM'), create=True),
            patch.object(mail.serialization, 'load_pem_private_key'),
            patch.object(mail.x509, 'load_pem_x509_certificate'),
            patch.object(mail.pkcs7, 'PKCS7SignatureBuilder') as builder,
        ):
            signer = builder.return_value.set_data.return_value.add_signer.return_value
            signer.sign.return_value = b'test signature'
            signed_message = message.message()

        self.assertEqual(signed_message.get_content_type(), 'multipart/signed')
        self.assertEqual(signed_message['Reply-To'], reply_to)
