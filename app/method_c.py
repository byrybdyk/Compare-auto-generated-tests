from collections.abc import Callable
from hashlib import sha256
from time import monotonic

from app.method_a import Event, Generate, run_buggy

ExecutePhase = Callable[[str, str, str, float, list | None], Event]


def run_search_pair(
    generate: Generate,
    execute: ExecutePhase,
    buggy_code: str,
    requirements: str,
    budget: float,
    publish: Callable[[Event], None],
) -> None:
    def search_and_replay(code: str, remaining: float) -> Event:
        digest = sha256(code.encode()).hexdigest()
        started = monotonic()
        search = execute("search", code, digest, remaining, None)
        candidate = search.get("candidate")
        if not isinstance(candidate, list):
            return {
                "buggy": search, "replay_completed": True, "exploration_completed": False,
                "metrics": {
                    "D": 0 if search.get("status") in {"PASS", "TIMEOUT"} else "UNKNOWN",
                    "F": "UNKNOWN",
                },
            }

        publish({"stage": "counterexample", "arguments": candidate, "artifact_sha256": digest})
        elapsed = search.get("duration")
        repeat_budget = remaining - (float(elapsed) if isinstance(elapsed, (int, float)) else monotonic() - started)
        reproduction = "NOT_RECHECKED"
        if repeat_budget > 0:
            recheck = execute("recheck", code, digest, repeat_budget, candidate)
            reproduction = {
                "FAIL": "REPRODUCED", "PASS": "UNSTABLE", "TIMEOUT": "NOT_RECHECKED",
            }.get(recheck.get("status"), "UNSTABLE")
            publish({"stage": "recheck", "result": recheck, "reproduction": reproduction})
        publish({"stage": "replay", "budget": remaining, "artifact_sha256": digest,
                 "arguments": candidate})
        replay_started = monotonic()
        replay = execute("replay", code, digest, remaining, candidate)
        status = replay.get("status")
        fixed_reproduction = None
        if status == "FAIL":
            publish({"stage": "finding", "revision": "fixed", "arguments": candidate,
                     "artifact_sha256": digest, "result": replay})
            elapsed = replay.get("duration")
            repeat_budget = remaining - (
                float(elapsed) if isinstance(elapsed, (int, float)) else monotonic() - replay_started
            )
            fixed_reproduction = "NOT_RECHECKED"
            if repeat_budget > 0:
                repeated = execute("replay", code, digest, repeat_budget, candidate)
                fixed_reproduction = {
                    "FAIL": "REPRODUCED", "PASS": "UNSTABLE", "TIMEOUT": "NOT_RECHECKED",
                }.get(repeated.get("status"), "UNSTABLE")
                publish({"stage": "recheck", "revision": "fixed", "result": repeated,
                         "reproduction": fixed_reproduction})
        detection = "UNKNOWN"
        if reproduction != "UNSTABLE" and fixed_reproduction != "UNSTABLE" and status in {"PASS", "FAIL"}:
            detection = 1 if status == "PASS" else 0
        return {
            "buggy": search, "fixed": replay, "reproduction": reproduction,
            "fixed_reproduction": fixed_reproduction,
            "replay_completed": status in {"PASS", "FAIL"}, "exploration_completed": False,
            "artifact_sha256": digest,
            "metrics": {"D": detection, "F": 1 if status == "FAIL" and fixed_reproduction != "UNSTABLE" else "UNKNOWN"},
        }

    def publish_search(event: Event) -> None:
        if event["stage"] == "completed":
            if "reason" in event:
                event = {**event, "metrics": {"D": 0, "F": "UNKNOWN"}}
            else:
                result = event["buggy"]
                assert isinstance(result, dict)
                event = {"stage": "completed", **result}
        publish(event)

    run_buggy(generate, search_and_replay, buggy_code, requirements, budget, publish_search)
