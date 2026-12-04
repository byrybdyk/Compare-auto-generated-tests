"""Verify durable partial evidence after stopping an isolated Mock service."""
import io
import json
import os
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile


BASE = os.environ.get('BENCHMARK_URL', 'http://127.0.0.1:18041')
SERVICE = os.environ.get('BENCHMARK_STOP_CONTAINER', 'benchmark-generation-4-followup-web-1')
BUDGET = 10 if SERVICE.endswith('-runner-1') else 120


def fetch(path, payload=None):
    request = Request(BASE + path, headers={'Content-Type': 'application/json'},
                      data=None if payload is None else json.dumps(payload).encode())
    with urlopen(request, timeout=5) as response:
        return response.read()


def wait(path, test):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            data = json.loads(fetch(path))
            if test(data):
                return data
        except (URLError, OSError):
            pass
        time.sleep(0.1)
    raise TimeoutError(path)


if __name__ == '__main__':
    created = json.loads(fetch('/api/runs', {'provider': 'Mock', 'defect': 'synthetic-typed',
                                            'generation_profile': 'technical', 'methods': ['C'],
                                            'budget': BUDGET}))
    run = '/api/runs/' + created['id']
    first = wait(run, lambda data: any(event['stage'] == 'counterexample' for event in data['events']))
    retained = {event['counterexample_id'] for event in first['events'] if event['stage'] == 'counterexample'}
    subprocess.run(['docker', 'kill', '--signal', 'SIGKILL', SERVICE], check=True)
    if SERVICE.endswith('-runner-1'):
        # Runner must stay down through the deadline. The evaluator's own
        # watchdog must stop the workload before any startup cleanup runs.
        time.sleep(BUDGET + 1)
        running = subprocess.check_output(
            ['docker', 'ps', '-q', '--filter', 'label=benchmark.run_id=' + created['id']],
            text=True,
        )
        assert not running.strip(), 'Evaluator was still running after the deadline'
    subprocess.run(['docker', 'start', SERVICE], check=True)
    final = wait(run, lambda data: any(event['stage'] == 'completed' for event in data['events']))
    assert retained <= {event.get('counterexample_id') for event in final['events']}
    session = '/api/sessions/' + created['session_id']
    report = json.loads(fetch(session + '/report'))
    assert report['intermediate'] and report['runs'][0]['observation_delivery_incomplete']
    assert report['runs'][0]['metrics'] == {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
    with ZipFile(io.BytesIO(fetch(session + '/export'))) as archive, TemporaryDirectory() as directory:
        assert json.loads(archive.read('manifest.json'))['observation_delivery_incomplete']
        archive.extractall(directory)
        actual = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(actual) == json.loads(archive.read('metrics.json'))
    print(json.dumps({'session': created['session_id'], 'retained_findings': len(retained),
                      'intermediate': True, 'offline_recomputed': True}))
