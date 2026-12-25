"""Write response data and hash the exact uncompressed ZIP member bytes."""

import json
from functools import partial
from hashlib import sha256
from tempfile import TemporaryFile

from fastapi.responses import StreamingResponse

CHUNK_SIZE = 64 * 1024


RECOMPUTE_SCRIPT = b"""import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'analysis'))
from app.reporting import build_report

primary = json.loads((root / 'primary.json').read_text(encoding='utf-8'))
print(json.dumps(build_report(primary['records'], now=primary['captured_at']), sort_keys=True))
"""


def write_json(output, value):
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    buffer = bytearray()
    for token in encoder.iterencode(value):
        buffer.extend(token.encode('utf-8'))
        if len(buffer) >= CHUNK_SIZE:
            output.write(buffer)
            buffer.clear()
    if buffer:
        output.write(buffer)


def write_member(bundle, name, write):
    digest = sha256()
    with bundle.open(name, 'w', force_zip64=True) as member:
        class Output:
            def write(self, data):
                digest.update(data)
                member.write(data)

        write(Output())
    return digest.hexdigest()


def write_json_member(bundle, name, value):
    return write_member(bundle, name, lambda output: write_json(output, value))


class TemporaryResponse(StreamingResponse):
    def __init__(self, write, media_type, headers=None):
        file = TemporaryFile(mode='w+b')
        try:
            write(file)
            size = file.tell()
            file.seek(0)
            super().__init__(iter(partial(file.read, CHUNK_SIZE), b''), media_type=media_type,
                             headers={**(headers or {}), 'Content-Length': str(size)})
        except BaseException:
            file.close()
            raise
        self.file = file

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.file.close()
