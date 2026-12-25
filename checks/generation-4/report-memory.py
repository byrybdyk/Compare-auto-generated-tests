"""Compare Reports and ZIP on the same offline SQLite snapshot.

Run seed once and measure in a fresh Linux Web process for each sample.
The ASGI application runs without its worker lifespan or any providers.
"""
import argparse
import asyncio
import hashlib
import json
import resource
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time
from zipfile import ZipFile


def seed(archive):
    from app.web import DATABASE

    with ZipFile(archive) as bundle:
        primary = json.loads(bundle.read('primary.json'))
    with sqlite3.connect(DATABASE) as db:
        records = primary['records']
        position = 0
        for session, rows in (('archived', records), ('synthetic', [{
            'id': 'synthetic', 'number': 1, 'status': 'COMPLETED', 'attempts': 1,
            'settings': {'methods': ['C'], 'requirements': ['Short'], 'provider': 'Mock',
                         'defect': 'synthetic-typed', 'provenance': {'protocol_version': 'generation-4'}},
            'events': ({'stage': 'check_result', 'revision': 'buggy', 'phase': 'search',
                        'result': {'id': 'property', 'status': 'PASS', 'check_started': True,
                                   'input': {'args': [index, 'данные' * 50], 'kwargs': {}}}}
                       for index in range(100000)),
        }])):
            db.execute('INSERT INTO sessions(session_id) VALUES (?)', (session,))
            for row in rows:
                db.execute('INSERT INTO jobs(session_id,run_id,number,position,settings,status,attempts) VALUES (?,?,?,?,?,?,?)',
                           (session, row['id'], row['number'], position, json.dumps(row['settings']), row['status'], row['attempts']))
                db.executemany('INSERT INTO events(run_id,payload) VALUES (?,?)',
                               ((row['id'], json.dumps(event, ensure_ascii=False)) for event in row['events']))
                position += 1


async def measure(session, endpoint, output):
    from app.web import app

    path = f'/api/sessions/{session}/{endpoint}'
    size = 0
    with output.open('wb') as target:
        async def send(message):
            nonlocal size
            if message['type'] == 'http.response.start':
                assert message['status'] == 200, message['status']
            elif message['type'] == 'http.response.body':
                size += target.write(message.get('body', b''))

        async def receive():
            await asyncio.Event().wait()

        cpu, start = process_time(), perf_counter()
        await app({'type': 'http', 'method': 'GET', 'path': path, 'headers': [],
                   'query_string': b'', 'asgi': {'spec_version': '2.4'}}, receive, send)
        print(json.dumps({'session': session, 'endpoint': endpoint, 'bytes': size,
                          'cpu_s': process_time() - cpu, 'wall_s': perf_counter() - start,
                          'peak_mib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}))


def report(path):
    data = json.loads(path.read_bytes())
    del data['captured_at']
    return data


def verify(before, after, archive=None):
    expected_report = report(before.with_suffix('.json'))
    assert expected_report == report(after.with_suffix('.json'))
    expected_metrics = {key: value for key, value in expected_report.items()
                        if key not in {'session_id', 'summary'}}
    primary = None
    data_hashes = None
    for path in (before, after):
        with ZipFile(path.with_suffix('.zip')) as bundle, TemporaryDirectory() as directory:
            manifest = json.loads(bundle.read('manifest.json'))
            expected_members = set(manifest['files'])
            assert expected_members == set(bundle.namelist()) - {'manifest.json'}
            for name, digest in manifest['files'].items():
                with bundle.open(name) as member:
                    assert hashlib.file_digest(member, 'sha256').hexdigest() == digest, name
            bundle.extractall(directory)
            recomputed = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
            metrics = json.loads(bundle.read('metrics.json'))
            assert json.loads(recomputed) == metrics == expected_metrics
            payload = json.loads(bundle.read('primary.json'))
            del payload['captured_at']
            assert payload['summary'] == manifest['summary']
            for record, run in zip(payload['records'], metrics['runs'], strict=True):
                assert record['id'] == run['id']
                assert record['events'] == run['events'] == json.loads(bundle.read(f"runs/{run['id']}/events.json"))
            stable_hashes = {name: digest for name, digest in manifest['files'].items()
                             if name.endswith('.csv') or '/artifacts/' in name}
            if primary is None:
                primary = payload
                data_hashes = stable_hashes
            else:
                assert payload == primary
                assert stable_hashes == data_hashes
    if archive:
        with ZipFile(archive) as bundle, TemporaryDirectory() as directory:
            source = json.loads(bundle.read('primary.json'))
            assert primary['records'] == source['records']
            bundle.extractall(directory)
            recomputed = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
            assert json.loads(recomputed) == json.loads(bundle.read('metrics.json'))
    print('Reports, primary records, member hashes and independent metrics agree.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('seed').add_argument('archive', type=Path)
    run = commands.add_parser('measure')
    run.add_argument('session', choices=['archived', 'synthetic'])
    run.add_argument('endpoint', choices=['report', 'export'])
    run.add_argument('output', type=Path)
    compare = commands.add_parser('verify')
    compare.add_argument('before', type=Path)
    compare.add_argument('after', type=Path)
    compare.add_argument('--archive', type=Path)
    args = parser.parse_args()
    if args.command == 'seed':
        seed(args.archive)
    elif args.command == 'measure':
        asyncio.run(measure(args.session, args.endpoint, args.output))
    else:
        verify(args.before, args.after, args.archive)
