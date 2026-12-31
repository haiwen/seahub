import argparse
import io
import json
import re
import secrets
import textwrap
import zipfile
import zlib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import NAMESPACE_URL, uuid5

if __package__:
    from .protocol import BASE58_ALPHABET, CHECKSUM_PATTERN, decode_transaction_id
else:
    from protocol import BASE58_ALPHABET, CHECKSUM_PATTERN, decode_transaction_id


def _cbor_header(kind, size):
    if size < 24:
        return bytes((kind * 32 + size,))
    if size < 256:
        return bytes((kind * 32 + 24, size))
    return bytes((kind * 32 + 25,)) + size.to_bytes(2, 'big')


def _encode_cbor(value):
    if isinstance(value, dict):
        entries = (_encode_cbor(key) + _encode_cbor(item) for key, item in value.items())
        return _cbor_header(5, len(value)) + b''.join(entries)
    if isinstance(value, list):
        return _cbor_header(4, len(value)) + b''.join(map(_encode_cbor, value))
    if isinstance(value, bytes):
        return _cbor_header(2, len(value)) + value
    text = value.encode('utf-8')
    return _cbor_header(3, len(text)) + text


def _encode_base58btc(data):
    number = int.from_bytes(data, 'big')
    digits = []
    while number:
        number, digit = divmod(number, 58)
        digits.append(BASE58_ALPHABET[digit])
    leading_zeroes = len(data) - len(data.lstrip(b'\0'))
    return 'z' + '1' * leading_zeroes + ''.join(reversed(digits))


def make_certificates(payload):
    checksums = payload['crid']
    if (not isinstance(checksums, list) or not checksums or payload.get('cridType') != 'sha2-256' or
            any(not isinstance(checksum, str) or not re.fullmatch(CHECKSUM_PATTERN, checksum) for checksum in checksums)):
        raise ValueError('Expected one or more SHA-256 checksums.')
    metadata = json.loads(payload.get('metadataJson', '{}'))
    now = datetime.now(timezone.utc).isoformat()
    transaction_id = '0x' + secrets.token_hex(32)
    certificates = []
    for checksum in checksums:
        proof_value = _encode_cbor({
            'anchors': ['blink:eth:bloxberg:' + transaction_id],
            'targetHash': bytes.fromhex(checksum),
            'merkleRoot': bytes.fromhex(checksum),
            'path': [],
        })
        certificates.append({
            '@context': ['https://w3id.org/openbadges/v2', 'https://w3id.org/blockcerts/v2'],
            'type': 'BlockchainCertificate',
            'id': uuid5(NAMESPACE_URL, transaction_id + ':' + checksum).urn,
            'badge': {'type': 'BadgeClass', 'name': 'bloxberg Blockchain Certificate',
                      'description': 'Mock proof of existence', 'issuer': {'name': 'bloxberg mock server'}},
            'recipient': {'type': 'email', 'hashed': False, 'identity': metadata.get('email', '')},
            'issuedOn': now,
            'crid': checksum,
            'metadataJson': payload.get('metadataJson', '{}'),
            'proof': {'type': 'MerkleProof2019', 'proofValue': _encode_base58btc(proof_value)},
        })
    return certificates


def _pdf_text(text):
    value = text.encode('cp1252', errors='replace')
    return value.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def _pdf_stream(data, attributes=b''):
    return b'<< /Length %d %s >>\nstream\n' % (len(data), attributes) + data + b'\nendstream'


def make_pdf(certificate, compress_attachment=True):
    metadata = json.loads(certificate.get('metadataJson', '{}')).get('repo_metadata', {})
    title = 'bloxberg Blockchain Certificate'
    content = [
        b'0.14 0.24 0.40 rg 44 770 507 4 re f',
        b'BT /F1 23 Tf 44 727 Td (' + _pdf_text(title) + b') Tj ET',
        b'0.12 0.16 0.21 rg BT /F1 11 Tf 44 690 Td 18 TL',
    ]
    for label, value in [
        ('Transaction ID', decode_transaction_id(certificate)),
        ('SHA-256 checksum', certificate['crid']),
        ('Repository', metadata.get('repo_name', '')),
        ('Author', metadata.get('owner_name') or certificate.get('recipient', {}).get('identity', '')),
        ('Timestamp', certificate['issuedOn']),
    ]:
        lines = textwrap.wrap('%s: %s' % (label, value), width=90)
        content.extend(b'(' + _pdf_text(line) + b') Tj T*' for line in lines)
        content.append(b'T*')
    content.append(b'ET')
    data = json.dumps(certificate, ensure_ascii=False).encode('utf-8')
    attributes = b'/Type /EmbeddedFile /Subtype /application#2Fjson'
    if compress_attachment:
        data = zlib.compress(data)
        attributes += b' /Filter /FlateDecode'

    objects = [
        b'<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles 6 0 R >> >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]'
        b' /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        _pdf_stream(b'\n'.join(content)),
        b'<< /Names [(certificate.json) 7 0 R] >>',
        b'<< /Type /Filespec /F (certificate.json) /UF (certificate.json) /EF << /F 8 0 R >> >>',
        _pdf_stream(data, attributes),
    ]
    pdf = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(b'%d 0 obj\n%s\nendobj\n' % (index, obj))
    xref = len(pdf)
    count = len(objects) + 1
    pdf.extend(b'xref\n0 %d\n0000000000 65535 f \n' % count)
    for offset in offsets:
        pdf.extend(b'%010d 00000 n \n' % offset)
    pdf.extend(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (count, xref))
    return bytes(pdf)


def make_pdf_zip(certificates):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for index, certificate in enumerate(certificates, 1):
            archive.writestr('certificate-%s.pdf' % index, make_pdf(certificate))
    return output.getvalue()


class BloxbergMockHandler(BaseHTTPRequestHandler):

    def do_POST(self):
        if self.path not in ('/createBloxbergCertificate', '/generatePDF'):
            self.send_error(404)
            return
        if not self.headers.get('api-key', '').strip():
            self.send_error(401, 'An api-key header is required.')
            return
        try:
            length = int(self.headers['Content-Length'])
            if length < 1:
                raise ValueError('Empty payload.')
            payload = json.loads(self.rfile.read(length))
            if self.path == '/createBloxbergCertificate':
                body = json.dumps(make_certificates(payload)).encode('utf-8')
                content_type = 'application/json'
            else:
                if not isinstance(payload, list) or not payload:
                    raise ValueError('Expected a list of certificates.')
                body = make_pdf_zip(payload)
                content_type = 'application/zip'
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            self.send_error(400, 'Invalid certificate payload.')
            return
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description='Run a local mock for the Bloxberg certificate service.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', default=8899, type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer((args.host, args.port), BloxbergMockHandler) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
