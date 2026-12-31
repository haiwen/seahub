import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from seahub.bloxberg.mock_server import make_certificates, make_pdf
from seahub.bloxberg.protocol import decode_transaction_id, extract_pdf_attachments


def make_payload(checksums):
    return {
        'publicKey': 'test-public-key',
        'crid': checksums,
        'cridType': 'sha2-256',
        'enableIPFS': False,
        'metadataJson': json.dumps({
            'email': 'owner@example.com',
            'repo_metadata': {'repo_name': 'Research', 'owner_name': 'Test Owner'},
        }),
    }


class ProtocolTests(TestCase):

    def test_merkle_proof_round_trip_without_optional_package(self):
        certificate, other = make_certificates(make_payload(['a' * 64, 'b' * 64]))
        self.assertTrue(certificate['proof']['proofValue'].startswith('z'))
        with patch.dict('sys.modules', {'lds_merkle_proof_2019.merkle_proof_2019': None}):
            transaction_id = decode_transaction_id(certificate)
            self.assertRegex(transaction_id, r'^0x[0-9a-f]{64}$')
            self.assertEqual(decode_transaction_id([other]), transaction_id)

    def test_direct_transaction_and_anchors(self):
        self.assertEqual(decode_transaction_id({'transactionId': '0x123'}), '0x123')
        self.assertEqual(decode_transaction_id({'proof': {'anchors': ['blink:eth:bloxberg:0x123']}}), '0x123')

    def test_mock_pdf_has_json_attachment_with_and_without_optional_reader(self):
        certificate = make_certificates(make_payload(['a' * 64]))[0]
        for compressed in (False, True):
            with self.subTest(compressed=compressed), TemporaryDirectory() as directory:
                pdf = Path(directory) / 'test.pdf'
                pdf.write_bytes(make_pdf(certificate, compress_attachment=compressed))
                self.assertEqual(json.loads(extract_pdf_attachments(pdf)['certificate.json']), certificate)
                with patch.dict('sys.modules', {'pypdf': None, 'PyPDF2': None}):
                    self.assertEqual(json.loads(extract_pdf_attachments(pdf)['certificate.json']), certificate)
