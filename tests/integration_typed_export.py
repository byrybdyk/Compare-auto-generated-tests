"""Export an isolated synthetic typed session and recompute it offline."""
import asyncio
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from app import run_queue, web
from app.protocol_v2 import TYPED_EXECUTION, TYPED_PROTOCOL


async def response_zip(response):
    output = io.BytesIO()

    async def send(message):
        if message["type"] == "http.response.body":
            output.write(message.get("body", b""))

    async def receive():
        await asyncio.Event().wait()

    await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
    assert response.file.closed
    output.seek(0)
    return output


def main():
    settings = {'provider': 'Codex', 'defect': 'synthetic-typed', 'budget': 120,
                'methods': ['C'], 'requirements': ['Full'], 'repeats': 1,
                'queue_order': 'sequential', 'master_seed': 17,
                'generation_profile': 'technical', 'provenance': {
                    'protocol_version': TYPED_PROTOCOL, 'classification_version': TYPED_EXECUTION}}
    data = {'args': [{'$tuple': [1, [2]]}], 'kwargs': {'second': True, 'first': 2}}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        web.DATABASE = root / 'runs.sqlite'
        with web.sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
        run_queue.initialize(web.DATABASE)
        session, (run,) = run_queue.enqueue(web.DATABASE, settings)
        run_queue.claim(web.DATABASE)
        web.save(run, {'stage': 'counterexample', 'case_id': 'case', 'input': data})
        web.save(run, {'stage': 'completed', 'metrics': {'D': 1, 'F': 0},
                       'classification_version': TYPED_EXECUTION})
        run_queue.finish(web.DATABASE, run)
        with ZipFile(asyncio.run(response_zip(web.export_session(session)))) as archive:
            primary = json.loads(archive.read('primary.json'))
            candidate = next(event for event in primary['records'][0]['events']
                             if event['stage'] == 'counterexample')['input']
            assert list(candidate['kwargs']) == ['second', 'first'] and candidate == data
            assert 'environment/argument_wire.py' in archive.namelist()
            archive.extractall(root / 'export')
            report = json.loads(archive.read('metrics.json'))
        recomputed = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=root / 'export')
        assert json.loads(recomputed) == report
        assert report['runs'][0]['metrics'] == {'D': 1, 'F': 0}
        assert report['scientific_groups'] == []
    print('Typed counterexample ZIP preserves types and order and recomputes offline.')


if __name__ == '__main__':
    main()
