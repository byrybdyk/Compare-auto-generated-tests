import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from checks.corpus.manifest import validate_manifest


FIXTURE = Path(__file__).parent / "fixtures" / "neutral"


class CorpusManifestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "neutral"
        shutil.copytree(FIXTURE, self.root)
        self.path = self.root / "manifest.json"
        self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def save(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def test_valid_fixture_measures_every_cell_without_providers(self):
        measurements = validate_manifest(self.path)
        self.assertEqual(measurements["purpose"], "synthetic")
        self.assertEqual(len(measurements["request_bytes"]), 4)
        self.assertLess(measurements["request_bytes"]["A/Short"], measurements["request_bytes"]["A/Full"])

    def test_changed_file_is_rejected(self):
        (self.root / self.data["buggy"]["sources"][0]["path"]).write_text("different")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            validate_manifest(self.path)

    def test_context_must_select_buggy_snapshots(self):
        self.data["context"]["sources"] = [self.data["fixed"]["sources"][0]["path"]]
        self.save()
        with self.assertRaisesRegex(ValueError, "Buggy"):
            validate_manifest(self.path)

    def test_requirements_cannot_duplicate_fixed_or_regression_material(self):
        for reference in (self.data["fixed"]["sources"][0], self.data["regression"]["source"]):
            self.data["requirements"]["Full"] = reference
            self.save()
            with self.assertRaisesRegex(ValueError, "requirements"):
                validate_manifest(self.path)

    def test_measurement_counts_json_escaping_and_utf8_bytes_separately(self):
        original = validate_manifest(self.path)
        reference = self.data["buggy"]["sources"][0]
        path = self.root / reference["path"]
        source = path.read_bytes() + "é".encode()
        path.write_bytes(source)
        reference["sha256"] = hashlib.sha256(source).hexdigest()
        self.save()
        changed = validate_manifest(self.path)
        self.assertEqual(changed["context_utf8_bytes"] - original["context_utf8_bytes"], 2)
        self.assertEqual(changed["request_bytes"]["A/Full"] - original["request_bytes"]["A/Full"], 6)

    def test_unsafe_path_is_rejected_even_with_a_matching_hash(self):
        reference = self.data["requirements"]["Full"]
        path = self.root.parent / "outside.txt"
        path.write_text("outside")
        reference.update(path="../outside.txt", sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.save()
        with self.assertRaisesRegex(ValueError, "path"):
            validate_manifest(self.path)

    def test_one_extra_utf8_byte_in_payload_is_rejected_without_truncating(self):
        measurements = validate_manifest(self.path)
        room = measurements["gateway_limit_bytes"] - max(measurements["request_bytes"].values())
        reference = self.data["buggy"]["sources"][0]
        path = self.root / reference["path"]
        original = path.read_bytes()
        for extra in (0, 1):
            payload = original + b"x" * (room + extra)
            path.write_bytes(payload)
            reference["sha256"] = hashlib.sha256(payload).hexdigest()
            self.save()
            if extra == 0:
                self.assertEqual(max(validate_manifest(self.path)["request_bytes"].values()), 32768)
            else:
                with self.assertRaisesRegex(ValueError, "32769"):
                    validate_manifest(self.path)
                self.assertEqual(path.read_bytes(), payload)

    def test_duplicate_revision_and_unverified_regression_are_invalid(self):
        original = copy.deepcopy(self.data)
        self.data["fixed"]["commit"] = self.data["buggy"]["commit"]
        self.save()
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_manifest(self.path)
        self.data = original
        self.data["regression"]["fixed"] = "UNKNOWN"
        self.save()
        with self.assertRaisesRegex(ValueError, "regression"):
            validate_manifest(self.path)
