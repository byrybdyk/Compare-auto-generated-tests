"""Exercise the actual Worker and report/ZIP paths with an offline Gateway double."""

import asyncio
import io
import json
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing, suppress
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from uuid import uuid4
from zipfile import ZipFile

from app import web
from app.codex_provider import CodexProvider, MODEL


STARTED = {'type': 'started', 'model': MODEL}
PREFLIGHT = {'type': 'error', 'code': 'PREFLIGHT_RPC_FAILED', 'rpc': 'model/list', 'failure': 'timeout'}
TOKEN = 'synthetic-only'
ANSWER = json.dumps({
    'source': 'from example import inc\ndef oracle(n): return inc(n) == n\n',
    'checks': [{'id': 'case', 'oracle': 'oracle', 'preconditions': [], 'args': [1], 'kwargs': {}}],
})


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def response(data, status):
    reply = io.BytesIO(data)
    reply.status = status
    return reply


class GatewayDouble:
    def __init__(self, clock, faults, elapsed=0.25):
        self.clock = clock
        self.elapsed = elapsed
        self.faults = list(faults)
        self.jobs = {}
        self.calls = []
        self.turns = Counter()
        self.cell = 0

    def client(self):
        provider = object.__new__(CodexProvider)
        provider.base = 'https://stub'
        provider.token = TOKEN
        provider.opener = self
        return provider

    def open(self, request, timeout):
        assert request.get_header('Authorization') == f'Bearer {TOKEN}'
        route = request.selector
        self.calls.append(route)
        if route == '/v1/generations':
            identifier = json.loads(request.data)['generation_id']
            assert identifier not in self.jobs
            mode = self.faults.pop(0) if self.faults else 'success'
            self.jobs[identifier] = (mode, self.cell)
            self.clock.now += 120 if mode == 'lost_at_deadline' else self.elapsed
            if mode in {'BUSY', 'SERVICE_UNAVAILABLE'}:
                status = 409 if mode == 'BUSY' else 503
                body = json.dumps({'code': mode, 'id': identifier, 'dispatch': 'not_sent'}).encode()
                raise HTTPError(request.full_url, status, mode, {}, response(body, status))
            if mode in {'lost_submit', 'lost_at_deadline'}:
                self.turns[self.cell] += 1
                raise URLError('response lost after dispatch')
            return response(json.dumps({'id': identifier}).encode(), 201)
        identifier, action = route.split('/')[-2:]
        mode, cell = self.jobs[identifier]
        if action == 'interrupt' and mode == 'lost_at_deadline':
            return response(b'{"accepted":true}', 202)
        if action == 'state':
            state = {'id': identifier, 'finished': True, 'terminal': True, 'started': mode != 'preflight'}
            if mode == 'lost_at_deadline':
                state.update(finished=False, terminal=False, started=False, dispatch='unknown')
            if mode == 'preflight':
                state.update(dispatch='not_sent', reason=PREFLIGHT['code'],
                             rpc=PREFLIGHT['rpc'], failure=PREFLIGHT['failure'], elapsed_seconds=self.elapsed)
            return response(json.dumps(state).encode(), 200)
        assert action == 'events'
        if mode == 'preflight':
            events = [PREFLIGHT]
        elif mode == 'quota':
            events = [{'type': 'error', 'code': 'WAITING_FOR_QUOTA', 'resetHint': 12345}]
        else:
            self.turns[cell] += 1
            self.cell += 1
            events = [STARTED, {'type': 'completed', 'result': {'answer': ANSWER}}]
        return response(b''.join(json.dumps(event).encode() + b'\n' for event in events), 200)


def fixture_context(*_):
    return {'buggy_code': 'def inc(n): return n', 'requirements': 'Synthetic input.',
            'interface': {'module': 'example', 'name': 'inc', 'signature': '(n)'}}


def generation_only(_method, context, budget, generate, _execute, publish, **_kwargs):
    publish({'stage': 'generation', 'budget': budget})
    _, spent = generate(context, budget)
    assert 0 < spent <= budget
    publish({'stage': 'completed', 'metrics': {'D': 0, 'F': 'UNKNOWN'}})


def setup(root, **settings):
    path = root / 'runs.sqlite'
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
    web.run_queue.initialize(path)
    web.observation_delivery.initialize(path)
    config = web.RunSettings(provider='Codex', defect='route_weight', generation_profile='technical',
                             master_seed=52187, provenance=web.codex_provenance('technical', admission=True)).model_dump()
    session_id, ids = web.run_queue.enqueue(path, {**config, **settings})
    return path, session_id, ids


