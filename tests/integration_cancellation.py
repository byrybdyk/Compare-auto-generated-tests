"""Cancel managed work at all required public API boundaries."""
import io
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile
from concurrent.futures import ThreadPoolExecutor

BASE = 'http://127.0.0.1:8000'


def request(route, data=None, intent=None, raw=False):
    headers = {'Content-Type': 'application/json'}
    if intent:
        headers['X-Benchmark-Intent'] = intent
    with urlopen(Request(BASE + route, data=None if data is None else json.dumps(data).encode(), headers=headers), timeout=30) as response:
        return response.read() if raw else json.load(response)


def wait(run_id, stage):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        record = request('/api/runs/' + run_id)
        if record['events'][-1]['stage'] == stage:
            return record
        time.sleep(0.02)
    raise AssertionError((run_id, stage, record['events'][-1]))


def cancel_and_wait(created):
    request('/api/sessions/' + created['session_id'] + '/cancel', {}, 'cancel-session')
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        data = request('/api/sessions/' + created['session_id'])
        if data['summary']['terminal'] == data['summary']['planned']:
            return data
        time.sleep(0.03)
    raise AssertionError(data)


results = []
archives = Path('/tmp/cancellation-archives')
archives.mkdir(exist_ok=True)
for scenario, stage in [('timeout', 'generation_session'), ('slow_checks', 'buggy'),
                        ('slow_checks', 'fixed'), ('quota_recover', 'quota_wait')]:
    created = request('/api/runs', {'provider': 'Mock', 'defect': 'youtube-dl-1',
                                   'scenario': scenario, 'budget': 30, 'repeats': 2})
    wait(created['id'], stage)
    if scenario == 'timeout':
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(request, '/api/sessions/' + created['session_id'] + '/cancel', {}, 'cancel-session') for _ in range(2)]
            for future in futures:
                future.result()
    data = cancel_and_wait(created)
    assert [run['status'] for run in data['runs']] == ['CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'], data
    assert data['summary']['started'] == 1
    assert data['summary']['intermediate_denominator'] == 1
    records = [request('/api/runs/' + run['id']) for run in data['runs']]
    assert all(record['events'][-1]['stage'] == 'completed' for record in records)
    assert all(sum(event['stage'] == 'completed' for event in record['events']) == 1 for record in records)
    assert not any(event['stage'] == 'generation_session' for event in records[1]['events'])
    if stage in {'buggy', 'fixed'}:
        assert any('code' in event for event in records[0]['events'])
    archive = request('/api/sessions/' + created['session_id'] + '/export', raw=True)
    (archives / (created['session_id'] + '.zip')).write_bytes(archive)
    with ZipFile(io.BytesIO(archive)) as bundle:
        manifest = json.loads(bundle.read('manifest.json'))
        assert manifest['summary']['cancelled_before_start'] == 1
        assert manifest['scientific'] is False
        assert len([name for name in bundle.namelist() if name.endswith('/events.json')]) == 2
        config_path = os.environ.get('CODEX_GATEWAY_CONFIG')
        if os.environ.get('CHECK_PROTECTED_CREDENTIAL') == '1':
            assert config_path, 'Protected credential check required but gateway is not configured'
        if config_path:
            secret = json.loads(Path(config_path).read_text())['token'].encode()
            assert all(secret not in bundle.read(name) for name in bundle.namelist()), 'Protected credential must not enter ZIP'
    results.append({'boundary': stage, 'session': data, 'records': records})

blocker = request('/api/runs', {'scenario': 'unknown_error'})
wait(blocker['id'], 'provider_paused')
before = request('/api/runs', {'provider': 'Mock', 'defect': 'youtube-dl-1', 'repeats': 2})
data = cancel_and_wait(before)
assert data['summary']['intermediate_denominator'] is None
assert data['summary']['cancelled_before_start'] == 2
results.append({'boundary': 'before_start', 'session': data})
cancel_and_wait(blocker)
Path('/tmp/cancellation-results.json').write_text(json.dumps(results, indent=2))
print('Generation, Buggy, Fixed, quota and before-start cancellation passed')
