"""Load the production journal, Reports and SSE with already-observed synthetic events.

Run inside the separate Mock web container. No generated code or provider is run.
"""
import io
import json
import resource
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter, process_time
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZipFile

from app.web import DATABASE, save


def fetch(route, cursor=None):
    request = Request('http://127.0.0.1:8000' + route)
    if cursor:
        request.add_header('Last-Event-ID', str(cursor))
    with urlopen(request, timeout=60) as response:
        return response.read()


def timed(action):
    start = perf_counter()
    result = action()
    return result, perf_counter() - start


def measure(size, outcome, *, bulk=False):
    cpu = process_time()
    start = perf_counter()
    run, session = uuid4().hex, uuid4().hex
    settings = {'methods': ['C'], 'requirements': ['Full'], 'defect': 'synthetic-typed',
                'provider': 'Mock', 'provenance': {'protocol_version': 'generation-4'}}
    with sqlite3.connect(DATABASE) as db:
        db.execute('INSERT INTO sessions(session_id) VALUES (?)', (session,))
        db.execute('INSERT INTO jobs(session_id,run_id,number,settings,status,attempts) VALUES (?,?,?,?,?,?)',
                   (session, run, 1, json.dumps(settings), 'CANCELLED_DURING_EXECUTION', 1))
    save(run, {'stage': 'queued', 'provider': 'Mock', 'settings': settings})
    route = '/api/runs/' + run + '/stream'
    session_route = '/api/sessions/' + session
    counts = dict(sse_bytes=0, events=0, high_water=0)

    def consume(body):
        for line in body.splitlines():
            if line.startswith(b'id: '):
                value = int(line[4:])
                assert value > counts['high_water']
                counts['high_water'] = value
                counts['events'] += 1
        counts['sse_bytes'] += len(body)

    identifiers = set()
    def observation(index):
        wire = {'args': [index], 'kwargs': {}}
        evidence = {'id': 'property', 'input': wire, 'artifact_sha256': 'fixture'}
        if outcome == 'FAIL':
            event = dict(stage='counterexample', case_id='property', ordinal=index + 1, **evidence)
        else:
            event = dict(stage='check_result', revision='buggy', phase='search',
                         result={**evidence, 'status': 'PASS'}, artifact_sha256='fixture')
        return event

    def write_range(first, last):
        if bulk:
            with sqlite3.connect(DATABASE) as db:
                db.executemany('INSERT INTO events(run_id,payload) VALUES (?,?)',
                               ((run, json.dumps(observation(index))) for index in range(first, last)))
        else:
            for index in range(first, last):
                save(run, observation(index))

    midpoint = size // 2
    write_range(0, midpoint)
    with urlopen('http://127.0.0.1:8000' + route, timeout=60) as response:
        consume(response.readline() + response.readline() + response.readline())
    write_range(midpoint, size)
    write_seconds = perf_counter() - start
    save(run, {'stage': 'completed', 'reason': 'USER_CANCELLED', 'status': 'CANCELLED_DURING_EXECUTION',
               'metrics': {'D': 'UNKNOWN', 'F': 'UNKNOWN'}})
    with sqlite3.connect(DATABASE) as db:
        db.execute("UPDATE jobs SET status='CANCELLED_DURING_EXECUTION' WHERE run_id=?", (run,))
        total, log_bytes = db.execute('SELECT count(*),sum(length(payload)) FROM events WHERE run_id=?', (run,)).fetchone()
    body, sse_seconds = timed(lambda: fetch(route, counts['high_water']))
    consume(body)
    assert counts['events'] == total == size + 2
    for line in body.splitlines():
        if line.startswith(b'data: '):
            event = json.loads(line[6:])['event']
            if event['stage'] in {'counterexample', 'check_result'}:
                identifiers.add(event.get('result', event)['input']['args'][0])
    assert len(identifiers) == size
    report, report_seconds = timed(lambda: fetch(session_route + '/report'))
    archive, zip_seconds = timed(lambda: fetch(session_route + '/export'))
    with ZipFile(io.BytesIO(archive)) as bundle, tempfile.TemporaryDirectory() as directory:
        bundle.extractall(directory)
        offline, offline_seconds = timed(lambda: subprocess.check_output(
            [sys.executable, '-I', 'recompute.py'], cwd=directory))
        assert json.loads(offline) == json.loads(bundle.read('metrics.json'))
    sqlite_path = Path(DATABASE)
    sqlite_bytes = sum(path.stat().st_size for path in (sqlite_path, Path(str(sqlite_path) + '-wal')) if path.exists())
    return dict(size=size, outcome=outcome, session=session, run=run, bulk=bulk,
                client_cpu_seconds=process_time() - cpu,
                client_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                unique_observations=len(identifiers), sqlite_total_bytes=sqlite_bytes, log_bytes=log_bytes,
                write_seconds=write_seconds, sse_seconds=sse_seconds, report_seconds=report_seconds,
                report_bytes=len(report), zip_seconds=zip_seconds, zip_bytes=len(archive),
                offline_seconds=offline_seconds, **counts)


if __name__ == '__main__':
    for size in map(int, sys.argv[1:]):
        for outcome in ('PASS', 'FAIL'):
            print(json.dumps(measure(size, outcome, bulk=size >= 50000)), flush=True)
