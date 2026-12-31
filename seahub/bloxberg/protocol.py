import re
import zlib

BASE58_ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
TRANSACTION_ID_PATTERN = r'0x[0-9a-fA-F]{64}'
CHECKSUM_PATTERN = r'[0-9a-fA-F]{64}'


def _decode_base58btc(value):
    if not value.startswith('z') or len(value) == 1:
        raise ValueError('Expected a base58btc proof value.')
    digits = value[1:]
    number = 0
    for digit in digits:
        number = number * 58 + BASE58_ALPHABET.index(digit)
    leading_zeroes = len(digits) - len(digits.lstrip('1'))
    return bytes(leading_zeroes) + number.to_bytes((number.bit_length() + 7) // 8, 'big')


def _decode_cbor(data):
    offset = 0

    def read(size):
        nonlocal offset
        if offset + size > len(data):
            raise ValueError('Truncated CBOR proof.')
        result = data[offset:offset + size]
        offset += size
        return result

    def item(depth=0):
        if depth > 100:
            raise ValueError('CBOR proof nesting is too deep.')
        initial = read(1)[0]
        kind, length = divmod(initial, 32)
        if 24 <= length <= 27:
            length = int.from_bytes(read(1 << (length - 24)), 'big')
        elif length > 23:
            raise ValueError('Unsupported CBOR proof encoding.')
        if kind == 0:
            return length
        if kind == 1:
            return -1 - length
        if kind == 2:
            return read(length)
        if kind == 3:
            return read(length).decode('utf-8')
        if kind == 4:
            return [item(depth + 1) for _ in range(length)]
        if kind == 5:
            return {item(depth + 1): item(depth + 1) for _ in range(length)}
        if kind == 6:
            return item(depth + 1)
        return {20: False, 21: True}.get(length)

    result = item()
    if offset != len(data):
        raise ValueError('Unexpected data after the CBOR proof.')
    return result


def decode_transaction_id(cert_payload):
    certificate = cert_payload[0] if isinstance(cert_payload, list) else cert_payload
    proof = certificate.get('proof') or {}
    anchors = proof.get('anchors')
    if anchors:
        return anchors[0].rsplit(':', 1)[-1]
    transaction_id = certificate.get('transactionId') or proof.get('transactionId')
    if transaction_id:
        return transaction_id.rsplit(':', 1)[-1]

    proof_value = proof['proofValue']
    try:
        from lds_merkle_proof_2019.merkle_proof_2019 import MerkleProof2019
    except ImportError:
        pass
    else:
        try:
            return MerkleProof2019().decode(proof_value)['anchors'][0].rsplit(':', 1)[-1]
        except Exception:
            # Some versions of the optional library accept only specific proof encodings.
            pass

    decoded = _decode_cbor(_decode_base58btc(proof_value))
    return decoded['anchors'][0].rsplit(':', 1)[-1]


def _extract_with_reader(reader):
    names = reader.trailer['/Root'].get('/Names')
    if not names or '/EmbeddedFiles' not in names.get_object():
        return {}

    attachments = {}

    def visit(tree):
        tree = tree.get_object()
        entries = tree['/Names'] if '/Names' in tree else []
        for name, spec in zip(entries[::2], entries[1::2]):
            streams = spec.get_object()['/EF']
            stream = streams.get('/F') or streams['/UF']
            attachments[str(name)] = stream.get_object().get_data()
        for child in tree['/Kids'] if '/Kids' in tree else []:
            visit(child)

    visit(names.get_object()['/EmbeddedFiles'])
    return attachments


_PDF_TOKEN = re.compile(
    rb'%(?:[^\r\n]*)|<<|>>|\[|\]|\((?:\\[\s\S]|[^\\()])*\)|<[0-9a-fA-F\s]*>'
    rb'|/?[^\x00\t\n\f\r ()<>\[\]{}/%]+'
)
_PDF_OBJECT = re.compile(rb'(?m)^[ \t]*(\d+)[ \t]+(\d+)[ \t]+obj\b')
_PDF_STREAM = re.compile(rb'\bstream(?:\r\n|\n|\r)')


def _parse_pdf_value(source):
    offset = 0

    def next_token():
        nonlocal offset
        for match in _PDF_TOKEN.finditer(source, offset):
            offset = match.end()
            if not match[0].startswith(b'%'):
                return match[0]

    def read(depth=0):
        nonlocal offset
        value = next_token()
        if value is None or depth > 100:
            raise ValueError('Invalid PDF attachment structure.')
        if value in (b'<<', b'['):
            closing = b'>>' if value == b'<<' else b']'
            items = []
            while True:
                position = offset
                if next_token() == closing:
                    break
                offset = position
                items.append(read(depth + 1))
            if value == b'[':
                return items
            return dict(zip(items[::2], items[1::2]))
        if value.isdigit():
            position = offset
            generation = next_token()
            if generation and generation.isdigit() and next_token() == b'R':
                return int(value), int(generation)
            offset = position
        return value

    return read()


def _pdf_file_name(token):
    if token.startswith(b'<'):
        value = bytes.fromhex(token[1:-1].decode('ascii'))
    else:
        def unescape(match):
            escape = match[1]
            if escape[:1] in b'01234567':
                return bytes((int(escape, 8) % 256,))
            return {b'n': b'\n', b'r': b'\r', b't': b'\t', b'b': b'\b', b'f': b'\f',
                    b'\n': b'', b'\r': b'', b'\r\n': b''}.get(escape, escape)

        value = re.sub(rb'\\([0-7]{1,3}|\r\n|[\s\S])', unescape, token[1:-1])
    if value.startswith(b'\xfe\xff'):
        return value[2:].decode('utf-16-be')
    return value.decode('utf-8', errors='replace')


def _extract_embedded_files(data):
    data = memoryview(data)
    objects = {tuple(map(int, match.groups())): data[match.end():] for match in _PDF_OBJECT.finditer(data)}

    def resolve(value):
        if isinstance(value, tuple):
            return _parse_pdf_value(objects[value])
        return value

    def stream(reference):
        source = objects[reference]
        attributes = _parse_pdf_value(source)
        marker = _PDF_STREAM.search(source)
        size = int(resolve(attributes[b'/Length']))
        value = source[marker.end():marker.end() + size]
        if len(value) != size:
            raise ValueError('Truncated PDF attachment.')
        compression = attributes.get(b'/Filter')
        if compression in (b'/FlateDecode', [b'/FlateDecode']):
            return zlib.decompress(value)
        if compression:
            raise ValueError('Unsupported PDF attachment compression.')
        return bytes(value)

    # PDF generators can put the catalog and file specifications into object streams.
    for reference, source in list(objects.items()):
        if not re.match(rb'\s*<<(?:(?!>>)[\s\S])*?/Type\s*/ObjStm\b', source):
            continue
        attributes = resolve(reference)
        expanded = stream(reference)
        first = int(attributes[b'/First'])
        offsets = list(map(int, expanded[:first].split()))
        expanded = memoryview(expanded)
        for obj_id, offset in zip(offsets[::2], offsets[1::2]):
            objects[obj_id, 0] = expanded[first + offset:]

    attachments = {}
    visited = set()

    def visit(value):
        if isinstance(value, tuple):
            if value in visited:
                return
            visited.add(value)
        tree = resolve(value)
        for child in resolve(tree.get(b'/Kids', [])):
            visit(child)
        entries = resolve(tree.get(b'/Names', []))
        for name, spec in zip(entries[::2], entries[1::2]):
            embedded = resolve(resolve(spec).get(b'/EF', {}))
            reference = embedded.get(b'/F') or embedded.get(b'/UF')
            if reference:
                attachments[_pdf_file_name(name)] = stream(reference)

    for reference, source in objects.items():
        if re.match(rb'\s*<<(?:(?!endobj|stream)[\s\S])*?/Type\s*/Catalog\b', source):
            names = resolve(resolve(reference).get(b'/Names', {}))
            if b'/EmbeddedFiles' in names:
                visit(names[b'/EmbeddedFiles'])
    return attachments


def extract_pdf_attachments(pdf_path):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            PdfReader = None

    with open(pdf_path, 'rb') as pdf:
        if PdfReader is not None:
            return _extract_with_reader(PdfReader(pdf))
        return _extract_embedded_files(pdf.read())
