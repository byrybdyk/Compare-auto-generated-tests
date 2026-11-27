"""Controlled provider-state acceptance; no real Codex quota is consumed."""
import json
import time
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:8000'


def request(route, data=None, intent=None):
    headers = {'Content-Type': 'application/json'}
    if intent:
        headers['X-Benchmark-Intent'] = intent
    with urlopen(Request(BASE + route, data=None if data is None else json.dumps(data).encode(), headers=headers), timeout=15) as response:
        return json.load(response)


def until(run_id, stage, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = request('/api/runs/' + run_id)
        if record['events'][-1]['stage'] == stage:
            return record
        time.sleep(0.05)
    raise AssertionError((run_id, stage, record))


results = []
session = request('/api/runs', {'provider': 'Mock', 'defect': 'youtube-dl-1', 'scenario': 'quota_recover', 'repeats': 2, 'budget': 15})
for run_id in session['run_ids']:
    record = until(run_id, 'completed')
    events = record['events']
    attempts = [e for e in events if e['stage'] == 'attempt_started']
    assert [e['attempt'] for e in attempts] == [1, 2, 3], attempts
    assert [e['generation_budget'] for e in attempts] == [15, 15, 15]
    waits = [e for e in events if e['stage'] == 'quota_wait']
    assert [e['interval_seconds'] for e in waits] == [1, 2]
    sessions = [e['session_id'] for e in events if e['stage'] == 'generation_session']
    assert len(set(sessions)) == 3
    contexts = [e for e in events if e['stage'] == 'context']
    assert contexts[0] == contexts[1] == contexts[2]
    assert not any('discarded synthetic' in e.get('code', '') for e in events)
    results.append(record)
assert len(request('/api/sessions/' + session['session_id'])['runs']) == 2

for scenario in ['network_error', 'authorization_error', 'unknown_error', 'local_unavailable']:
    created = request('/api/runs', {'scenario': scenario, 'budget': 3})
    run_id = created['id']
    paused = until(run_id, 'provider_paused')
    assert not any(e['stage'] == 'quota_wait' for e in paused['events'])
    request('/api/runs/' + run_id + '/resume-generation', {}, 'resume-generation')
    completed = until(run_id, 'completed')
    attempts = [e for e in completed['events'] if e['stage'] == 'attempt_started']
    assert len(attempts) == 2
    assert attempts[0]['generation_budget'] == 3
    assert 0 < attempts[1]['generation_budget'] < 3, attempts
    assert attempts[1]['carried_generation_seconds'] > 0
    results.append(completed)

for scenario in ['incomplete', 'timeout', 'invalid']:
    created = request('/api/runs', {'scenario': scenario, 'budget': 0.2})
    record = until(created['id'], 'completed')
    assert not any(e['stage'] == 'quota_wait' for e in record['events'])
    assert len([e for e in record['events'] if e['stage'] == 'attempt_started']) <= 1
    results.append(record)
print(json.dumps({'controlled_provider_records': results}, indent=2))
