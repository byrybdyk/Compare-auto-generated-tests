import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from checks.ac_analysis import CONDITIONS, analyze


def protocol_fixture():
    classes = {f"fixture-{index:02}": "edge" if index < 15 else "state" for index in range(30)}
    return {
        "purpose": "synthetic", "execution_order": "scientific-generation-4-v1",
        "defect_classes": classes, "session_status": "completed",
        "runs": [
            dict(defect=defect, method=method, requirements=requirements, repeat=repeat,
                 D=int(method == "C" and requirements == "Full" and index < 24),
                 F=int(index == 0 and repeat == 1), F_all=int(index == 0 and repeat == 1),
                 quota_affected=False)
            for index, defect in enumerate(classes)
            for method, requirements in CONDITIONS for repeat in range(1, 4)
        ],
    }


class ProtocolAnalysisTests(unittest.TestCase):
    def test_full_matrix_and_zero_events(self):
        data = protocol_fixture()
        result = analyze(data)
        self.assertEqual(result["matrix"]["observed_runs"], 360)
        self.assertEqual(result["hypotheses"]["H1"]["statistical_decision"], "confirmed")
        self.assertEqual(result["hypotheses"]["H2"]["statistical_decision"], "indeterminate")
        for row in data["runs"]:
            row.update(F=0, F_all=0)
        result = analyze(data)
        self.assertTrue(result["hypotheses"]["H1"]["corpus_threshold_met"])
        self.assertEqual(result["hypotheses"]["H1"]["statistical_decision"], "indeterminate")

    def test_interim_design_keeps_missing_slots_and_unknown_in_denominators(self):
        data = protocol_fixture()
        missing_defect = "fixture-29"
        data["runs"] = [row for row in data["runs"] if row["defect"] != missing_defect]
        for row in data["runs"]:
            if row["defect"] == "fixture-00" and row["method"] == "C" and row["requirements"] == "Full":
                row.update(D="UNKNOWN", F="UNKNOWN", F_all="UNKNOWN", quota_affected=True)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            analyze(data)
        result = analyze(data, allow_incomplete=True)
        self.assertEqual(result["matrix"]["missing_runs"], 12)
        self.assertEqual(result["hypotheses"]["H1"]["statistical_decision"], "indeterminate")
        main = result["main"]
        d = main["conditions"]["C/Full"]["D"]
        self.assertEqual((d["planned_runs"], d["unknown_runs"], d["defined_runs"]), (90, 6, 84))
        contrast = main["contrasts"]["C/Full-A/Full"]["D"]
        self.assertEqual((contrast["lower"], contrast["upper"]), (22 / 30, 25 / 30))
        filtered = result["excluding_quota"]["conditions"]["C/Full"]["D"]
        self.assertEqual((filtered["excluded_runs"], filtered["empty_cells"]), (3, 1))

    def test_h1_violation_with_zero_f_and_independent_h2_confirmation(self):
        data = protocol_fixture()
        for row in data["runs"]:
            row.update(
                D=int(row["method"] == "A" and row["requirements"] == "Full"
                      and row["defect"] != "fixture-00"),
                F=0, F_all=0,
            )
        result = analyze(data)
        self.assertEqual(result["hypotheses"]["H1"]["statistical_decision"], "not_confirmed")
        self.assertEqual(result["hypotheses"]["H2"]["statistical_decision"], "confirmed")

    def test_zero_confirmed_f_with_variable_unknown_does_not_confirm_risk(self):
        data = protocol_fixture()
        for row in data["runs"]:
            value = "UNKNOWN" if row["F"] == 1 else 0
            row.update(F=value, F_all=value)
        result = analyze(data)
        self.assertTrue(result["main"]["conditions"]["C/Full"]["F"]["upper_interval_usable"])
        self.assertEqual(result["hypotheses"]["H1"]["statistical_decision"], "indeterminate")

    def test_risk_alone_can_violate_h1_with_degenerate_advantage(self):
        data = protocol_fixture()
        for row in data["runs"]:
            is_c_full = (row["method"], row["requirements"]) == ("C", "Full")
            failure = int(is_c_full and row["defect"] != "fixture-00")
            row.update(D=int(is_c_full), F=failure, F_all=failure)
        result = analyze(data)
        d = result["main"]["contrasts"]["C/Full-A/Full"]["D"]
        self.assertEqual(d["lower_interval95"], [1, 1])
        self.assertFalse(d["lower_interval_usable"])
        h1 = result["hypotheses"]["H1"]
        self.assertTrue(h1["violated_under_all_unknown_assignments"])
        self.assertEqual(h1["statistical_decision"], "not_confirmed")

    def test_protocol_csv_and_json_are_reproducible_and_include_phase_coverage(self):
        data = protocol_fixture()
        row = next(row for row in data["runs"]
                   if row["method"] == "C" and row["requirements"] == "Full" and row["F"] == 0)
        row.update(replay_coverage=dict(saved=6, selected=5, completed=4, omitted=1,
                                        finding_properties=2, replay_properties=1,
                                        exploration_properties=3, exploration_checks=16),
                   replay_completed=False, exploration_completed=True, F_all="UNKNOWN")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, csv_path, json_path = (root / f"report.{suffix}" for suffix in ("input", "csv", "json"))
            source.write_text(json.dumps(data), encoding="utf-8")
            command = [sys.executable, "-m", "checks.ac_analysis", str(source),
                       "--csv", str(csv_path), "--json", str(json_path)]
            subprocess.check_call(command)
            first = (csv_path.read_bytes(), json_path.read_bytes())
            subprocess.check_call(command)
            self.assertEqual(first, (csv_path.read_bytes(), json_path.read_bytes()))
            result = json.loads(first[1])
            coverage = result["main"]["phase_coverage"]["C/Full"]
            self.assertEqual(coverage["completed_per_selected"], 0.8)
            self.assertEqual(coverage["completed_per_saved"], 4 / 6)
            self.assertEqual(coverage["exploration_checks"], 16)
            self.assertEqual(result["main"]["conditions"]["C/Full"]["F_all"]["unknown_runs"], 1)
            with csv_path.open(encoding="utf-8", newline="") as file:
                kinds = {row["kind"] for row in csv.DictReader(file)}
            self.assertTrue({"matrix", "hypothesis", "phase_coverage"} <= kinds)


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
        data = protocol_fixture()
        classes = data.pop("defect_classes")
        data["purpose"] = "scientific"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            neutral = Path(__file__).resolve().parents[1] / "checks/corpus/fixtures/neutral"
            shutil.copytree(neutral, root / "fixture")
            pair = json.loads((root / "fixture/manifest.json").read_text(encoding="utf-8"))
            entries, digests = [], {}
            for index, (defect, name) in enumerate(classes.items(), 1):
                manifest = root / "fixture" / f"{defect}.json"
                pair.update(id=defect, defect_class=name, purpose="bugsinpy-candidate", bugsinpy={
                    "project": "test-catalog", "bug_id": index, "catalog_commit": "a" * 40,
                    "catalog_python": "3.7.17",
                })
                manifest.write_text(json.dumps(pair), encoding="utf-8")
                digests[defect] = hashlib.sha256(manifest.read_bytes()).hexdigest()
                entries.append(dict(action="include", id=defect, manifest=f"fixture/{defect}.json",
                                    reason="Exercise selection with a synthetic catalog"))
            corpus = root / "corpus.json"
            corpus.write_text(json.dumps({
                "schema_version": 1, "technical": [], "pilot": [], "scientific": entries,
            }), encoding="utf-8")
            data["corpus_sha256"] = digest = hashlib.sha256(corpus.read_bytes()).hexdigest()
            kwargs = dict(corpus=corpus, frozen_sha256=digest)
            for row in data["runs"]:
                row.update(provider="Codex", generation_profile="experiment", protocol_version="generation-4",
                           execution_order=data["execution_order"], defect_manifest_sha256=digests[row["defect"]])
            first = data["runs"][0]
            data["runs"].extend(dict(first, **changes) for changes in (
                {"provider": "Mock"}, {"generation_profile": "pilot"}, {"generation_profile": "technical"},
                {"protocol_version": "0.1"}, {"execution_order": None}, {"defect": "youtube-dl-1"},
            ))
            result = analyze(data, **kwargs)
            self.assertEqual(result["selection"]["eligible_runs"], 360)
            self.assertEqual(result["selection"]["exclusion_counts"], {
                "provider": 1, "profile": 2, "execution_order": 1, "protocol_version": 1, "corpus": 1,
            })
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                analyze(data, corpus=corpus, frozen_sha256="0" * 64)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                analyze(dict(data, runs=[*data["runs"], first]), **kwargs)
            with self.assertRaisesRegex(ValueError, "requires scientific-generation-4-v1"):
                analyze(dict(data, execution_order=None), **kwargs)
            first["defect_manifest_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "pair manifest"):
                analyze(data, **kwargs)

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
