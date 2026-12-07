import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from checks.ac_analysis import CONDITIONS, analyze


def fixture():
    rows = []
    for defect, defect_class, count in (("x", "edge", 1), ("y", "state", 3)):
        for method, requirements in CONDITIONS:
            for repeat in range(1, count + 1):
                rows.append(dict(
                    defect=defect, defect_class=defect_class, repeat=repeat,
                    method=method, requirements=requirements, quota_affected=False,
                    D=int(method == "C" or (defect == "x" and requirements == "Full")),
                    F=0,
                ))
    return {"purpose": "synthetic", "runs": rows}


class AnalysisTests(unittest.TestCase):
    def test_defects_have_equal_weight_and_bootstrap_is_reproducible(self):
        data = fixture()
        result = analyze(data, draws=20, seed=13)
        self.assertEqual(result, analyze(data, draws=20, seed=13))
        data["runs"].reverse()
        self.assertEqual(result, analyze(data, draws=20, seed=13))
        main = result["main"]
        self.assertEqual(main["conditions"]["A/Full"]["D"]["defined"], 0.5)
        self.assertEqual(main["contrasts"]["C/Full-A/Full"]["D"]["defined"], 0.5)
        self.assertEqual(main["contrasts"]["A/Full-A/Short"]["D"]["paired_defects"], 2)
        self.assertEqual(result["by_defect_class"]["edge"]["conditions"]["A/Full"]["D"]["defined"], 1)

    def test_unknown_bounds_for_paired_difference_and_quota_sensitivity(self):
        data = fixture()
        data["runs"][0].update(D="UNKNOWN", F="UNKNOWN", quota_affected=True)
        result = analyze(data, draws=20, seed=13)
        main = result["main"]
        d = main["contrasts"]["C/Full-A/Full"]["D"]
        self.assertEqual((d["lower"], d["defined"], d["upper"]), (0.5, 1, 1))
        self.assertEqual(d["paired_defects"], 1)
        self.assertEqual((d["unknown_as_zero"], d["unknown_as_one"]), (1, 0.5))
        f = main["conditions"]["A/Full"]["F"]
        self.assertEqual((f["unknown_runs"], f["upper"]), (1, 0.5))
        self.assertEqual(result["excluding_quota"]["conditions"]["A/Full"]["D"]["excluded_runs"], 1)
        self.assertEqual(result["excluding_quota"]["contrasts"]["C/Full-A/Full"]["D"]["bounded_defects"], 1)

    def test_all_unknown_and_quota_removal_have_different_coverage(self):
        data = fixture()
        for row in data["runs"]:
            row.update(D="UNKNOWN", F="UNKNOWN", quota_affected=True)
        result = analyze(data, draws=20)
        for metric in ("D", "F"):
            main = result["main"]["conditions"]["C/Full"][metric]
            self.assertEqual((main["lower"], main["defined"], main["upper"]), (0, None, 1))
            self.assertEqual((main["defined_run_coverage"], main["defined_defect_coverage"]), (0, 0))
            contrast = result["main"]["contrasts"]["C/Full-A/Full"][metric]
            self.assertEqual((contrast["lower"], contrast["defined"], contrast["upper"]), (-1, None, 1))
            self.assertEqual((contrast["bounded_defects"], contrast["paired_defects"]), (2, 0))
            self.assertIsNone(contrast["bootstrap_interval"])
            filtered = result["excluding_quota"]["conditions"]["C/Full"][metric]
            self.assertEqual((filtered["retained_runs"], filtered["excluded_runs"]), (0, 4))
            self.assertIsNone(filtered["lower"])
            self.assertIsNone(filtered["defined_run_coverage"])

    def test_missing_pairs_and_unequal_repeat_counts_are_explicit(self):
        data = fixture()
        data["runs"] = [
            row for row in data["runs"]
            if not (row["method"] == "A" and row["requirements"] == "Full" and row["defect"] == "x")
            and not (row["method"] == "C" and row["requirements"] == "Full"
                     and row["defect"] == "y" and row["repeat"] > 1)
            and row["requirements"] != "Short"
        ]
        main = analyze(data, draws=20, allow_incomplete=True)["main"]
        self.assertEqual(main["conditions"]["A/Full"]["D"]["missing_defects"], 1)
        self.assertEqual(main["per_defect"]["A/Full"]["y"]["D"]["retained_runs"], 3)
        self.assertEqual(main["per_defect"]["C/Full"]["y"]["D"]["retained_runs"], 1)
        for label, count in (("C/Full-A/Full", 1), ("C/Short-A/Short", 0)):
            contrast = main["contrasts"][label]["D"]
            self.assertEqual(contrast["paired_defects"], count)
            self.assertEqual(contrast["defined"], 1 if count else None)
            self.assertIsNone(contrast["bootstrap_interval"])

    def test_confidence_is_configurable_and_validated(self):
        data = fixture()
        narrow = analyze(data, confidence=0.50, draws=31, seed=17)
        wide = analyze(data, confidence=0.95, draws=31, seed=17)
        narrow_d = narrow["main"]["contrasts"]["C/Full-A/Full"]["D"]
        wide_d = wide["main"]["contrasts"]["C/Full-A/Full"]["D"]
        self.assertGreaterEqual(narrow_d["bootstrap_interval"][0], wide_d["interval95"][0])
        self.assertLessEqual(narrow_d["bootstrap_interval"][1], wide_d["interval95"][1])
        self.assertNotIn("interval95", narrow_d)
        for confidence in (0, 1, float("nan")):
            with self.assertRaisesRegex(ValueError, "confidence"):
                analyze(data, confidence=confidence)

    def test_scientific_filter_requires_real_provider_experiment_and_catalog_membership(self):
        data = fixture()
        data["purpose"] = "scientific"
        admitted = [dict(row, provider="Codex", generation_profile="experiment")
                    for row in data["runs"] if row["defect"] == "x"]
        data["runs"] = admitted + [
            dict(admitted[0], **changes) for changes in (
                {"provider": "Mock"}, {"provider": None}, {"generation_profile": "pilot"},
                {"generation_profile": "technical"}, {"generation_profile": None},
                {"defect": "youtube-dl-1"}, {"defect": "neutral-scale"},
            )
        ]
        with self.assertRaisesRegex(ValueError, "no eligible rows"):
            analyze(data, draws=20)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            neutral = Path(__file__).resolve().parents[1] / "checks/corpus/fixtures/neutral"
            shutil.copytree(neutral, root / "fixture")
            manifest = root / "fixture/manifest.json"
            pair = json.loads(manifest.read_text(encoding="utf-8"))
            pair.update(id="x", purpose="bugsinpy-candidate", bugsinpy={
                "project": "test-catalog", "bug_id": 1, "catalog_commit": "a" * 40, "catalog_python": "3.7.17",
            })
            manifest.write_text(json.dumps(pair), encoding="utf-8")
            corpus = root / "corpus.json"
            corpus.write_text(json.dumps({
                "schema_version": 1, "technical": [], "pilot": [],
                "scientific": [{"action": "include", "id": "x", "manifest": "fixture/manifest.json",
                                "reason": "Exercise software selection with a synthetic catalog"}],
            }), encoding="utf-8")
            result = analyze(data, draws=20, corpus=corpus)
        self.assertEqual(result["selection"]["eligible_runs"], 4)
        self.assertEqual(result["selection"]["exclusion_counts"], {"provider": 2, "profile": 3, "corpus": 2})

    def test_bootstrap_preserves_paired_differences(self):
        data = fixture()
        for row in data["runs"]:
            row["D"] = int(row["defect"] == "x")
        d = analyze(data, draws=20)["main"]["contrasts"]["C/Full-A/Full"]["D"]
        self.assertEqual(d["interval95"], [0, 0])

    def test_incomplete_or_duplicate_design_and_non_scientific_inputs_are_rejected(self):
        duplicate = fixture()
        duplicate["runs"].append(duplicate["runs"][0])
        missing = fixture()
        missing["runs"].pop()
        method_b = fixture()
        method_b["runs"][0]["method"] = "B"
        technical = fixture()
        technical["purpose"] = "technical"
        for data in (duplicate, missing, method_b, technical):
            with self.subTest(data=data), self.assertRaises(ValueError):
                analyze(data, draws=20)

    def test_command_exports_labeled_json_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "runs.json"
            table = Path(directory) / "results.csv"
            report = Path(directory) / "results.json"
            source.write_text(json.dumps(fixture()), encoding="utf-8")
            command = [
                sys.executable, "-m", "checks.ac_analysis", str(source),
                "--draws", "20", "--csv", str(table), "--confidence", "0.9",
            ]
            output = subprocess.check_output(command)
            self.assertEqual(json.loads(output)["status"], "preliminary")
            original_csv = table.read_bytes()
            subprocess.check_call([*command, "--json", str(report)])
            self.assertEqual(json.loads(report.read_bytes()), json.loads(output))
            self.assertEqual(table.read_bytes(), original_csv)
            with table.open(encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
                row = rows[0]
            self.assertEqual(
                (row["purpose"], row["analysis"], row["label"], row["metric"], row["defined"]),
                ("synthetic", "main", "A/Full", "D", "0.5"),
            )
            self.assertEqual(row["confidence"], "0.9")
            self.assertTrue(any(row["kind"] == "per_defect" and row["defect"] == "x" for row in rows))
