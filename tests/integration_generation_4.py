"""Exercise generation-4 through an isolated Compose Worker using only Mock."""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile


BASE = os.environ.get('BENCHMARK_URL', 'http://127.0.0.1:8000')


def get(path, data=None, *, raw=False, headers=None):
    headers = {'Content-Type': 'application/json', **(headers or {})}
    request = Request(BASE + path, data=None if data is None else json.dumps(data).encode(),
                      headers=headers)
    with urlopen(request, timeout=20) as response:
        return response.read() if raw else json.load(response)


def main():
    created = get('/api/runs', {'provider': 'Mock', 'defect': 'synthetic-typed',
                               'methods': ['A', 'C'], 'generation_profile': 'technical'})
    session = '/api/sessions/' + created['session_id']
    deadline = time.monotonic() + 180
    while get(session)['summary']['completed'] != 2:
        assert time.monotonic() < deadline, 'Synthetic Mock session did not finish'
        time.sleep(0.5)
    snapshots = [get('/api/runs/' + run) for run in created['run_ids']]
    a, c = (snapshot['events'] for snapshot in snapshots)
    assert a[-1]['metrics'] == {'D': 0, 'F': 0}, a[-1]
    assert c[-1]['metrics'] == {'D': 1, 'F': 0}, c[-1]
    assert len([event for event in a if event['stage'] == 'check_result']) == 200
    assert len([event for event in c if event['stage'] == 'counterexample']) == 3
    assert [event['phase'] for event in c if event['stage'] == 'phase_result'] == (
        ['search'] + ['recheck'] * 3 + ['replay'] * 3 + ['explore'])
    for events in (a, c):
        assert not any(event['stage'] == 'generation_event' for event in events)
        assert len({event['artifact_sha256'] for event in events if 'artifact_sha256' in event}) == 1
    run_path = '/api/runs/' + created['run_ids'][1]
    monitor = get(run_path + '/monitor')
    assert monitor['terminal'] and monitor['cursor'] == snapshots[1]['cursor']
    assert all(entry['event']['stage'] != 'check_result' for entry in monitor['entries'])
    stream = get(run_path + '/stream', raw=True)
    assert [json.loads(line[6:]) for line in stream.splitlines() if line.startswith(b'data: ')] == snapshots[1]['entries']
    compact = get(run_path + '/stream?monitor_only=true', raw=True)
    assert [json.loads(line[6:]) for line in compact.splitlines() if line.startswith(b'data: ')] == [
        entry for entry in snapshots[1]['entries'] if entry['event']['stage'] != 'check_result']
    entries = []
    query = ''
    while True:
        page = get(run_path + '/events' + query)
        entries.extend(page['entries'])
        if page['before'] is None:
            break
        query = '?before=' + str(page['before'])
    assert entries == snapshots[1]['entries'][::-1]
    assert [row['metrics'] for row in get(session + '/report')['runs']] == [a[-1]['metrics'], c[-1]['metrics']]
    archive = get(session + '/export', raw=True)
    with ZipFile(io.BytesIO(archive)) as bundle, tempfile.TemporaryDirectory() as directory:
        manifest = json.loads(bundle.read('manifest.json'))
        assert manifest['protocol_version'] == 'generation-4' and not manifest['scientific']
        assert b'zero_factor' in bundle.read('diagnostics.csv')
        bundle.extractall(directory)
        recomputed = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(recomputed) == json.loads(bundle.read('metrics.json'))
        assert [row['metrics'] for row in json.loads(recomputed)['runs']] == [a[-1]['metrics'], c[-1]['metrics']]
    phases = [event for event in c if event['stage'] == 'phase_result']
    for phase in ('search', 'explore'):
        result = next(event['result'] for event in phases if event['phase'] == phase)
        observations = [event['result'] for event in c if event['stage'] == 'check_result'
                        and event['phase'] == phase]
        assert sum(event['status'] in {'PASS', 'FAIL'} for event in observations) == result['completed_checks']
        assert result['event_queue_peak'] <= 256
    summary = {'session_id': created['session_id'], 'zip_bytes': len(archive),
               'search': phases[0]['result']['counters'],
               'exploration': phases[-1]['result']['counters'],
               'phase_measurements': [
                   {key: event['result'][key] for key in ('duration', 'event_queue_peak', 'stop_reason')
                    if key in event['result']} | {'phase': event['phase'], 'budget': event['budget']}
                   for event in phases],
               'primary_events': len(c), 'sse_bytes': len(stream),
               'strict_replay_seconds': [event['result']['duration'] for event in phases if event['phase'] == 'replay']}
    print(json.dumps(summary))
    if output := os.environ.get('BENCHMARK_EVIDENCE_DIR'):
        root = Path(output)
        root.mkdir(parents=True, exist_ok=True)
        (root / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        (root / 'mock-session.zip').write_bytes(archive)

    cancelled = get('/api/runs', {'provider': 'Mock', 'defect': 'synthetic-typed',
                                 'methods': ['C'], 'generation_profile': 'technical'})
    run_path = '/api/runs/' + cancelled['id']
    deadline = time.monotonic() + 40
    while True:
        snapshot = get(run_path)
        if any(event['stage'] == 'property_progress' for event in snapshot['events']):
            break
        assert time.monotonic() < deadline, 'Search progress unavailable'
        time.sleep(0.1)
    cancel_path = '/api/sessions/' + cancelled['session_id'] + '/cancel'
    get(cancel_path, {}, headers={'X-Benchmark-Intent': 'cancel-session'})
    deadline = time.monotonic() + 30
    while get(run_path)['events'][-1]['stage'] != 'completed':
        assert time.monotonic() < deadline, 'Cancellation did not finish'
        time.sleep(0.1)
    stream = get(run_path + '/stream?after=' + str(snapshot['cursor']), raw=True)
    assert b'"stage": "completed"' in stream
    final = get(run_path)['events']
    assert any(event['stage'] == 'counterexample' for event in final)
    assert final[-1]['reason'] == 'USER_CANCELLED'
    partial = get('/api/sessions/' + cancelled['session_id'] + '/export', raw=True)
    with ZipFile(io.BytesIO(partial)) as bundle, tempfile.TemporaryDirectory() as directory:
        assert json.loads(bundle.read('manifest.json'))['intermediate']
        bundle.extractall(directory)
        recomputed = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(recomputed) == json.loads(bundle.read('metrics.json'))
    print('Cancellation preserved findings and SSE resumed at the saved cursor.')


if __name__ == '__main__':
    main()
