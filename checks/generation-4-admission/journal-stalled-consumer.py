"""Verify that a genuine Runner can finish while the Worker is disconnected."""

import json
from hashlib import sha256
from time import monotonic, sleep, time
from uuid import uuid4

from app.observation_delivery import request
from app.observation_integrity import EMPTY, encode, extend
from app.protocol_v2 import Target, build_artifact


target = Target('measurements', 'window_total', '(readings, window, *, factor=1)')
source = '''from measurements import window_total
from hypothesis import strategies as st
def draw():
    return st.integers().map(lambda n: {"args": [[n], (0, 0)], "kwargs": {}})
def oracle(readings, window):
    return window_total(readings, window) == 0
'''
code = build_artifact({'source': source, 'checks': [
    {'id': 'empty', 'oracle': 'oracle', 'strategy': 'draw', 'preconditions': []}]},
    'C', target, artifact_version='checks-4')
phase_id = uuid4().hex
budget = 10
job = {'run_id': uuid4().hex, 'defect': 'synthetic-typed', 'revision': 'buggy',
       'environment': 'python-3.7', 'protocol': 'generation-4', 'phase': 'search',
       'budget': budget, 'observation_deadline': time() + budget, 'hypothesis_seed': 17,
       'code': code, 'artifact_sha256': sha256(code.encode()).hexdigest()}
assert request(phase_id, submit=job) == {'phase_id': phase_id}
sleep(budget + 6)
assert request(phase_id, submit=job) == {'phase_id': phase_id}
cursor = checks = findings = 0
chain = EMPTY
delivery_deadline = monotonic() + 20
while monotonic() < delivery_deadline:
    page = request(phase_id, after=cursor)
    for row in page['events']:
        assert row['sequence'] == cursor + 1
        cursor += 1
        event = row['event']
        chain = extend(chain, encode(event))
        checks += event.get('check_result', {}).get('status') in {'PASS', 'FAIL'}
        findings += 'counterexample_id' in event
    result = page['result']
    if result is not None:
        break
    if page['written'] == cursor:
        sleep(0.1)
else:
    raise AssertionError(f'No final summary after {cursor} observations')
assert not result.get('observation_delivery_incomplete'), result.get('stop_reason')
assert result['status'] == 'TIMEOUT' and result['process_seconds'] <= budget + 0.5
assert checks == result['completed_checks'] and checks > 256, (checks, result['completed_checks'])
assert findings == result['counters']['counterexamples'] and findings > 0
assert cursor == page['written'] and chain == page['chain_hash']
assert request(phase_id, acknowledge=cursor) == {'acknowledged': cursor}
print(json.dumps({'observations': cursor, 'completed_checks': checks, 'unique_findings': findings,
                  'status': result['status'], 'observation_chain_hash': chain,
                  'process_seconds': result['process_seconds'],
                  'cleanup_seconds': result['cleanup_seconds'],
                  'journal_seconds': result['observation_journal_seconds']}))
