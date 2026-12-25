"""Verify session Reports, resumed SSE and ZIP for completed isolated checks."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from urllib.request import Request, urlopen
from zipfile import ZipFile


def timed(action):
    start = perf_counter()
    value = action()
    return value, perf_counter() - start


def fetch(url):
    with urlopen(url, timeout=120) as response:
        return response.read()


def post(url, payload, headers=None):
    request = Request(url, data=json.dumps(payload).encode(),
                      headers={'Content-Type': 'application/json', **(headers or {})})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def cancel_mock(base, database, threshold):
    created = post(base + '/api/runs', {
        'provider': 'Mock', 'defect': 'synthetic-typed',
        'generation_profile': 'technical', 'methods': ['C'],
    })
    run_id = created['id']
    deadline = perf_counter() + 60
    with sqlite3.connect(database) as db:
        while perf_counter() < deadline:
            checkpoint = db.execute(
                'SELECT phase_id,cursor FROM observation_imports WHERE run_id=? AND finished=0',
                (run_id,),
            ).fetchone()
            if checkpoint and checkpoint[1] >= threshold:
                break
            sleep(0.1)
        else:
            raise TimeoutError('Active Search did not reach the requested observation count')
    post(f"{base}/api/sessions/{created['session_id']}/cancel", {},
         {'X-Benchmark-Intent': 'cancel-session'})
    deadline = perf_counter() + 60
    with sqlite3.connect(database) as db:
        while perf_counter() < deadline:
            cursor, finished, ack_pending = db.execute(
                'SELECT cursor,finished,ack_pending FROM observation_imports WHERE phase_id=?',
                (checkpoint[0],),
            ).fetchone()
            status, = db.execute('SELECT status FROM jobs WHERE run_id=?', (run_id,)).fetchone()
            if status == 'CANCELLED_DURING_EXECUTION' and finished and not ack_pending:
                assert cursor >= checkpoint[1]
                break
            sleep(0.1)
        else:
            raise TimeoutError('Cancellation or journal acknowledgement did not finish')
    snapshot = json.loads(fetch(f'{base}/api/runs/{run_id}'))
    terminal = snapshot['events'][-1]
    assert terminal['stage'] == 'completed' and terminal['reason'] == 'USER_CANCELLED'
    assert terminal['metrics'] == {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
    return {'new_run_id': run_id, 'primary_events': len(snapshot['events']),
            'metrics': terminal['metrics'], 'before_cancel': checkpoint[1],
            'journal_final_cursor': cursor, 'delivery_id': checkpoint[0]}


def check_stream(url, database, run_id, primary_events):
    counts = []
    matched = 0
    wire_bytes = 0
    with sqlite3.connect(database) as db:
        expected = db.execute(
            'SELECT id,payload FROM events WHERE run_id=? ORDER BY id', (run_id,),
        )
        cursor = 0
        for limit in (500, None):
            request = Request(url, headers={'Last-Event-ID': str(cursor)})
            count = 0
            stream_id = None
            with urlopen(request, timeout=120) as response:
                for line in response:
                    wire_bytes += len(line)
                    if line.startswith(b'id: '):
                        stream_id = int(line[4:])
                    if not line.startswith(b'data: '):
                        continue
                    entry = json.loads(line[6:])
                    event_id, payload = next(expected)
                    assert cursor < event_id == entry['id'] == stream_id
                    assert json.loads(payload) == entry['event'] == primary_events[matched]
                    cursor = stream_id
                    stream_id = None
                    matched += 1
                    count += 1
                    if count == limit:
                        break
            counts.append(count)
        assert next(expected, None) is None
    return counts, wire_bytes


def phase_cost(events):
    phases = {}
    for event in events:
        if event['stage'] != 'phase_result':
            continue
        key = event['revision'] + '/' + event['phase']
        result = event['result']
        row = phases.setdefault(key, {'status': Counter(), 'seconds': [], 'completed_checks': 0})
        row['status'][result['status']] += 1
        row['completed_checks'] += result.get('completed_checks', 0)
        if isinstance(result.get('duration'), (int, float)):
            row['seconds'].append(result['duration'])
    for row in phases.values():
        durations = row.pop('seconds')
        row.update(total_seconds=sum(durations), timed_invocations=len(durations))
        if durations:
            row.update(min_seconds=min(durations), max_seconds=max(durations))
    return phases


def measure(base, database, source, output):
    run_id = source['new_run_id']
    with sqlite3.connect(database) as db:
        session_id, = db.execute('SELECT session_id FROM jobs WHERE run_id=?', (run_id,)).fetchone()
        assert db.execute('PRAGMA quick_check').fetchone() == ('ok',)
    route = f'{base}/api/sessions/{session_id}'
    report_bytes, report_seconds = timed(lambda: fetch(route + '/report'))
    zip_bytes, zip_seconds = timed(lambda: fetch(route + '/export'))
    output.write_bytes(zip_bytes)
    with ZipFile(output) as bundle, TemporaryDirectory() as directory:
        manifest = json.loads(bundle.read('manifest.json'))
        assert not manifest['scientific']
        assert set(bundle.namelist()) == set(manifest['files']) | {'manifest.json'}
        for name, digest in manifest['files'].items():
            with bundle.open(name) as member:
                assert hashlib.file_digest(member, 'sha256').hexdigest() == digest
        primary = json.loads(bundle.read('primary.json'))
        [record] = primary['records']
        events = record['events']
        assert record['id'] == run_id and len(events) == source['primary_events']
        deliveries = {}
        for event in events:
            if 'delivery_sequence' in event:
                delivery_id = event['delivery_id']
                position = deliveries.get(delivery_id, 0) + 1
                assert position == event['delivery_sequence']
                deliveries[delivery_id] = position
        for event in events:
            if event['stage'] == 'phase_result' and 'delivery_id' in event:
                result = event['result']
                count = deliveries.get(event['delivery_id'], 0)
                assert count == result['delivered_observations']
                if not result['observation_delivery_incomplete']:
                    assert count == result['runner_observations']
        expected = json.loads(bundle.read('metrics.json'))
        [row] = expected['runs']
        assert json.loads(report_bytes)['runs'][0]['events'] == row['events'] == events
        assert row['metrics'] == source['metrics']
        bundle.extractall(directory)
        recalculated, offline_seconds = timed(lambda: subprocess.check_output(
            [sys.executable, '-I', 'recompute.py'], cwd=directory,
        ))
        assert json.loads(recalculated) == expected

    (segments, sse_bytes), sse_seconds = timed(lambda: check_stream(
        f'{base}/api/runs/{run_id}/stream', database, run_id, events,
    ))
    assert sum(segments) == len(events)
    terminal = next(e for e in reversed(events) if e['stage'] == 'completed')
    return {
        'session_id': session_id, 'events': len(events), 'seeds': record['settings']['seeds'],
        'report_bytes': len(report_bytes), 'report_seconds': report_seconds,
        'zip_bytes': len(zip_bytes), 'zip_seconds': zip_seconds,
        'zip_sha256': hashlib.sha256(zip_bytes).hexdigest(),
        'offline_seconds': offline_seconds, 'sse_segments': segments, 'sse_seconds': sse_seconds,
        'sse_bytes': sse_bytes, 'durable_observations': sum(deliveries.values()),
        'phase_cost': phase_cost(events),
        'recheck_outcomes': dict(Counter(e['reproduction'] for e in events if e['stage'] == 'recheck')),
        'replay_outcomes': dict(Counter(e['result']['status'] for e in terminal.get('replays', []))),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='ZIP path')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source', type=Path, help='JSON aggregate from reexecute.py')
    mode.add_argument('--cancel-after', type=int, help='Cancel a new Mock run after this many observations')
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--database', type=Path, default=Path('/data/runs.sqlite'))
    args = parser.parse_args()
    if args.cancel_after is not None and args.cancel_after <= 0:
        parser.error('--cancel-after must be positive')
    source = (json.loads(args.source.read_bytes()) if args.source else
              cancel_mock(args.base, args.database, args.cancel_after))
    result = measure(args.base, args.database, source, args.output)
    if args.cancel_after:
        assert result['durable_observations'] == source['journal_final_cursor']
        result['cancellation'] = source
    print(json.dumps(result))
