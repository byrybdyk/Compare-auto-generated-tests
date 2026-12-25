"""Verify scientific execution on an isolated Mock-only Web and Runner stack."""

import io
import os
import json
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from app.accumulated_fixture import PROVENANCE, TARGET
from app.execution_diagnostics import diagnostic_snapshot
from app.protocol_v2 import build_artifact, ACCUMULATED_ARTIFACT
from app.technical_execution import SCIENTIFIC_V1, SCIENTIFIC_V2


ROOT = os.environ.get('BENCHMARK_URL', 'http://127.0.0.1:8000')
SETTINGS = dict(defect='synthetic-typed', generation_profile='technical', execution_order=SCIENTIFIC_V1)


def api(path, body=None):
    request = Request(ROOT + path, data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=30) as response:
        return response.read()


def check_zip(data, expected):
    with tempfile.TemporaryDirectory() as output, ZipFile(io.BytesIO(data)) as archive:
        report = json.loads(archive.read('metrics.json'))
        assert not report['scientific_groups']
        assert [row['metrics'] for row in report['runs']] == expected
        archive.extractall(output)
        recalculated = json.loads(subprocess.check_output([sys.executable, Path(output) / 'recompute.py']))
        if recalculated != report:
            different = [key for key, value in report.items() if value != recalculated.get(key)]
            fields = [
                (record['method'], [key for key, value in record.items() if value != computed.get(key)])
                for record, computed in zip(report['runs'], recalculated['runs']) if record != computed
            ]
            raise AssertionError(f'Offline report mismatch in {different}, run fields {fields}')


def mock():
    duplicate = {**SETTINGS, 'provider': 'Ollama'}
    try:
        api('/api/runs', duplicate)
    except HTTPError as error:
        assert error.code == 422
    else:
        raise AssertionError('The scientific profile accepted a model provider')
    session = json.loads(api('/api/runs', {**SETTINGS, 'methods': ['A', 'C']}))
    path = '/api/sessions/' + session['session_id']
    deadline = time.monotonic() + 500
    while time.monotonic() < deadline:
        report = json.loads(api(path + '/report?compact=true'))
        if all(row['status'] == 'COMPLETED' for row in report['runs']):
            break
        time.sleep(1)
    else:
        raise AssertionError('Mock queue did not complete')
    expected = [dict(D=0, F=0, F_all=0), dict(D=1, F=0, F_all=0)]
    assert [row['metrics'] for row in report['runs']] == expected
    for run_id, metrics in zip(session['run_ids'], expected):
        events = json.loads(api('/api/runs/' + run_id + '/monitor?compact=true'))['entries']
        assert events[-1]['event']['metrics'] == metrics
    check_zip(api(path + '/export'), expected)
    print('Mock A/C, Monitor, Report, ZIP and standalone recompute verified', flush=True)


def diagnostics():
    for method, order, expected in (
        ('A', SCIENTIFIC_V1, dict(D=0, F=0, F_all=0)),
        ('C', SCIENTIFIC_V2, dict(D=1, F=0, F_all=0)),
    ):
        session = json.loads(api('/api/runs', {**SETTINGS, 'methods': [method], 'execution_order': order}))
        session_path = '/api/sessions/' + session['session_id']
        run_path = '/api/runs/' + session['id']
        with urlopen(ROOT + run_path + '/stream', timeout=20) as stream:
            cursor = int(stream.readline().split(b':', 1)[1])
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            [run] = json.loads(api(session_path + '/report?compact=true'))['runs']
            if run['status'] == 'COMPLETED':
                break
            time.sleep(1)
        else:
            raise AssertionError('Mock queue did not complete')
        request = Request(ROOT + run_path + '/stream', headers={'Last-Event-ID': str(cursor)})
        with urlopen(request, timeout=30) as stream:
            replayed = [int(line.split(b':', 1)[1]) for line in stream if line.startswith(b'id:')]
        raw = json.loads(api(run_path))
        assert replayed == [entry['id'] for entry in raw['entries'] if entry['id'] > cursor]
        assert run['metrics'] == expected
        summary = run['execution_diagnostics']
        monitor = json.loads(api(run_path + '/monitor?compact=true'))
        assert monitor['cursor'] == raw['cursor']
        assert monitor['diagnostics'] == summary == json.loads(api(run_path + '/monitor?diagnostics_only=true'))['diagnostics']
        [pdf] = json.loads(api(session_path + '/pdf-evidence'))['runs']
        assert pdf['execution_diagnostics'] == summary
        for evidence in summary['evidence']:
            position = evidence['event_index']
            if position is not None:
                assert json.loads(api(f'{run_path}/evidence/{position}')) == raw['events'][position]
        archived = api(session_path + '/export')
        with ZipFile(io.BytesIO(archived)) as bundle:
            assert json.loads(bundle.read('metrics.json'))['runs'][0]['execution_diagnostics'] == summary
        check_zip(archived, [expected])
        html = api(session_path + '/experiment-summary').decode()
        assert 'Сверка диагностических счётчиков' in html
        if method == 'A':
            assert {row['observed_calls'] for row in summary['typed_calls']} == {100}
        else:
            assert summary['replay']['planned'] == summary['replay']['completed'] > 0
            assert summary['exploration']['completed_checks'] > 0
            assert any(row['early'] for row in summary['rechecks'])
        print(order, method, session['session_id'], session['id'], 'diagnostics and SSE resume verified', flush=True)


