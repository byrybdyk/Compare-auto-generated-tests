from collections.abc import Callable
from hashlib import sha256
from time import monotonic

from app.method_a import Event, Generate, run_buggy

ExecutePhase = Callable[[str, str, str, float, list | None], Event]
COMPLETED = {"PASS", "FAIL"}


def elapsed(result: Event, started: float) -> float:
    duration = result.get("duration")
    return float(duration) if isinstance(duration, (int, float)) else monotonic() - started


def reproduction_status(result: Event) -> str:
    return {
        "FAIL": "REPRODUCED", "PASS": "UNSTABLE", "TIMEOUT": "NOT_RECHECKED",
    }.get(result.get("status"), "UNSTABLE")


def run_search_pair(
    generate: Generate,
    execute: ExecutePhase,
    buggy_code: str,
    requirements: str,
    budget: float,
    publish: Callable[[Event], None],
    *, explore: bool = False,
) -> None:
    def search_and_replay(code: str, remaining: float) -> Event:
        digest = sha256(code.encode()).hexdigest()

        def run(phase: str, left: float, arguments: list | None = None) -> tuple[Event, float]:
            started = monotonic()
            result = execute(phase, code, digest, left, arguments)
            if result.get("status") == "INFRASTRUCTURE_ERROR" and "duration" not in result:
                return result, 0.0
            return result, max(0.0, left - elapsed(result, started))

        search, buggy_left = run("search", remaining)
        search_valid = search.get("status") in {"PASS", "FAIL", "TIMEOUT"}
        observed = search.get("candidates")
        candidates = [candidate for candidate in observed if isinstance(candidate, list)] if isinstance(observed, list) else []
        if search.get("status") == "FAIL" and not candidates:
            search_valid = False
        if not search.get("streamed"):
            for arguments in candidates:
                publish({"stage": "counterexample", "arguments": arguments, "artifact_sha256": digest})

        fixed_left = remaining
        replays = []
        confirmed = potential = false_positive = False
        for arguments in candidates:
            reproduction = "NOT_RECHECKED"
            if buggy_left > 0:
                repeat, buggy_left = run("recheck", buggy_left, arguments)
                reproduction = reproduction_status(repeat)
                publish({"stage": "recheck", "revision": "buggy", "arguments": arguments,
                         "result": repeat, "reproduction": reproduction})
            fixed_reproduction = None
            if fixed_left > 0:
                publish({"stage": "replay", "budget": fixed_left, "artifact_sha256": digest,
                         "arguments": arguments})
                replay, fixed_left = run("replay", fixed_left, arguments)
                if replay.get("status") == "FAIL":
                    publish({"stage": "finding", "revision": "fixed", "arguments": arguments,
                             "artifact_sha256": digest, "result": replay})
                    fixed_reproduction = "NOT_RECHECKED"
                    if fixed_left > 0:
                        repeat, fixed_left = run("replay", fixed_left, arguments)
                        fixed_reproduction = reproduction_status(repeat)
                        publish({"stage": "recheck", "revision": "fixed", "arguments": arguments,
                                 "result": repeat, "reproduction": fixed_reproduction})
            else:
                replay = {"status": "NOT_RUN"}
            replays.append({"arguments": arguments, "result": replay,
                            "reproduction": reproduction, "fixed_reproduction": fixed_reproduction})
            status = replay.get("status")
            reliable = reproduction != "UNSTABLE" and fixed_reproduction != "UNSTABLE"
            confirmed |= search_valid and reliable and status == "PASS"
            potential |= not reliable or status not in COMPLETED
            false_positive |= status == "FAIL" and fixed_reproduction != "UNSTABLE"

        publish({'stage': 'outcome_checkpoint', 'outcomes': {
            'D': 1 if confirmed else ('UNKNOWN' if potential or not search_valid else 0),
            'F': 1 if false_positive else 'UNKNOWN',
        }})
        replay_completed = search_valid and all(
            item["result"]["status"] in COMPLETED and item["fixed_reproduction"] != "UNSTABLE"
            for item in replays
        )
        exploration = {"status": "NOT_RUN"}
        exploration_completed = False
        exploration_rechecks = []
        if explore and fixed_left > 0:
            publish({"stage": "exploration", "budget": fixed_left, "artifact_sha256": digest})
            exploration, fixed_left = run("explore", fixed_left)
            observed = exploration.get("candidates")
            failures = [args for args in observed if isinstance(args, list)] if isinstance(observed, list) else []
            checks = exploration.get("completed_checks")
            exploration_completed = (
                exploration.get("status") in {"PASS", "FAIL", "TIMEOUT"}
                and isinstance(checks, int) and checks > 0
            )
            for arguments in failures:
                status = "NOT_RECHECKED"
                if fixed_left > 0:
                    repeat, fixed_left = run("explore_recheck", fixed_left, arguments)
                    status = reproduction_status(repeat)
                    publish({"stage": "recheck", "revision": "fixed", "phase": "exploration",
                             "arguments": arguments, "result": repeat, "reproduction": status})
                exploration_rechecks.append({"arguments": arguments, "reproduction": status})
                false_positive |= status == "REPRODUCED" or (status == "NOT_RECHECKED" and exploration_completed)
            if failures and all(item["reproduction"] == "UNSTABLE" for item in exploration_rechecks):
                exploration_completed = False
        elif explore:
            publish({"stage": "exploration_skipped", "reason": "FIXED_BUDGET_EXHAUSTED"})

        false_positive_value = 1 if false_positive else 0 if replay_completed and exploration_completed else "UNKNOWN"
        detection = 1 if confirmed else ("UNKNOWN" if potential or not search_valid else 0)
        publish({'stage': 'outcome_checkpoint', 'outcomes': {'D': detection, 'F': false_positive_value}})
        result = {
            "buggy": search, "replays": replays, "artifact_sha256": digest,
            "replay_completed": replay_completed,
            "exploration_completed": exploration_completed,
            "exploration": exploration, "exploration_rechecks": exploration_rechecks,
            "metrics": {"D": detection, "F": false_positive_value},
        }
        if replays:
            result.update(fixed=replays[0]["result"], reproduction=replays[0]["reproduction"],
                          fixed_reproduction=replays[0]["fixed_reproduction"])
        return result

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
