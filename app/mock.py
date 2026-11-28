import json
import sys
import subprocess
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
elif scenario == "slow_checks":
    print("import time")
    print("CHECK = {'id': 'slow', 'arguments': [1], 'preconditions': []}")
    print("def oracle(value):")
    print("    time.sleep(3)")
    print("    return True")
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


def generate_mock(context: dict[str, str], budget: float, scenario: str, method: str = "A", cancel=None) -> tuple[str, float]:
    from app.llm_provider import GenerationFailure
    started = monotonic()
    if cancel is not None and cancel.is_set():
        raise GenerationFailure('CANCELLED')
    with subprocess.Popen([sys.executable, '-I', '-c', _SCRIPT], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={}) as process:
        payload = json.dumps([context, scenario, method])
        while True:
            left = budget - (monotonic() - started)
            interrupted = cancel is not None and cancel.is_set()
            if interrupted or left <= 0:
                process.kill()
                process.communicate()
                if interrupted:
                    raise GenerationFailure('CANCELLED')
                return '', budget
            try:
                output, _ = process.communicate(input=payload, timeout=min(left, 0.05))
                break
            except subprocess.TimeoutExpired:
                payload = None
        return (output if process.returncode == 0 else 'assert ('), monotonic() - started
