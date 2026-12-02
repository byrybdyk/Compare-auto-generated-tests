"""Count actual Runner observations under the normal 120-second technical deadline."""
import json
import sys
from hashlib import sha256
from time import perf_counter
from urllib.request import Request, urlopen
from uuid import uuid4

from app.accumulated_fixture import TARGET
from app.protocol_v2 import build_artifact


def run(properties, verdict):
    checks = []
    code = ['from measurements import window_total', 'from hypothesis import strategies as st']
    for index in range(properties):
        name = f'property_{index}'
        code.append(f'def draw_{index}(): return st.integers().map(lambda n: {{"args": [[n], (0, 1)], "kwargs": {{}}}})')
        code.append(f'def oracle_{index}(readings, window): return (window_total(readings, window) == readings[0]) is {verdict}')
        checks.append(dict(id=name, strategy=f'draw_{index}', oracle=f'oracle_{index}', preconditions=[]))
    artifact = build_artifact(dict(source='\n'.join(code), checks=checks), 'C', TARGET, artifact_version='checks-4')
    request = Request('http://runner:8000/jobs/search', headers={'Content-Type': 'application/json'},
                      data=json.dumps(dict(run_id=uuid4().hex, defect='synthetic-typed', revision='fixed',
                                           environment='python-3.7', protocol='generation-4', phase='explore',
                                           budget=120, hypothesis_seed=17, code=artifact,
                                           artifact_sha256=sha256(artifact.encode()).hexdigest())).encode())
    start = perf_counter()
    findings = set()
    streamed_bytes = 0
    with urlopen(request, timeout=145) as response:
        for line in response:
            streamed_bytes += len(line)
            event = json.loads(line)
            if 'result' in event:
                result = event['result']
                break
            candidate = event['arguments']
            if 'counterexample_id' in candidate:
                findings.add(candidate['counterexample_id'])
        else:
            raise RuntimeError('Runner stream ended without a phase summary')
    counters = result['counters']
    assert counters['counterexamples'] == len(findings)
    assert counters['passes'] + counters['failures'] == counters['completed_checks']
    return dict(properties=properties, verdict=verdict, seconds=perf_counter() - start,
                status=result['status'], stop_reason=result['stop_reason'], streamed_bytes=streamed_bytes,
                runner_duration=result.get('duration'), **counters)


if __name__ == '__main__':
    for properties in map(int, sys.argv[1:]):
        for verdict in (True, False):
            print(json.dumps(run(properties, verdict)), flush=True)
