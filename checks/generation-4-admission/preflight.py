"""Exercise the admission matrix with controlled replies and the real Runner."""
import io
import json
import sqlite3
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from app import admission_fixtures as fixtures, protocol_v2 as protocol, run_queue, web
from app.argument_wire import decode_call
from app.codex_provider import CodexProvider, MAX_GATEWAY_EVENT_BYTES, MAX_GATEWAY_REQUEST_BYTES, versioned_requirements


def answer(method, data):
    module, function = data['module'], data['name']
    case = next(case for case in data['cases'] if case['different'] and 'want' in case)
    wire = {key: case[key] for key in ('args', 'kwargs')}
    call = decode_call(wire)
    expected = case['want']
    if module in {'intervals', 'journal'}:
        expected = list(map(tuple, expected))
    source = (f'from {module} import {function}\n'
              f'def oracle(*args, **kwargs):\n    try:\n'
              f'        return {function}(*args, **kwargs) == {expected!r}\n'
              '    except (ValueError, KeyError):\n        return False\n')
    check = dict(id='reference', oracle='oracle', preconditions=[])
    if method == 'A':
        check.update(wire)
    else:
        source += ('from hypothesis import strategies as st\n'
                   f'def strategy():\n    return st.just({call!r})\n')
        check['strategy'] = 'strategy'
    return json.dumps({'source': source, 'checks': [check]})


def check_pair(name):
    data = fixtures.load(name)
    settings = web.RunSettings(provider='Codex', defect=name, generation_profile='technical',
                               methods=['A', 'C'], requirements=['Full', 'Short'],
                               master_seed=fixtures.SEEDS[fixtures.FIXTURES[name]])
    with patch.object(web.app.state, 'queue_worker', create=True) as worker:
        worker.done.return_value = False
        queued = web.start(settings, 'generation-4-admission')
    session = queued['session_id']
    for method, variant in [('A', 'Full'), ('A', 'Short'), ('C', 'Full'), ('C', 'Short')]:
        run, claimed = run_queue.claim(web.DATABASE)
        assert claimed['methods'] == [method] and claimed['requirements'] == [variant]
        raw = answer(method, data)
        requests = []
        provider = object.__new__(CodexProvider)

        def request(route, _budget, payload=None):
            if route == '/v1/generations':
                requests.append(payload)
                assert payload['context'] == data['buggy']
                assert payload['requirements'] == versioned_requirements(
                    protocol.ACCUMULATED_PROMPTS[method],
                    {key: data[key] for key in ('module', 'name', 'signature')},
                    data[variant.lower()], protocol.response_schema(method, protocol.ACCUMULATED_ARTIFACT))
                return io.BytesIO(json.dumps({'id': payload['generation_id']}).encode())
            assert route == f"/v1/generations/{requests[0]['generation_id']}/events"
            events = [{'type': 'started', 'model': 'gpt-6.2-sol'},
                      {'type': 'completed', 'result': {'answer': raw}}]
            return io.BytesIO(''.join(json.dumps(event) + '\n' for event in events).encode())

        provider.request = request
        with patch.object(web, 'CodexProvider', return_value=provider):
            web.run_fixture(run, web.RunSettings(**claimed))
        assert len(requests) == 1
        run_queue.finish(web.DATABASE, run, 'COMPLETED')
    _, report = web.report_snapshot(session)
    assert not report['intermediate'] and not report['scientific_groups']
    assert len(report['runs']) == 4
    for row in report['runs']:
        assert row['protocol_version'] == 'generation-4'
        assert row['classification_version'] == 'execution-4'
        assert row['metrics'] == {'D': 1, 'F': 0}, (name, row['method'], row['metrics'])
        assert row['execution_budget']['llm_requests'] == 1
        assert any(event['stage'] == 'artifact_saved' and event['code'].startswith('# checks-4')
                   for event in row['events'])
    with ZipFile(io.BytesIO(web.export_session(session).body)) as archive, TemporaryDirectory() as directory:
        archive.extractall(directory)
        output = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(output) == json.loads(archive.read('metrics.json'))
    print(json.dumps({'pair': name, 'controlled_requests': 4, 'offline_recomputed': True}), flush=True)


if __name__ == '__main__':
    config = json.loads((fixtures.ROOT / 'candidate-configuration.json').read_text(encoding='utf-8'))
    assert config['gateway_request_bytes'] == MAX_GATEWAY_REQUEST_BYTES
    assert config['gateway_events_bytes'] == MAX_GATEWAY_EVENT_BYTES
    for method, prompt in protocol.ACCUMULATED_PROMPTS.items():
        assert sha256(prompt.encode()).hexdigest() == config['prompt_sha256'][method]
        assert protocol.content_hash(protocol.response_schema(method, protocol.ACCUMULATED_ARTIFACT)) == (
            config['canonical_schema_sha256'][method])
    with TemporaryDirectory() as directory:
        web.DATABASE = Path(directory) / 'preflight.sqlite'
        with sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL)')
        run_queue.initialize(web.DATABASE)
        for pair in fixtures.FIXTURES:
            check_pair(pair)