def run_saved(web, settings, code, duration, *, seeds=None, source=None):
    settings = web.RunSettings(**settings, provenance={
        **PROVENANCE, 'classification_version': settings['execution_order']})
    session, [run_id] = web.run_queue.enqueue(web.DATABASE, settings.model_dump())
    claimed, configuration = web.run_queue.claim(web.DATABASE)
    assert run_id == claimed
    if seeds is not None:
        configuration['seeds'] = seeds
    if source:
        web.save(run_id, {'stage': 'technical_reexecution', 'source_run_id': source})
    web.run_fixture(run_id, web.RunSettings(**configuration), archived_artifact=(code, duration))
    web.run_queue.finish(web.DATABASE, run_id)
    with web.report_snapshot(session) as (primary, report, db):
        [row] = report['runs']
        assert row['execution_budget']['llm_requests'] == 0
        assert not row['observation_delivery_incomplete'], row
        archive = io.BytesIO()
        web.write_session_zip(archive, primary, report, db)
    check_zip(archive.getvalue(), [row['metrics']])
    return web.read(run_id)['events']


def schedule(web):
    source = '''from measurements import window_total

active = False

def setup(readings, window):
    global active
    active = True
    return True

def unstable(readings, window):
    return not active

def first(readings, window):
    return window_total(readings, window) == 0

def second(readings, window):
    return window_total(readings, window) == 2

def last(readings, window):
    return False

def ambiguous(readings, window):
    return window_total(readings, window) == 0

def expected(readings, window):
    try:
        window_total(readings, window)
    except ValueError:
        return True
    return False
'''
    checks = [
        dict(id=name, oracle=name, preconditions=[], args=[readings, {'$tuple': [0, 0]}], kwargs={})
        for name, readings in [('setup', [1]), ('unstable', [1]), ('first', [1]), ('second', [2]), ('last', [3]),
                               ('ambiguous', ['bad']), ('expected', ['bad'])]
    ]
    code = build_artifact({'source': source, 'checks': checks}, 'A', TARGET, artifact_version=ACCUMULATED_ARTIFACT)
    events = run_saved(web, SETTINGS, code, 1)
    assert events[-1]['metrics'] == dict(D=1, F=1, F_all=1)
    for revision, expected in [('buggy', 'first'), ('fixed', 'second')]:
        findings = {event['counterexample_id']: event['id'] for event in events
                    if event['stage'] == 'finding' and event['revision'] == revision}
        early = [(index, findings[event['counterexample_id']]) for index, event in enumerate(events)
                 if event['stage'] == 'early_recheck' and event['revision'] == revision]
        assert [name for _, name in early] == ['unstable', expected]
        assert [events[index]['result']['status'] for index, _ in early] == ['PASS', 'FAIL']
        late = next(index for index, event in enumerate(events) if event['stage'] == 'phase_started'
                    and event['revision'] == revision and event['phase'] == 'recheck')
        last = next(index for index, event in enumerate(events) if event['stage'] == 'check_result'
                    and event['revision'] == revision and event['result']['id'] == 'last')
        assert early[-1][0] < last < late
    assert sum(event.get('result', {}).get('status') == 'UNEXPECTED_EXCEPTION_UNVERIFIED'
               for event in events if event['stage'] == 'check_result') == 2
    assert [event['result']['status'] for event in events if event['stage'] == 'check_result'
            and event['result'].get('id') == 'expected'] == ['PASS', 'PASS']
    print('A early/late ordering on both revisions and ambiguous exceptions verified', flush=True)


def archived(web, methods=('A', 'C')):
    sys.path.insert(0, '/admission')
    from reexecute import verified_cases

    cases = verified_cases(Path('/admission/evidence/technical/intervals.zip'))
    for row, code, _, duration in cases:
        settings = row['settings']
        if settings['requirements'] != ['Full'] or settings['methods'][0] not in methods:
            continue
        events = run_saved(web, {**SETTINGS, 'defect': settings['defect'], 'methods': settings['methods'],
                                 'master_seed': settings['master_seed']}, code, duration,
                           seeds=settings['seeds'], source=row['id'])
        print('Archived intervals', settings['methods'][0], events[-1]['metrics'], flush=True)