async def drain(clock, path, session_id, stops):
    original = web.run_queue.claim

    def claim(database):
        clock.now += 0.01
        job = original(database, now=clock.now)
        if job is None:
            rows = web.run_queue.read_session(path, session_id)
            if rows[0]['status'] in stops or all(row['status'] == 'COMPLETED' for row in rows):
                raise StopAsyncIteration
            due = next((row['next_probe_at'] for row in rows
                        if row['status'] in {'WAITING_FOR_GATEWAY', 'WAITING_FOR_QUOTA'}), None)
            assert due is not None, rows[:2]
            clock.now = max(clock.now, due)
            return original(database, now=clock.now)
        return job

    with patch.object(web.run_queue, 'claim', claim):
        with suppress(StopAsyncIteration):
            await asyncio.wait_for(web.process_queue(), 45)


def check_long_queue(root):
    path, session_id, ids = setup(root, repeats=360)
    clock = Clock()
    # Fail selected admissions twice and mix three independent failure sources.
    faults = [mode for cell in range(360) for mode in (
        ['BUSY', 'preflight', 'success'] if cell % 10 == 0 else
        ['SERVICE_UNAVAILABLE', 'success'] if cell % 11 == 0 else
        ['quota', 'success'] if cell == 71 else ['success'])]
    gateway = GatewayDouble(clock, faults)
    with (patch.object(web, 'DATABASE', path), patch('app.run_queue.time', clock),
            patch('app.web.monotonic', clock), patch('app.codex_provider.monotonic', clock),
            patch.object(web, 'CodexProvider', gateway.client),
            patch.object(web.admission_fixtures, 'context', fixture_context),
            patch.object(web, 'run_versioned', generation_only)):
        asyncio.run(drain(clock, path, session_id, set()))
        assert gateway.turns == Counter({index: 1 for index in range(360)})
        with web.report_snapshot(session_id) as (primary, report, db):
            assert [row['id'] for row in report['runs']] == ids
            assert primary['summary']['completed'] == 360
            for row in report['runs']:
                attempts = row['generation_attempts']
                assert row['reason'] is None and attempts[-1]['reason'] == 'ARTIFACT_SAVED'
                assert row['generation_seconds'] == 0.25 * len(attempts)
                budget_g = row['generation_seconds'] - 0.25 * row['quota']['interruptions']
                assert row['budget_generation_seconds'] == budget_g
                assert row['execution_budget']['available_per_revision'] == 120 - budget_g
                assert all(item['elapsed_seconds'] == 0.25 for item in attempts)
            first = report['runs'][0]['generation_attempts']
            assert first[0]['evidence']['http_status'] == 409
            assert first[1]['evidence']['state']['rpc'] == 'model/list'
            assert first[2]['carried_seconds'] == 0.5
            assert report['runs'][11]['generation_attempts'][0]['evidence']['http_status'] == 503
            assert report['runs'][71]['quota']['interruptions'] == 1
            archive = root / 'synthetic.zip'
            web.write_session_zip(archive, primary, report, db)
        with ZipFile(archive) as bundle:
            metrics = json.loads(bundle.read('metrics.json'))
            bundle.extractall(root / 'export')
        recomputed = json.loads(subprocess.check_output(
            [sys.executable, '-I', '-B', str(root / 'export' / 'recompute.py')]))
        assert recomputed == metrics
        assert [row['generation_attempts'] for row in metrics['runs']] == [
            row['generation_attempts'] for row in report['runs']]
        assert TOKEN not in json.dumps(primary)
        assert TOKEN not in json.dumps(report)
        with ZipFile(archive) as bundle:
            assert all(TOKEN.encode() not in bundle.read(name) for name in bundle.namelist())
        print(f'360 cells, {len(gateway.jobs)} admissions, 360 distinct turns, exact cumulative G and ZIP parity')


