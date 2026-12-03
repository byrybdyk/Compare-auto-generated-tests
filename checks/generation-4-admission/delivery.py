"""Inject delivery faults at the Worker transport boundary without Codex."""
import io
import json
import sqlite3
import subprocess
import sys
from http.client import IncompleteRead
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from app import accumulated_fixture as fixture, run_queue, web


def verify(kind):
    settings = web.RunSettings(defect='synthetic-typed', methods=['C'], generation_profile='technical')
    session, [run] = run_queue.enqueue(web.DATABASE, {**settings.model_dump(), 'provenance': fixture.PROVENANCE})
    _, claimed = run_queue.claim(web.DATABASE)
    case = {'id': 'empty', 'input': {'args': [[1], {'$tuple': [0, 0]}], 'kwargs': {}},
            'counterexample_id': 'retained'}

    def frames():
        yield json.dumps({'arguments': case}).encode()
        if kind == 'disconnect':
            raise IncompleteRead(b'')
        if kind == 'timeout':
            raise TimeoutError()
        if kind == 'incomplete_summary':
            yield json.dumps({'result': {'status': 'PASS', 'completed_checks': 2,
                                         'counters': {'counterexamples': 2}}}).encode()

    from contextlib import contextmanager

    @contextmanager
    def request(*_args, **_kwargs):
        yield frames()

    with patch.object(web, 'urlopen', request):
        web.run_fixture(run, web.RunSettings(**claimed))
    run_queue.finish(web.DATABASE, run, 'COMPLETED')
    _, report = web.report_snapshot(session)
    [row] = report['runs']
    assert row['observation_delivery_incomplete'] and report['intermediate']
    assert row['metrics'] == {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
    assert any(event.get('counterexample_id') == 'retained' for event in row['events'])
    with ZipFile(io.BytesIO(web.export_session(session).body)) as archive, TemporaryDirectory() as directory:
        assert json.loads(archive.read('manifest.json'))['observation_delivery_incomplete']
        archive.extractall(directory)
        actual = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(actual) == json.loads(archive.read('metrics.json'))
    print(kind, 'retained the finding and blocked negative metrics', flush=True)


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        web.DATABASE = Path(directory) / 'delivery.sqlite'
        with sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL)')
        run_queue.initialize(web.DATABASE)
        for fault in ('disconnect', 'timeout', 'incomplete_summary', 'truncated'):
            verify(fault)
