"""Verify streamed typed findings and exact Fixed replay through the Docker runner."""
import json
import time
from hashlib import sha256
from urllib.request import Request, urlopen
from uuid import uuid4

from app.argument_wire import decode_call
from app.protocol_v2 import TYPED_ARTIFACT, TYPED_PROTOCOL, Target, build_artifact


def artifact(slow=False):
    source = '''from measurements import window_total
from hypothesis import strategies as st
import time

def strategy():
    return st.integers(1, 100).map(lambda n: {"args": ([n], (0, 0)), "kwargs": {"factor": 2}})

def valid(readings, window, *, factor):
    return type(readings) is list and type(window) is tuple and factor == 2
'''
    if slow:
        source += '''attempts = 0
def oracle(readings, window, *, factor):
    global attempts
    attempts += 1
    if attempts > 1:
        time.sleep(20)
    return window_total(readings, window, factor=factor) == 0
'''
    else:
        source = source.replace('(0, 0)', '(1, 1) if n < 20 else (0, 0)')
        source += '''def oracle(readings, window, *, factor):
    return window_total(readings, window, factor=factor) == 0
'''
    return build_artifact({'source': source, 'checks': [
        {'id': 'window', 'oracle': 'oracle', 'preconditions': ['valid'], 'strategy': 'strategy'},
    ]}, 'C', Target('measurements', 'window_total', '(readings, window, *, factor=1)'),
        artifact_version=TYPED_ARTIFACT)


def post(code, phase, revision='buggy', selection=None, budget=8):
    route = 'jobs/search' if phase == 'search' else 'jobs'
    body = dict(run_id=uuid4().hex, defect='synthetic-typed', revision=revision, environment='python-3.7',
                code=code, budget=budget, phase=phase, artifact_sha256=sha256(code.encode()).hexdigest(),
                protocol=TYPED_PROTOCOL, selection=selection, hypothesis_seed=17)
    return urlopen(Request('http://runner:8000/' + route, data=json.dumps(body).encode(),
                           headers={'Content-Type': 'application/json'}), timeout=30)


def search(code, budget):
    start = time.monotonic()
    with post(code, 'search', budget=budget) as response:
        first = json.loads(response.readline())['arguments']
        detected = time.monotonic()
        rest = list(map(json.loads, response))
    return [first] + [e['arguments'] for e in rest[:-1]], rest[-1]['result'], detected - start


def main():
    code = artifact()
    candidates, result, _ = search(code, 8)
    assert len(candidates) >= 2, result
    assert result['counters']['failures'] >= len(candidates)
    assert len({c['counterexample_id'] for c in candidates}) == len(candidates)
    for candidate in candidates:
        args = decode_call(candidate['input'])
        assert type(args['args'][0]) is list and type(args['args'][1]) is tuple
        assert candidate['preconditions'] == ['valid'] and candidate['oracle'] == 'oracle'
        assert candidate['seed'] == 17 and candidate['artifact_sha256'] == sha256(code.encode()).hexdigest()
        with post(code, 'replay', 'fixed', {key: candidate[key] for key in ('id', 'input')}) as response:
            replay = json.load(response)
        assert replay['status'] == 'PASS', replay
        assert replay['case_results'][0]['input'] == candidate['input']
    retained, timed_out, detected = search(artifact(slow=True), 5)
    assert timed_out['status'] == 'TIMEOUT', timed_out
    assert timed_out['candidates'] == retained and detected < timed_out['duration'], (retained, timed_out)
    print('Typed findings streamed before timeout and replayed without changing values.')


if __name__ == '__main__':
    main()
