import hashlib
import io
import json
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from app.archive import write_json_member


class ArchiveTests(unittest.TestCase):
    def test_hash_covers_the_exact_json_member_across_buffer_flushes(self):
        body = [{'observation': number, 'text': 'контрпример'} for number in range(5000)]
        archive = io.BytesIO()
        with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as bundle:
            digest = write_json_member(bundle, 'primary.json', body)
        with ZipFile(archive) as bundle:
            member = bundle.read('primary.json')
        self.assertEqual(json.loads(member), body)
        self.assertEqual(digest, hashlib.sha256(member).hexdigest())