def exceptions(web):
    target = web.protocol_v2.Target('reservations', 'reserve', '(stock, requests, *, strict=True)')
    source = '''from reservations import reserve

def valid(stock, requests, *, strict):
    return strict and all(0 <= count <= stock[name] for name, count in requests)

def exact(stock, requests, *, strict):
    # Full requires a normal return and retention of keys with zero stock.
    expected = {"tea": 0}
    try:
        actual = reserve(stock, requests, strict=strict)
    except KeyError:
        return False
    return actual == expected

def inputs():
    from hypothesis import strategies as st
    return st.just({"args": [{"tea": 2}, [("tea", 2)]], "kwargs": {"strict": True}})
'''
    args = [{'$dict': [['tea', 2]]}, [{'$tuple': ['tea', 2]}]]
    for method in ('A', 'C'):
        check = dict(id='exact', oracle='exact', preconditions=['valid'])
        check.update(dict(args=args, kwargs={'strict': True}) if method == 'A' else dict(strategy='inputs'))
        code = build_artifact({'source': source, 'checks': [check]}, method, target,
                              artifact_version=ACCUMULATED_ARTIFACT)
        settings = {**SETTINGS, 'defect': 'reservations', 'methods': [method]}
        events = run_saved(web, settings, code, 1)
        assert events[-1]['metrics'] == dict(D=1, F=0, F_all=0)
        assert any(e['stage'] == 'recheck' and e['revision'] == 'buggy'
                   and e['reproduction'] == 'REPRODUCED' for e in events)

    source += '''
import json

def escaped(stock, requests, *, strict):
    return reserve(stock, requests, strict=strict) == {"tea": 0}

def broken_oracle(stock, requests, *, strict):
    raise ValueError("oracle error")

def broken_dependency(stock, requests, *, strict):
    return json.loads("{") == reserve(stock, requests, strict=strict)

def broken_precondition(stock, requests, *, strict):
    return reserve(stock, requests, strict=strict, bad_keyword=True) is not None
'''
    checks = [
        dict(id=name, oracle=name, preconditions=[], args=args, kwargs={'strict': True})
        for name in ('escaped', 'broken_oracle', 'broken_dependency', 'exact')
    ]
    checks[-1]['preconditions'] = ['broken_precondition']
    code = build_artifact({'source': source, 'checks': checks}, 'A', target, artifact_version=ACCUMULATED_ARTIFACT)
    events = run_saved(web, {**SETTINGS, 'defect': 'reservations'}, code, 1)
    assert events[-1]['metrics'] == dict.fromkeys(('D', 'F', 'F_all'), 'UNKNOWN')
    assert all('UNEXPECTED_EXCEPTION_UNVERIFIED' in events[-1]['unknown_reasons'][metric]
               for metric in ('D', 'F', 'F_all'))
    errors = {(e['revision'], e['result']['id']): e['result'] for e in events if e['stage'] == 'check_result'
              and e['result']['status'] == 'UNEXPECTED_EXCEPTION_UNVERIFIED'}
    assert errors['buggy', 'escaped']['exception_origin'] == 'TARGET_FRAME'
    assert errors['fixed', 'broken_oracle']['exception_origin'] == 'ARTIFACT_FRAME'
    assert errors['fixed', 'broken_dependency']['exception_origin'] == 'EXTERNAL_FRAME'
    assert errors['fixed', 'broken_dependency']['exception_type'] == 'JSONDecodeError'
    assert errors['fixed', 'exact']['precondition'] == 'broken_precondition'
    assert errors['fixed', 'exact']['preconditions_passed'] is False
    assert not any(e['stage'] in {'finding', 'early_recheck', 'recheck'} for e in events)

    source = '''from route_weight import route_weight

def escaped(edges, vertices):
    return route_weight(edges, vertices) == 0
'''
    check = dict(id='escape', oracle='escaped', preconditions=[], args=[{'$dict': []}, ['a', 'b']], kwargs={})
    target = web.protocol_v2.Target('route_weight', 'route_weight', '(edges, vertices, *, limit=None)')
    code = build_artifact({'source': source, 'checks': [check]}, 'A', target, artifact_version=ACCUMULATED_ARTIFACT)
    events = run_saved(web, {**SETTINGS, 'defect': 'route_weight'}, code, 1)
    assert events[-1]['metrics'] == dict.fromkeys(('D', 'F', 'F_all'), 'UNKNOWN')
    observations = [event['result'] for event in events if event['stage'] == 'check_result']
    assert observations and all(result['status'] == 'UNEXPECTED_EXCEPTION_UNVERIFIED'
                                and result['target_entered'] and result['exception_origin'] == 'EXTERNAL_FRAME'
                                for result in observations)
    print('Explicit target exceptions A/C, ambiguous target/oracle/precondition/dependency and ZIP verified', flush=True)


