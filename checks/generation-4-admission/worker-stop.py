"""Verify durable partial evidence after stopping the isolated Mock Worker."""
import io
import json
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile


BASE = 'http://127.0.0.1:18041'
WORKER = 'benchmark-generation-4-followup-web-1'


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
                                            'generation_profile': 'technical', 'methods': ['C']}))
    run = '/api/runs/' + created['id']
    first = wait(run, lambda data: any(event['stage'] == 'counterexample' for event in data['events']))
    retained = {event['counterexample_id'] for event in first['events'] if event['stage'] == 'counterexample'}
    subprocess.run(['docker', 'kill', '--signal', 'SIGKILL', WORKER], check=True)
    subprocess.run(['docker', 'start', WORKER], check=True)
    final = wait(run, lambda data: data['events'][-1]['stage'] == 'completed')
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
