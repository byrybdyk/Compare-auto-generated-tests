"""Verify the offline #69 draft against Git and the current scientific analyzer."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

from app import codex_provider, protocol_v2, seed_plan, technical_execution
from checks.ac_analysis import (
    PROTOCOL_METRICS, UNKNOWN, _protocol_design, _scientific_rows, analyze,
)
from runner import evaluator_v2
from tests.test_ac_analysis import protocol_fixture


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "checks/generation-4-admission/methodology-candidate-69.json"
V1 = technical_execution.SCIENTIFIC_V1
V2 = technical_execution.SCIENTIFIC_V2


def verify_manifest(repository, draft, check):
    source = draft["source"]
    git = ["git", "-C", str(repository), "cat-file", "blob"]
    commits = [source[key] for key in ("candidate_sha", "offline_admission_candidate_sha", "tested_regression_sha")]
    for path, digest in source["git_blob_sha256"].items():
        for commit in commits:
            blob = subprocess.check_output([*git, f"{commit}:{path}"])
            check.assertEqual(sha256(blob).hexdigest(), digest, f"{commit}:{path}")
        checkout = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check.assertEqual(sha256(checkout).hexdigest(), digest, f"executed checkout: {path}")
    check.assertEqual(draft["status"], "draft-unapproved")
    check.assertEqual(draft["freeze"], {"date": None, "owner_approval": None})
    check.assertEqual(draft["admission"]["status"], "pending")
    check.assertIsNone(draft["admission"]["approved_route"])
    check.assertIsNone(draft["admission"]["reviewed_evidence"])
    check.assertIsNone(draft["corpus"]["approved_corpus_sha256"])
    check.assertIsNone(draft["design"]["owner_approved_analysis_profile_rule"])
    check.assertIsNone(draft["environment"]["approved_runtime_passport"])
    check.assertIsNone(draft["seeds"]["scientific_master_seed"])
    versions = draft["versions"]
    check.assertEqual(versions["protocol"], protocol_v2.ACCUMULATED_PROTOCOL)
    check.assertEqual(versions["prompt"], protocol_v2.ACCUMULATED_PROMPT)
    check.assertEqual(versions["artifact_schema"], protocol_v2.ACCUMULATED_ARTIFACT)
    check.assertEqual(versions["default_technical_classification"], protocol_v2.ACCUMULATED_EXECUTION)
    check.assertEqual(versions["artifact_utf8_bytes"], protocol_v2.ACCUMULATED_MAX_ARTIFACT_BYTES)
    check.assertEqual(versions["gateway_request_bytes"], codex_provider.MAX_GATEWAY_REQUEST_BYTES)
    check.assertEqual(versions["gateway_events_bytes"], codex_provider.MAX_GATEWAY_EVENT_BYTES)
    for method, prompt in protocol_v2.ACCUMULATED_PROMPTS.items():
        check.assertEqual(versions["prompt_utf8_sha256"][method], sha256(prompt.encode("utf-8")).hexdigest())
        schema = protocol_v2.response_schema(method, protocol_v2.ACCUMULATED_ARTIFACT)
        check.assertEqual(versions["canonical_schema_sha256"][method], protocol_v2.content_hash(schema))
    check.assertEqual(draft["provider"]["model"], codex_provider.MODEL)
    check.assertEqual(draft["seeds"]["plan_version"], seed_plan.VERSION)
    search = draft["hypothesis_search"]
    check.assertEqual(search["schedule"], evaluator_v2.PROPERTY_SCHEDULE)
    check.assertEqual(search["chunk_examples"], evaluator_v2.PROPERTY_CHUNK)
    check.assertEqual(search["max_examples_per_property_per_phase"], evaluator_v2.PROPERTY_EXAMPLES)
    check.assertEqual(search["replay_limit_per_property"], technical_execution.SCIENTIFIC_REPLAY_LIMIT)
    check.assertFalse(search["force_exploration_reserve"])
    check.assertEqual(draft["budget"]["T_seconds"], 120)
    check.assertEqual(draft["budget"]["Buggy"], draft["budget"]["Fixed"])
    check.assertTrue(draft["budget"]["independent_revision_deadlines"])
    for key in ("candidate_execution_order_by_method", "candidate_classification_version_by_method"):
        check.assertEqual(draft["design"][key], {"A": V1, "C": V2})
    check.assertEqual(draft["design"]["current_analyzer_execution_order"], V1)
    check.assertEqual(draft["design"]["model_requests_per_cell"], 1)


def synthetic_cohort(root):
    data = protocol_fixture()
    fixtures = root / "pairs"
    shutil.copytree(ROOT / "checks/corpus/fixtures/neutral", fixtures)
    pair = json.loads((fixtures / "manifest.json").read_text(encoding="utf-8"))
    entries, digests = [], {}
    for index, (defect, name) in enumerate(data.pop("defect_classes").items(), 1):
        manifest = fixtures / f"{defect}.json"
        pair.update(id=defect, defect_class=name, purpose="bugsinpy-candidate", bugsinpy={
            "project": "test-catalog", "bug_id": index, "catalog_commit": "a" * 40, "catalog_python": "3.7.17",
        })
        manifest.write_text(json.dumps(pair), encoding="utf-8")
        digests[defect] = sha256(manifest.read_bytes()).hexdigest()
        entries.append(dict(action="include", id=defect, manifest=f"pairs/{defect}.json", reason="synthetic validation"))
    catalog = root / "corpus.json"
    catalog.write_text(json.dumps(dict(schema_version=1, technical=[], pilot=[], scientific=entries)), encoding="utf-8")
    digest = sha256(catalog.read_bytes()).hexdigest()
    data.update(purpose="scientific", corpus_sha256=digest)
    for row in data["runs"]:
        row.update(provider="Codex", generation_profile="experiment", protocol_version="generation-4",
                   execution_order=V1, defect_manifest_sha256=digests[row["defect"]])
        if (row["defect"], row["method"], row["requirements"]) == ("fixture-29", "C", "Full"):
            row.update(dict.fromkeys(PROTOCOL_METRICS, UNKNOWN), quota_affected=True)
    return data, {"corpus": catalog, "frozen_sha256": digest}


def verify_cohorts(root, draft, check):
    v1, options = synthetic_cohort(root)
    runs = v1["runs"]
    keys = {tuple(row[field] for field in draft["design"]["key"]) for row in runs}
    check.assertEqual(len(keys), len(runs))
    check.assertEqual(len(keys), draft["design"]["planned_runs"])
    check.assertEqual(len(keys), draft["design"]["planned_model_requests"])
    result = analyze(v1, **options)
    check.assertEqual(result["selection"]["eligible_runs"], 360)
    check.assertEqual(result["matrix"]["missing_runs"], 0)
    check.assertEqual((result["draws"], result["seed"], result["confidence"]), (10000, 74113, 0.95))
    check.assertEqual(draft["analysis"]["H1"]["minimum_advantage"], result["hypotheses"]["H1"]["minimum_advantage"])
    check.assertEqual(draft["analysis"]["H1"]["maximum_F"], result["hypotheses"]["H1"]["maximum_risk"])
    check.assertEqual(draft["analysis"]["H2"]["minimum_advantage"], result["hypotheses"]["H2"]["minimum_advantage"])
    for metric in PROTOCOL_METRICS:
        primary = result["main"]["conditions"]["C/Full"][metric]
        sensitivity = result["excluding_quota"]["conditions"]["C/Full"][metric]
        check.assertEqual((primary["unknown_runs"], primary["quota_affected_runs"], primary["planned_runs"]), (3, 3, 90))
        check.assertEqual((sensitivity["excluded_runs"], sensitivity["empty_cells"], sensitivity["retained_runs"]),
                          (3, 1, 87))
        check.assertLess(primary["lower"], primary["upper"])
        check.assertIsNotNone(primary["lower_interval95"])

    with check.assertRaisesRegex(ValueError, "duplicate planned repeat"):
        analyze({**v1, "runs": [*runs, runs[0]]}, **options)
    omission = {**v1, "runs": runs[1:]}
    with check.assertRaisesRegex(ValueError, "incomplete protocol cohort"):
        analyze(omission, **options)
    interim = analyze(omission, allow_incomplete=True, **options)
    check.assertEqual(interim["matrix"]["missing_runs"], 1)
    check.assertEqual(interim["main"]["conditions"]["A/Full"]["D"]["unknown_runs"], 1)
    check.assertEqual(interim["hypotheses"]["H1"]["statistical_decision"], "indeterminate")

    mixed = deepcopy(v1)
    for row in mixed["runs"]:
        row["execution_order"] = draft["design"]["candidate_execution_order_by_method"][row["method"]]
    original = deepcopy(mixed["runs"])
    with check.assertRaisesRegex(ValueError, "requires scientific-generation-4-v1"):
        analyze({**mixed, "execution_order": V2}, **options)
    with check.assertRaisesRegex(ValueError, "incomplete protocol cohort"):
        analyze(mixed, **options)
    # Inspect the filter and matrix before the mixed cohort reaches inference.
    retained, classes, selection = _scientific_rows(
        mixed["runs"], options["corpus"], options["frozen_sha256"], mixed["corpus_sha256"],
    )
    check.assertEqual(selection["eligible_runs"], 180)
    check.assertEqual(selection["excluded_runs"], 180)
    check.assertEqual(selection["exclusion_counts"]["execution_order"], 180)
    check.assertEqual(retained, [row for row in original if row["method"] == "A"])
    planned, planned_counts = _protocol_design(original, classes)
    check.assertEqual(planned_counts["missing_runs"], 0)
    for row in planned:
        key = tuple(row[field] for field in draft["design"]["key"])
        check.assertIn(key, keys)
    with check.assertRaisesRegex(ValueError, "duplicate planned repeat"):
        _protocol_design([*original, original[-1]], classes)
    omitted, omission_counts = _protocol_design(original[:-1], classes)
    check.assertEqual(omission_counts["missing_runs"], 1)
    check.assertEqual(omitted[-1]["method"], "C")
    check.assertTrue(omitted[-1]["missing"])
    check.assertTrue(all(omitted[-1][metric] == UNKNOWN for metric in PROTOCOL_METRICS))
    matrix, counts = _protocol_design(retained, classes)
    check.assertEqual((counts["planned_runs"], counts["observed_runs"], counts["missing_runs"]), (360, 180, 180))
    check.assertTrue(all(row["method"] == "C" and all(row[m] == UNKNOWN for m in PROTOCOL_METRICS)
                         for row in matrix if row["missing"]))
    check.assertEqual(mixed["runs"], original)
    check.assertEqual(sum(row["quota_affected"] and row["D"] == UNKNOWN for row in mixed["runs"]), 3)
    return {
        "v1": {"eligible": 360, "duplicate": "rejected", "omission": "rejected in strict mode",
               "explicit_unknown_quota_runs": 3, "quota_sensitivity_empty_cells": 1},
        "mixed": {"unique_keys": 360, "eligible": 180, "excluded_by_execution_order": 180,
                  "missing_slots": 180, "duplicate_key": "rejected by matrix validation",
                  "omitted_key": "represented as UNKNOWN by matrix validation",
                  "strict": "rejected", "inference": "not run"},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-repo", type=Path, default=ROOT, help="repository containing the three pinned Git commits")
    options = parser.parse_args()
    draft = json.loads(MANIFEST.read_text(encoding="utf-8"))
    check = TestCase()
    verify_manifest(options.git_repo, draft, check)
    with TemporaryDirectory() as directory:
        counts = verify_cohorts(Path(directory), draft, check)
    print(json.dumps({"verified_source_files": len(draft["source"]["git_blob_sha256"]), **counts}, indent=2))


if __name__ == "__main__":
    main()
