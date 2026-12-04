"""Describe strict Replay capacity from the archived generation-4 event streams."""

import argparse
import csv
import hashlib
import json
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


def _wire_key(observation):
    # Keep the insertion order of typed keyword arguments, as in the evaluator.
    return json.dumps(observation["input"], separators=(",", ":"), ensure_ascii=False)


def summarize(events):
    search = next(event for event in events if event["stage"] == "phase_result" and event.get("phase") == "search")
    replay = []
    search_statuses = Counter()
    unique_inputs = defaultdict(set)
    findings = {}
    rechecks = Counter()
    for event in events:
        stage, phase = event["stage"], event.get("phase")
        if stage == "counterexample":
            findings[event["counterexample_id"]] = event
        elif stage == "recheck":
            rechecks[event["reproduction"]] += 1
        elif stage == "check_result" and phase == "search":
            result = event["result"]
            search_statuses[result["status"]] += 1
            if "input" in result:
                unique_inputs[result["id"]].add(_wire_key(result))
        elif stage == "phase_result" and phase == "replay":
            replay.append(event["result"])
    counters = search["result"]["counters"]
    property_counts = Counter(event["id"] for event in findings.values())
    reason_counts = Counter(event["reason"] for event in findings.values())
    replay_statuses = Counter(result["status"] for result in replay)
    durations = [result["duration"] for result in replay if result["complete"]]
    median = statistics.median(durations) if durations else None
    replay_completed = len(durations)
    return {
        "search": {
            "examples_in_summary": counters["examples"],
            "completed_in_summary": counters["completed_checks"],
            "delivered_statuses": dict(search_statuses),
            "unique_inputs": len(set().union(*unique_inputs.values())),
            "unique_inputs_by_property": {name: len(inputs) for name, inputs in unique_inputs.items()},
            "repeat_findings_in_summary": counters["repeat_findings"],
            "delivery_incomplete": search["result"].get("observation_delivery_incomplete", False),
        },
        "findings": {
            "unique_in_summary": counters["counterexamples"],
            "unique_delivered": len(findings),
            "by_property": dict(property_counts),
            "by_reason": dict(reason_counts),
            "rechecks": dict(rechecks),
        },
        "replay": {
            "statuses": dict(replay_statuses),
            "completed": replay_completed,
            "completed_fraction_of_delivered_findings": replay_completed / len(findings) if findings else None,
            "median_completed_seconds": median,
            "median_times_delivered_findings_seconds": median * len(findings) if median is not None else None,
            "historical_budget_seconds": search["budget"],
        },
    }


def read_evidence(directory):
    manifest = directory / "SHA256SUMS"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        expected, name = line.split()
        path = directory / name
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError(f"{name}: SHA-256 mismatch")
        with zipfile.ZipFile(path) as archive:
            runs = csv.DictReader(archive.read("runs.csv").decode("utf-8").splitlines())
            for run in runs:
                if run["method"] == "C":
                    with archive.open(f"runs/{run['run_id']}/events.json") as source:
                        result = summarize(json.load(source))
                    yield {
                        "archive": name,
                        "archive_sha256": expected,
                        "run_id": run["run_id"],
                        "defect": run["defect"],
                        "requirements": run["requirements"],
                        **result,
                    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(list(read_evidence(args.archive_directory)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
