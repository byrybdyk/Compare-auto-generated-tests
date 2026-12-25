"""Exercise the admission matrix with controlled replies and the real Runner."""
import argparse
import io
import json
import os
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
from app.technical_execution import SCIENTIFIC_V1, SCIENTIFIC_V2
from fastapi import HTTPException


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


def check_pair(name, *, mixed=False, output_path=None):
    data = fixtures.load(name)
    settings = web.RunSettings(provider='Codex', defect=name, generation_profile='technical',
                               methods=['A', 'C'], requirements=['Full', 'Short'],
                               master_seed=fixtures.SEEDS[fixtures.FIXTURES[name]],
                               execution_order=SCIENTIFIC_V2 if mixed else None)
    with patch.object(web.app.state, 'queue_worker', create=True) as worker, patch.object(
            web, 'provider_unavailability', return_value=None):
        worker.done.return_value = False
        intent = 'generation-4-admission'
        if mixed:
            intent = (web.MANUAL_SCIENTIFIC_INTENT if fixtures.FIXTURES[name] == 'technical'
                      else web.MANUAL_SCIENTIFIC_CONTROL_INTENT)
            for enabled, header, status, candidate in (
                ('0', intent, 403, settings),
                ('1', 'generation-4-admission', 403, settings),
                ('1', intent, 422, settings.model_copy(update={'methods': ['C']})),
            ):
                with patch.dict(os.environ, {'BENCHMARK_MANUAL_SCIENTIFIC': enabled}):
                    try:
                        web.start(candidate, header)
                    except HTTPException as error:
                        assert error.status_code == status
                    else:
                        raise AssertionError('Unprotected admission request was accepted')
        queued = web.start(settings, intent)
    session = queued['session_id']
    for method, variant in [('A', 'Full'), ('A', 'Short'), ('C', 'Full'), ('C', 'Short')]:
        run, claimed = run_queue.claim(web.DATABASE)
        assert claimed['methods'] == [method] and claimed['requirements'] == [variant]
        if mixed:
            assert claimed['execution_order'] == (SCIENTIFIC_V1 if method == 'A' else SCIENTIFIC_V2)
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
    with web.session_report(session).file as exported:
        report = json.load(exported)
    assert not report['intermediate'] and not report['scientific_groups']
    assert len(report['runs']) == 4
    for row in report['runs']:
        assert row['protocol_version'] == 'generation-4'
        version = (SCIENTIFIC_V1 if row['method'] == 'A' else SCIENTIFIC_V2) if mixed else 'execution-4'
        assert row['classification_version'] == version
        assert {k: row['metrics'][k] for k in ('D', 'F')} == {'D': 1, 'F': 0}, row['metrics']
        assert not row['observation_delivery_incomplete']
        counters = row['execution_counters']
        if mixed:
            assert counters['completed_checks'] == counters['passes'] + counters['failures']
            assert counters['completed_checks'] == sum(
                phase['result']['counters']['completed_checks'] for phase in row['phases'])
            budget = row['execution_budget']
            assert budget['T'] == 120 and budget['available_per_revision'] == 120 - budget['G']
            assert set(budget['revision_seconds']) == {'buggy', 'fixed'}
            for revision, duration in budget['revision_seconds'].items():
                cleanup = sum(phase['result'].get('cleanup_seconds', 0) for phase in row['phases']
                              if phase['revision'] == revision)
                assert duration - cleanup <= budget['available_per_revision']
            if row['method'] == 'C':
                [plan] = [event for event in row['events'] if event['stage'] == 'replay_plan']
                assert [phase['phase'] for phase in row['phases']] == ['search', 'replay', 'explore']
                [selected] = plan['selected']
                replay = row['phases'][1]
                assert replay['artifact_sha256'] == selected['artifact_sha256']
                assert replay['selection']['id'] == selected['id']
                assert json.dumps(replay['selection']['input']) == json.dumps(selected['input'])
        assert row['execution_budget']['llm_requests'] == 1
        assert any(event['stage'] == 'artifact_saved' and event['code'].startswith('# checks-4')
                   for event in row['events'])
    with web.export_session(session).file as exported, ZipFile(exported) as archive, TemporaryDirectory() as directory:
        archive.extractall(directory)
        output = subprocess.check_output([sys.executable, '-I', 'recompute.py'], cwd=directory)
        assert json.loads(output) == json.loads(archive.read('metrics.json'))
    if mixed:
        pdf = web.session_experiment_summary(session, format='pdf-data')
        # FastAPI serializes this data for the short PDF renderer.
        assert [cell['runs'][0]['order'] for cell in pdf['cells']] == [SCIENTIFIC_V1] * 2 + [SCIENTIFIC_V2] * 2
        assert all(cell['runs'][0]['phases'] for cell in pdf['cells'])
        if output_path is not None:
            (output_path / f'{name}-pdf-data.json').write_text(json.dumps(pdf), encoding='utf-8')
            compact = web.session_report(session, compact=True)
            (output_path / f'{name}-report.json').write_text(json.dumps(compact), encoding='utf-8')
    print(json.dumps({'pair': name, 'controlled_requests': 4, 'offline_recomputed': True}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mixed', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.mixed:
        os.environ['BENCHMARK_MANUAL_SCIENTIFIC'] = '1'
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
        web.observation_delivery.initialize(web.DATABASE)
        for pair in fixtures.FIXTURES:
            check_pair(pair, mixed=args.mixed, output_path=args.output)
