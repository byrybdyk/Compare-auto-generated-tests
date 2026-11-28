from collections.abc import Callable
from hashlib import sha256
from time import monotonic

Event = dict[str, object]
Generate = Callable[[dict[str, str], float], tuple[str, float]]
Execute = Callable[[str, float], Event]
ExecuteRevision = Callable[[str, str, str, float], Event]


def pair_metrics(buggy_status, fixed_status, reproduction, fixed_reproduction):
    if buggy_status == 'FAIL' and fixed_status == 'PASS' and reproduction != 'UNSTABLE':
        detection = 1
    elif (buggy_status in {'PASS', 'FAIL'} and fixed_status in {'PASS', 'FAIL'}
          and reproduction != 'UNSTABLE' and fixed_reproduction != 'UNSTABLE'):
        detection = 0
    else:
        detection = 'UNKNOWN'
    false_positive = 0 if fixed_status == 'PASS' else 1 if fixed_status == 'FAIL' and fixed_reproduction != 'UNSTABLE' else 'UNKNOWN'
    return {'D': detection, 'F': false_positive}


def run_buggy(
    generate: Generate,
    execute: Execute,
    buggy_code: str,
    requirements: str,
    budget: float,
    publish: Callable[[Event], None],
) -> None:
    publish({"stage": "generation", "budget": budget})
    code, generation_seconds = generate(
        {"buggy_code": buggy_code, "requirements": requirements}, budget
    )
    remaining = budget - generation_seconds
    if remaining <= 0:
        publish({"stage": "completed", "reason": "BUDGET_EXHAUSTED"})
        return

    try:
        compile(code, "checks.py", "exec")
    except SyntaxError:
        publish({"stage": "completed", "reason": "GENERATION_FAILED"})
        return

    publish({
        "stage": "buggy", "budget": remaining, "code": code,
        "generation_seconds": generation_seconds,
    })
    publish({"stage": "completed", "buggy": execute(code, remaining)})


def run_pair(
    generate: Generate,
    execute: ExecuteRevision,
    buggy_code: str,
    requirements: str,
    budget: float,
    publish: Callable[[Event], None],
) -> None:
    def evaluate(revision: str, code: str, digest: str, remaining: float) -> tuple[Event, str | None]:
        started = monotonic()
        result = execute(revision, code, digest, remaining)
        if result.get("status") != "FAIL":
            return result, None
        publish({"stage": "finding", "revision": revision, "result": result, "artifact_sha256": digest})
        elapsed = result.get("duration")
        repeat_budget = remaining - (float(elapsed) if isinstance(elapsed, (float, int)) else monotonic() - started)
        if repeat_budget <= 0:
            return result, "NOT_RECHECKED"
        repeated = execute(revision, code, digest, repeat_budget)
        status = repeated.get("status")
        reproduction = {
            "FAIL": "REPRODUCED", "PASS": "UNSTABLE", "TIMEOUT": "NOT_RECHECKED",
        }.get(status, "UNSTABLE")
        publish({"stage": "recheck", "revision": revision, "result": repeated,
                 "reproduction": reproduction, "budget": repeat_budget})
        return result, reproduction

    def execute_pair(code: str, remaining: float) -> Event:
        digest = sha256(code.encode()).hexdigest()
        buggy, reproduction = evaluate("buggy", code, digest, remaining)
        publish({"stage": "fixed", "budget": remaining, "artifact_sha256": digest})
        fixed, fixed_reproduction = evaluate("fixed", code, digest, remaining)
        buggy_status = buggy.get("status")
        fixed_status = fixed.get("status")
        metrics = pair_metrics(buggy_status, fixed_status, reproduction, fixed_reproduction)
        publish({'stage': 'outcome_checkpoint', 'outcomes': metrics})
        return {
            "buggy": buggy, "fixed": fixed, "reproduction": reproduction,
            "fixed_reproduction": fixed_reproduction, "artifact_sha256": digest,
            "metrics": metrics,
        }

    def publish_pair(event: Event) -> None:
        if event["stage"] == "completed":
            if "reason" in event:
                event = {**event, "metrics": {"D": 0, "F": "UNKNOWN"}}
            else:
                result = event["buggy"]
                assert isinstance(result, dict)
                event = {"stage": "completed", **result}
        publish(event)

    run_buggy(generate, execute_pair, buggy_code, requirements, budget, publish_pair)
