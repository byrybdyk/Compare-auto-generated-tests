import csv
import json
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
        f = main["conditions"]["A/Full"]["F"]
        self.assertEqual((f["unknown_runs"], f["upper"]), (1, 0.5))
        self.assertEqual(result["excluding_quota"]["conditions"]["A/Full"]["D"]["excluded_runs"], 1)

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
            source.write_text(json.dumps(fixture()), encoding="utf-8")
            output = subprocess.check_output([
                sys.executable, "-m", "checks.ac_analysis", str(source),
                "--draws", "20", "--csv", str(table),
            ])
            self.assertEqual(json.loads(output)["status"], "preliminary")
            with table.open(encoding="utf-8", newline="") as file:
                row = next(csv.DictReader(file))
            self.assertEqual(
                (row["purpose"], row["analysis"], row["label"], row["metric"], row["defined"]),
                ("synthetic", "main", "A/Full", "D", "0.5"),
            )
