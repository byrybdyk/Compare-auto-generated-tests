import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.pilot_targets import TARGETS
from checks.corpus.catalog import validate_catalog
from checks.corpus.manifest import model_input, validate_manifest


FIXTURE = Path(__file__).parent / "fixtures" / "neutral"
ROOT = Path(__file__).resolve().parents[2]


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

    def test_fixed_bytes_cannot_be_relabelled_as_buggy(self):
        source = self.data["buggy"]["sources"][0]
        fixed = self.data["fixed"]["sources"][0]
        shutil.copyfile(self.root / fixed["path"], self.root / source["path"])
        source["sha256"] = fixed["sha256"]
        self.save()
        with self.assertRaisesRegex(ValueError, "Fixed"):
            model_input(self.path, "Full")

    def test_patch_cannot_be_exported_as_requirements(self):
        reference = self.data["requirements"]["Short"]
        patch = self.root / "fix.patch"
        shutil.copyfile(self.root / reference["path"], patch)
        self.data["patches"] = [dict(reference, path=patch.name)]
        self.save()
        with self.assertRaisesRegex(ValueError, "requirements"):
            model_input(self.path, "Short")

    def test_catalog_records_exclusion_and_replacement_within_group(self):
        path = self.root.parent / "corpus.json"
        decision = {
            "id": self.data["id"], "manifest": "neutral/manifest.json",
            "action": "include", "reason": "Exercise catalog decisions",
        }
        replacement = dict(self.data, id="replacement")
        (self.root / "replacement.json").write_text(json.dumps(replacement), encoding="utf-8")
        replace = dict(decision, action="replace", id="replacement", replaces=self.data["id"],
                       manifest="neutral/replacement.json")
        exclude = {"id": "replacement", "action": "exclude", "reason": "Exercise exclusion"}
        catalog = {"schema_version": 1, "technical": [decision, replace, exclude],
                   "pilot": [], "scientific": []}
        path.write_text(json.dumps(catalog), encoding="utf-8")
        self.assertEqual(validate_catalog(path)["technical"], [])
        catalog.update(technical=[], scientific=[decision])
        path.write_text(json.dumps(catalog), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "purpose"):
            validate_catalog(path)

    def test_pilot_catalog_and_web_context_agree(self):
        catalog = validate_catalog(ROOT / "corpus.json")
        self.assertEqual(catalog["pilot"], ["youtube-dl-1"])
        self.assertEqual(catalog["scientific"], [])
        pilot = ROOT / "pilots" / "youtube-dl-1"
        for variant in ("Full", "Short"):
            material = model_input(pilot / "manifest.json", variant)
            self.assertEqual(material, {
                "target": TARGETS["youtube-dl-1"],
                "context": (pilot / "buggy-context.txt").read_text(encoding="utf-8"),
                "requirements": (pilot / f"{variant.lower()}.txt").read_text(encoding="utf-8"),
            })
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        copies = [line.split()[1:-1] for line in dockerfile.splitlines()
                  if line.startswith("COPY ") and line.endswith(" /pilot/")]
        self.assertEqual(copies, [[
            "pilots/youtube-dl-1/buggy-context.txt", "pilots/youtube-dl-1/full.txt", "pilots/youtube-dl-1/short.txt",
        ]])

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
