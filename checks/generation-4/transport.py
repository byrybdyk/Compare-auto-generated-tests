"""Exercise controlled gateway answers through the Worker and real Runner."""
import io
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile

from app import accumulated_fixture as fixture, protocol_v2 as protocol, run_queue, web
from app.codex_provider import CodexProvider, GenerationFailure


def publish_fixture(destination, session, run):
    with sqlite3.connect(web.DATABASE) as source, sqlite3.connect(destination) as db:
        job = source.execute('SELECT session_id,run_id,number,settings,status,attempts FROM jobs WHERE run_id=?',
                             (run,)).fetchone()
        db.execute('INSERT INTO sessions(session_id) VALUES (?)', (session,))
        db.execute('INSERT INTO jobs(session_id,run_id,number,settings,status,attempts) VALUES (?,?,?,?,?,?)', job)
        db.executemany('INSERT INTO events(run_id,payload) VALUES (?,?)',
                       source.execute('SELECT run_id,payload FROM events WHERE run_id=? ORDER BY id', (run,)))


def answer(method, count, size, *, nested=False):
    source = ['from measurements import window_total', 'from hypothesis import strategies as st']
    checks = []
    for index in range(count):
        name = f'case_{index}'
        source.append(f'def {name}(readings, window): return window_total(readings, window) == {index}')
        check = dict(id=name, oracle=name, preconditions=[])
        if method == 'A':
            check.update(args=[[index, 0], {'$tuple': [0, 1]}], kwargs={})
            if nested and index == 0:
                check['args'][0] = [{'$dict': [['text', ['\u2603' * 1000]], ['values', list(range(4000))]]}]
                source[-1] = (f'def {name}(readings, window):\n'
                              '    try: window_total(readings, window)\n'
                              '    except ValueError: return True\n'
                              '    return False')
        else:
            source.append(f'def draw_{index}(): return st.just({{"args": [[{index}, 0], (0, 1)], "kwargs": {{}}}})')
            check['strategy'] = f'draw_{index}'
        checks.append(check)
    result = {'checks': checks, 'source': '\n'.join(source) + '\n# Python "quotes" \\ backslash \u2603\n#'}
    current = len(protocol.build_artifact(result, method, fixture.TARGET, artifact_version='checks-4').encode())
    padding = size - current
    assert padding >= 0, (current, size)
    result['source'] += 'x' * padding
    return json.dumps(result, ensure_ascii=False)


def measure(method, count, size, error=None, *, nested=False):
    raw = answer(method, count, size, nested=nested)
    started = perf_counter()
    provider = object.__new__(CodexProvider)
    requests = []

    def request(route, _budget, data=None):
        if route == '/v1/generations':
            requests.append(data)
            return io.BytesIO(json.dumps({'id': data['generation_id']}).encode())
        events = [{'type': 'started', 'model': 'gpt-6.2-sol'}]
        if error == 'incomplete':
            events.append({'type': 'delta', 'text': raw[:100]})
        elif error == 'malformed_event':
            return io.BytesIO((json.dumps(events[0]) + '\n{bad json\n').encode())
        else:
            events.append({'type': 'completed', 'result': {'answer': raw if error is None else raw[:-1]}})
        return io.BytesIO(('\n'.join(json.dumps(event, ensure_ascii=False) for event in events) + '\n').encode())

    provider.request = request
    metadata = {**fixture.PROVENANCE, 'provider': 'Codex'}
    settings = {'methods': [method], 'requirements': ['Full'], 'defect': 'synthetic-typed',
                'repeats': 1, 'budget': 120, 'generation_profile': 'technical', 'provider': 'Mock',
                'master_seed': 17, 'queue_order': 'sequential', 'provenance': fixture.PROVENANCE}
    session, [run] = run_queue.enqueue(web.DATABASE, settings)
    _, claimed = run_queue.claim(web.DATABASE)
    configured = web.RunSettings(**claimed).model_copy(update={'provider': 'Codex', 'provenance': metadata})
    with patch.object(web, 'CodexProvider', return_value=provider), patch.object(web, 'codex_provenance', return_value=metadata):
        try:
            web.run_fixture(run, configured)
        except GenerationFailure as exc:
            assert error or size > 65536, exc
            failure = exc.code
        else:
            assert error is None and size <= 65536
            failure = None
    with sqlite3.connect(web.DATABASE) as db:
        db.execute("UPDATE jobs SET status='COMPLETED' WHERE run_id=?", (run,))
    _, report = web.report_snapshot(session)
    events = report['runs'][0]['events']
    phases = [event for event in events if event['stage'] == 'phase_result']
    final_answer = next((event['event']['result']['answer'] for event in events
                         if event.get('event', {}).get('type') == 'completed'), None)
    if error is None:
        assert final_answer == raw
    if failure is None:
        [saved] = [event for event in events if event['stage'] == 'artifact_saved']
        assert len(saved['code'].encode()) == size
        assert [event['result']['completed_checks'] for event in phases] == [count, count]
    assert len(requests) == 1
    export = web.export_session(session)
    with ZipFile(io.BytesIO(export.body)) as archive:
        assert json.loads(archive.read('primary.json'))['records'][0]['events'] == events
    return dict(method=method, count=count, artifact_bytes=size, answer_bytes=len(raw.encode()), nested=nested,
                error=error, rejection=failure, phases=len(phases), zip_bytes=len(export.body),
                seconds=perf_counter() - started, session=session, run=run)


if __name__ == '__main__':
    browser_database = web.DATABASE if sys.argv[1:] == ['--browser-fixture'] else None
    with TemporaryDirectory() as directory:
        web.DATABASE = Path(directory) / 'transport.sqlite'
        with sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL)')
        run_queue.initialize(web.DATABASE)
        for method, count, size in [('A', 50, 16384), ('A', 100, 32768), ('A', 150, 65535),
                                    ('A', 150, 65536), ('A', 150, 65537), ('C', 10, 16384),
                                    ('C', 20, 32768), ('C', 25, 65536)]:
            print(json.dumps(measure(method, count, size)), flush=True)
        for error in ('incomplete', 'malformed_event', 'malformed_answer'):
            print(json.dumps(measure('A', 50, 16384, error)), flush=True)
        nested_result = measure('A', 1, 65536, nested=True)
        if browser_database:
            publish_fixture(browser_database, nested_result['session'], nested_result['run'])
        print(json.dumps(nested_result), flush=True)