def limited_c(web, order=SCIENTIFIC_V1):
    source = '''from hypothesis import strategies as st
from measurements import window_total

def inputs():
    return st.integers(min_value=1, max_value=8).map(
        lambda value: {"args": [[value], (0, 0)], "kwargs": {}})

def failing_inputs():
    return inputs()

def oracle(readings, window):
    return window_total(readings, window) == 0

def failing(readings, window):
    return False
'''
    checks = [
        dict(id=name, oracle=name, strategy=strategy, preconditions=[])
        for name, strategy in [('oracle', 'inputs'), ('failing', 'failing_inputs')]
    ]
    code = build_artifact({'source': source, 'checks': checks}, 'C', TARGET, artifact_version=ACCUMULATED_ARTIFACT)
    events = run_saved(web, {**SETTINGS, 'methods': ['C'], 'execution_order': order}, code, 1)
    plan = next(event for event in events if event['stage'] == 'replay_plan')
    assert len(plan['selected']) == 10 and plan['omitted'] == 6
    coverage = events[-1]['replay_coverage']
    assert (coverage['saved'], coverage['selected'], coverage['completed'], coverage['omitted']) == (16, 10, 10, 6)
    assert events[-1]['metrics'] == dict(D=1, F=1, F_all=1)
    for phase in ('search', 'explore'):
        start = next(index for index, event in enumerate(events)
                     if event['stage'] == 'phase_started' and event['phase'] == phase)
        end = next(index for index, event in enumerate(events)
                   if event['stage'] == 'phase_result' and event['phase'] == phase)
        early = [index for index, event in enumerate(events)
                 if event['stage'] == 'early_recheck' and event['phase'] == phase]
        assert len(early) == (2 if phase == 'search' and order == SCIENTIFIC_V2 else 1)
        assert all(start < index < end for index in early)
    replays = [event for event in events if event['stage'] == 'phase_result' and event['phase'] == 'replay']
    assert len(replays) == 15
    expected = [{key: item[key] for key in ('id', 'input')} for item in plan['selected']]
    failures = [item for item in expected if item['id'] == 'failing']
    if order == SCIENTIFIC_V2:
        first_failure = failures.pop(0)
        expected.insert(expected.index(first_failure) + 1, first_failure)
    assert [event['selection'] for event in replays] == expected + failures
    expected_modes = (['early'] if order == SCIENTIFIC_V2 else []) + ['late'] * len(failures)
    assert [event['recheck_mode'] for event in replays if event.get('recheck_mode')] == expected_modes
    [fixed_rechecks] = [row for row in diagnostic_snapshot(events)['rechecks']
                        if row['revision'] == 'fixed' and row['phase'] == 'replay']
    assert fixed_rechecks['early'] == expected_modes.count('early')
    assert fixed_rechecks['late'] == expected_modes.count('late')
    assert events.index(replays[-1]) < next(index for index, event in enumerate(events)
                                           if event['stage'] == 'phase_started' and event['phase'] == 'explore')
    auditor = Path(__file__).resolve().parents[1] / 'checks/generation-4-admission/audit-c-scheduling.py'
    assert runpy.run_path(str(auditor))['audit'](events)['metrics'] == events[-1]['metrics']
    print(order, 'C scheduling, ZIP recompute and independent evidence audit verified', flush=True)


if __name__ == '__main__':
    scope = set(sys.argv[1:]) or {'mock', 'a', 'c', 'c-v2', 'archived', 'exceptions'}
    if 'mock' in scope:
        mock()
    if 'diagnostics' in scope:
        diagnostics()
    from app import web

    with tempfile.TemporaryDirectory() as temporary:
        web.DATABASE = Path(temporary) / 'runs.sqlite'
        with web.sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
        web.run_queue.initialize(web.DATABASE)
        web.observation_delivery.initialize(web.DATABASE)
        if 'a' in scope:
            schedule(web)
        if 'c' in scope:
            limited_c(web)
        if 'c-v2' in scope:
            limited_c(web, SCIENTIFIC_V2)
        if 'archived' in scope:
            archived(web)
        if 'archived-c' in scope:
            archived(web, ('C',))
        if 'exceptions' in scope:
            exceptions(web)
