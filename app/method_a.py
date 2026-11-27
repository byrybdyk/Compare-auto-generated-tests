import ast
from collections.abc import Callable

Event = dict[str, object]
Generate = Callable[[dict[str, str], float], tuple[str, float]]
Execute = Callable[[str, float], Event]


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
        ast.parse(code)
    except SyntaxError:
        publish({"stage": "completed", "reason": "GENERATION_FAILED"})
        return

    publish({
        "stage": "buggy", "budget": remaining, "code": code,
        "generation_seconds": generation_seconds,
    })
    publish({"stage": "completed", "buggy": execute(code, remaining)})
