import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from app.archive import RECOMPUTE_SCRIPT, write_json_member
from app.reporting import build_report


class ArchiveTests(unittest.TestCase):
    def test_recompute_with_unicode_data_and_non_utf8_stdout(self):
        record = {
            'id': 'run', 'status': 'COMPLETED', 'attempts': 1,
            'settings': {'methods': ['A'], 'requirements': ['Full'], 'defect': '\u8336'},
            'events': [],
        }
        with TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / 'recompute.py'
            script.write_bytes(RECOMPUTE_SCRIPT)
            (root / 'primary.json').write_text(
                json.dumps({'captured_at': 0, 'records': [record]}), encoding='utf-8',
            )
            result = subprocess.run(
                [sys.executable, '-B', str(script)],
                env={**os.environ, 'PYTHONIOENCODING': 'cp1252',
                     'PYTHONPATH': str(Path(__file__).resolve().parents[1])},
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
            self.assertEqual(json.loads(result.stdout), build_report([record], now=0))

    def test_hash_covers_the_exact_json_member_across_buffer_flushes(self):
        body = [{'observation': number, 'text': 'контрпример'} for number in range(5000)]
        archive = io.BytesIO()
        with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as bundle:
            digest = write_json_member(bundle, 'primary.json', body)
        with ZipFile(archive) as bundle:
            member = bundle.read('primary.json')
        self.assertEqual(json.loads(member), body)
        self.assertEqual(digest, hashlib.sha256(member).hexdigest())
