import json
import sys
from subprocess import TimeoutExpired, run
from time import monotonic

_SCRIPT = """
import json
import sys
import time

context, scenario, method = json.load(sys.stdin)
assert set(context) == {"buggy_code", "requirements"}
if scenario == "timeout":
    time.sleep(3600)
elif scenario == "invalid":
    print("assert (")
elif scenario == "slow_execution":
    print("import time")
    print("print('slow started', flush=True)")
    print("time.sleep(30)")
elif method == "C":
    print("from hypothesis import strategies as st")
    print("from youtube_dl.utils import match_str")
    print('CHECK = {"id": "match-search", "arguments": [], "preconditions": []}')
    print("def strategy():")
    print("    return st.booleans().map(lambda value: ['enabled', {'enabled': value}])")
    print("def oracle(expression, fields):")
    if scenario == "fixed_false_positive":
        print("    return match_str(expression, fields) is False")
    else:
        print("    return match_str(expression, fields) is fields['enabled']")
elif "def match_str(" in context["buggy_code"]:
    print("from youtube_dl.utils import match_str")
    print('CHECK = {"id": "match-1", "arguments": ["enabled", {"enabled": False}], "preconditions": []}')
    print("def oracle(expression, fields):")
    print("    return match_str(expression, fields) is False")
else:
    print('assert score(2) == 3')
    print('print("Fixture check passed.")')
"""


def generate_mock(context: dict[str, str], budget: float, scenario: str, method: str = "A") -> tuple[str, float]:
    started = monotonic()
    try:
        result = run(
            [sys.executable, "-I", "-c", _SCRIPT],
            input=json.dumps([context, scenario, method]), text=True,
            capture_output=True, timeout=budget, env={}, check=False,
        )
    except TimeoutExpired:
        return "", budget
    if result.returncode != 0:
        return "assert (", monotonic() - started
    return result.stdout, monotonic() - started
