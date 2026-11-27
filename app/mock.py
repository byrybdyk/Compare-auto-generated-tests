import json
import sys
from subprocess import TimeoutExpired, run
from time import monotonic

_SCRIPT = """
import json
import sys
import time

context, scenario = json.load(sys.stdin)
assert set(context) == {"buggy_code", "requirements"}
if scenario == "timeout":
    time.sleep(3600)
elif scenario == "invalid":
    print("assert (")
elif "def match_str(" in context["buggy_code"]:
    print("from youtube_dl.utils import match_str")
    print("assert match_str('enabled', {'enabled': False}) is False")
    print('print("Pilot check passed.")')
else:
    print('assert score(2) == 3')
    print('print("Fixture check passed.")')
"""


def generate_mock(context: dict[str, str], budget: float, scenario: str) -> tuple[str, float]:
    started = monotonic()
    try:
        result = run(
            [sys.executable, "-I", "-c", _SCRIPT],
            input=json.dumps([context, scenario]), text=True,
            capture_output=True, timeout=budget, env={}, check=False,
        )
    except TimeoutExpired:
        return "", budget
    if result.returncode != 0:
        return "assert (", monotonic() - started
    return result.stdout, monotonic() - started
