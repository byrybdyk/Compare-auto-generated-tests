"""Verify durable partial evidence after stopping an isolated Mock service."""
import io
import json
import os
import sqlite3
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile


BASE = os.environ.get('BENCHMARK_URL', 'http://127.0.0.1:18041')
SERVICE = os.environ.get('BENCHMARK_STOP_CONTAINER', 'benchmark-generation-4-followup-web-1')
RUNNER = os.environ.get('BENCHMARK_RUNNER_CONTAINER', SERVICE.removesuffix('-web-1') + '-runner-1'
                        if SERVICE.endswith('-web-1') else SERVICE)
BUDGET = int(os.environ.get('BENCHMARK_STOP_BUDGET', 10 if SERVICE.endswith('-runner-1') else 120))
MIN_OBSERVATIONS = int(os.environ.get('BENCHMARK_STOP_MIN_OBSERVATIONS', 0))
WORKER_DATABASE = os.environ.get('BENCHMARK_STOP_WORKER_DATABASE')
DOWNTIME = float(os.environ.get('BENCHMARK_STOP_WEB_DOWNTIME', 0))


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


def journal_rows(phase_id):
    query = (
        "import sqlite3,sys; db=sqlite3.connect('/observations/runner.sqlite'); "
        "print(*db.execute('SELECT written,pending_bytes FROM phases WHERE id=?', "
        "(sys.argv[1],)).fetchone())"
    )
    return tuple(map(int, subprocess.check_output(
        ['docker', 'exec', RUNNER, 'python', '-c', query, phase_id], text=True,
    ).split()))


def search_observations(snapshot):
    return [event for event in snapshot['events']
            if event.get('phase') == 'search' and 'delivery_sequence' in event]


def measure_worker_backlog(phase_id):
    with sqlite3.connect(Path(WORKER_DATABASE).as_uri() + '?mode=ro', uri=True) as db:
        cursor, = db.execute(
            'SELECT cursor FROM observation_imports WHERE phase_id=?', (phase_id,),
        ).fetchone()
    deadline = time.monotonic() + DOWNTIME
    peak = samples = 0
    while time.monotonic() < deadline:
        written, _ = journal_rows(phase_id)
        peak = max(peak, written - cursor)
        samples += 1
        time.sleep(0.5)
    return {'samples': samples, 'worker_cursor': cursor, 'peak_undelivered_observations': peak}


if __name__ == '__main__':
    created = json.loads(fetch('/api/runs', {'provider': 'Mock', 'defect': 'synthetic-typed',
                                            'generation_profile': 'technical', 'methods': ['C'],
                                            'budget': BUDGET}))
    run = '/api/runs/' + created['id']
    first = wait(run, lambda data: (
        len(search_observations(data)) >= MIN_OBSERVATIONS
        and any(event['stage'] == 'counterexample' for event in data['events'])
    ))
    phase_id = next(event['delivery_id'] for event in first['events'] if event['stage'] == 'phase_started')
    prefix = search_observations(first)
    before_stop = len(prefix)
    retained = {event['counterexample_id'] for event in first['events'] if event['stage'] == 'counterexample'}
    runner_before = journal_rows(phase_id)[0] if MIN_OBSERVATIONS else None
    subprocess.run(['docker', 'kill', '--signal', 'SIGKILL', SERVICE], check=True, stdout=subprocess.DEVNULL)
    backlog = None
    if SERVICE.endswith('-runner-1'):
        # Runner must stay down through the deadline. The evaluator's own
        # watchdog must stop the workload before any startup cleanup runs.
        time.sleep(BUDGET + 1)
        running = subprocess.check_output(
            ['docker', 'ps', '-q', '--filter', 'label=benchmark.run_id=' + created['id']],
            text=True,
        )
        assert not running.strip(), 'Evaluator was still running after the deadline'
    elif WORKER_DATABASE and DOWNTIME:
        backlog = measure_worker_backlog(phase_id)
    subprocess.run(['docker', 'start', SERVICE], check=True, stdout=subprocess.DEVNULL)
    final = wait(run, lambda data: any(event['stage'] == 'completed' for event in data['events']) and
                 len(search_observations(data)) >= before_stop)
    assert retained <= {event.get('counterexample_id') for event in final['events']}
    if MIN_OBSERVATIONS:
        # Completion and recovery can be published separately. Wait for the
        # durable Runner prefix to be imported and its acknowledgement applied.
        written, _ = journal_rows(phase_id)
        assert written >= runner_before >= before_stop
        if backlog:
            assert written >= backlog['worker_cursor'] + backlog['peak_undelivered_observations']
        final = wait(run, lambda data: len(search_observations(data)) == written)
        observations = search_observations(final)
        assert [event['delivery_sequence'] for event in observations] == list(range(1, written + 1))
        assert observations[:before_stop] == prefix
        deadline = time.monotonic() + 10
        while journal_rows(phase_id) != (written, 0):
            assert time.monotonic() < deadline, 'Recovered prefix was not acknowledged'
            time.sleep(0.2)
    session = '/api/sessions/' + created['session_id']
    report = json.loads(fetch(session + '/report'))
    assert report['intermediate'] and report['runs'][0]['observation_delivery_incomplete']
    assert report['runs'][0]['metrics'] == {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
    payload = fetch(session + '/export')
    with ZipFile(io.BytesIO(payload)) as archive, TemporaryDirectory() as directory:
        assert json.loads(archive.read('manifest.json'))['observation_delivery_incomplete']
        archive.extractall(directory)
        actual = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(actual) == json.loads(archive.read('metrics.json'))
    if output := os.environ.get('BENCHMARK_STOP_OUTPUT'):
        Path(output).write_bytes(payload)
    print(json.dumps({'session': created['session_id'], 'retained_findings': len(retained),
                      'before_stop': before_stop, 'delivered': len(search_observations(final)),
                      'runner_written_before_stop': runner_before, 'backlog': backlog,
                      'zip_sha256': sha256(payload).hexdigest(),
                      'intermediate': True, 'offline_recomputed': True}))