def check_uncertain_and_budget(root):
    for mode, elapsed, faults, status, spent, reason in [
        ('ambiguous', 0.25, ['lost_submit'], 'PAUSED', 0.25, 'DISPATCH_UNCERTAIN'),
        ('ambiguous_at_deadline', 0.25, ['lost_at_deadline'], 'PAUSED', 120, 'DISPATCH_UNCERTAIN'),
        ('budget', 119.9375, ['preflight'], 'COMPLETED', 119.9375, 'BUDGET_EXHAUSTED'),
        ('limit', 0.25, ['preflight'] * 4, 'PAUSED', 1, 'GATEWAY_RETRIES_EXHAUSTED'),
    ]:
        folder = root / mode
        folder.mkdir()
        repeats = 2 if mode == 'ambiguous_at_deadline' else 1
        path, session_id, (run_id, *pending) = setup(folder, repeats=repeats)
        clock = Clock()
        gateway = GatewayDouble(clock, faults, elapsed)
        with (patch.object(web, 'DATABASE', path), patch('app.run_queue.time', clock),
                patch('app.web.monotonic', clock), patch('app.codex_provider.monotonic', clock),
                patch.object(web, 'CodexProvider', gateway.client),
                patch.object(web.admission_fixtures, 'context', fixture_context),
                patch.object(web, 'run_versioned', generation_only)):
            asyncio.run(drain(clock, path, session_id, {status}))
            assert len(gateway.jobs) == len(faults), (mode, gateway.calls, web.read(run_id)['events'][-3:])
            if status == 'PAUSED' and reason == 'DISPATCH_UNCERTAIN':
                identifier = next(iter(gateway.jobs))
                assert gateway.calls[-1] == f'/v1/generations/{identifier}/state'
                assert gateway.turns == {0: 1}
                assert not web.run_queue.resume(path, run_id)
            else:
                assert not gateway.turns
            rows = web.run_queue.read_session(path, session_id)
            assert [row['status'] for row in rows] == [status, *['QUEUED' for _ in pending]]
            assert isclose(web.run_queue.generation_spent(path, run_id), spent, abs_tol=1e-10), mode
            with web.report_snapshot(session_id) as (_, report, _):
                assert report['runs'][0]['reason'] == reason


def check_worker_restart(root):
    path, session_id, (run_id,) = setup(root)
    clock = Clock()
    gateway = GatewayDouble(clock, [])
    identifier = uuid4().hex
    gateway.jobs[identifier] = ('preflight', 0)
    web.run_queue.claim(path, now=clock.now)
    with (patch.object(web, 'DATABASE', path), patch('app.run_queue.time', clock),
          patch('app.web.monotonic', clock), patch('app.codex_provider.monotonic', clock),
          patch.object(web, 'CodexProvider', gateway.client),
          patch.object(web.admission_fixtures, 'context', fixture_context),
          patch.object(web, 'run_versioned', generation_only)):
        web.save(run_id, {'stage': 'attempt_started', 'attempt': 1, 'gateway_recovery_enabled': True,
                          'generation_budget': 120, 'carried_generation_seconds': 0, 'started_unix': clock.now})
        web.save(run_id, {'stage': 'generation_event', 'event': {'type': 'request', 'dispatch_unix': clock.now,
                                                                'payload': {'generation_id': identifier}}})
        clock.now += 50  # downtime is excluded by the durable Gateway elapsed time
        assert web.recover_codex_attempt(run_id, web.read(run_id)['events'])
        assert web.run_queue.read_session(path, session_id)[0]['status'] == 'WAITING_FOR_GATEWAY'
        assert web.run_queue.generation_spent(path, run_id) == 0.25
        assert web.run_queue.recover_interrupted(path) == []
        assert web.run_queue.claim(path, now=clock.now + 0.9) is None
        retried_id, configuration = web.run_queue.claim(path, now=clock.now + 1)
        assert retried_id == run_id
        assert web.run_queue.generation_spent(path, run_id) == 0.25
        web.run_fixture(run_id, web.RunSettings.model_validate(configuration))
        web.run_queue.finish(path, run_id)
        assert gateway.turns == {0: 1}
        with web.report_snapshot(session_id) as (_, report, _):
            assert report['runs'][0]['generation_seconds'] == 0.5


def check_mock_quota(root):
    path, session_id, _ = setup(root, provider='Mock', defect='score-fixture', provenance={},
                                scenario='quota_recover', budget=3)
    clock = Clock()
    runner_calls = []

    def runner(request, timeout):
        runner_calls.append(json.loads(request.data))
        return io.BytesIO(b'{"status":"PASS","duration":0.1}')

    with (patch.object(web, 'DATABASE', path), patch('app.run_queue.time', clock),
          patch.object(web, 'urlopen', runner)):
        asyncio.run(drain(clock, path, session_id, set()))
        with web.report_snapshot(session_id) as (_, report, _):
            run = report['runs'][0]
            assert run['attempts'] == 3 and run['quota']['interruptions'] == 2
            assert run['quota']['wait_seconds'] == 3
            assert len(runner_calls) == 1


if __name__ == '__main__':
    for check in (check_long_queue, check_uncertain_and_budget, check_worker_restart, check_mock_quota):
        with TemporaryDirectory() as output:
            check(Path(output))
