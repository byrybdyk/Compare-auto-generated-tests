"""Verify the manual technical route with a local generator double."""

import io
import json
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import HTTPException
from pydantic import ValidationError

from app import web
from app.protocol_v2 import ACCUMULATED_ARTIFACT, ACCUMULATED_PROTOCOL, Target, build_artifact
from tests.integration_scientific import check_zip


def main():
    configuration = dict(
        provider='Codex', defect='reservations', methods=['A', 'C'],
        requirements=['Full', 'Short'], generation_profile='technical',
        execution_order=web.SCIENTIFIC_V1, master_seed=63041,
    )
    for fields in ({'defect': 'route_weight'}, {'defect': 'journal'},
                   {'generation_profile': 'experiment'}, {'provider': 'Ollama'}, {'repeats': 3}):
        try:
            web.RunSettings(**{**configuration, **fields})
        except ValidationError:
            pass
        else:
            raise AssertionError(fields)
    with tempfile.TemporaryDirectory() as output, patch.object(web, 'DATABASE', Path(output) / 'runs.sqlite'), \
            patch.object(web.app.state, 'queue_worker', SimpleNamespace(done=lambda: False), create=True), \
            patch.object(web, 'provider_unavailability', return_value=None):
        with web.sqlite3.connect(web.DATABASE) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
        web.run_queue.initialize(web.DATABASE)
        web.observation_delivery.initialize(web.DATABASE)
        for enabled, intent in (('0', web.MANUAL_SCIENTIFIC_INTENT), ('1', 'generation-4-admission')):
            with patch.dict(web.os.environ, {'BENCHMARK_MANUAL_SCIENTIFIC': enabled}):
                try:
                    web.start(web.RunSettings(**configuration), intent)
                except HTTPException as error:
                    assert error.status_code == 403
                else:
                    raise AssertionError((enabled, intent))
        assert not web.run_queue.history(web.DATABASE)

        with patch.dict(web.os.environ, {'BENCHMARK_MANUAL_SCIENTIFIC': '1'}):
            session = web.start(web.RunSettings(**configuration), web.MANUAL_SCIENTIFIC_INTENT)
            path = session['session_id']
            assert len(session['run_ids']) == 4
            for run_id in session['run_ids']:
                claimed, saved = web.run_queue.claim(web.DATABASE)
                assert claimed == run_id
                settings = web.RunSettings(**saved)
                method = settings.methods[0]
                target = Target('reservations', 'reserve', '(stock, requests, *, strict=True)')
                source = '''from reservations import reserve
def exact(stock, requests, *, strict):
    try:
        return reserve(stock, requests, strict=strict) == {"tea": 0}
    except KeyError:
        return False
def inputs():
    from hypothesis import strategies as st
    return st.just({"args": [{"tea": 2}, [("tea", 2)]], "kwargs": {"strict": True}})
'''
                check = dict(id='exact', oracle='exact', preconditions=[])
                check.update(dict(args=[{'$dict': [['tea', 2]]}, [{'$tuple': ['tea', 2]}]],
                                  kwargs={'strict': True}) if method == 'A' else dict(strategy='inputs'))
                code = build_artifact({'source': source, 'checks': [check]}, method, target,
                                      artifact_version=ACCUMULATED_ARTIFACT)
                with patch.object(web.CodexProvider, 'generate', return_value=(code, 1)) as generate:
                    web.run_fixture(run_id, settings)
                    generate.assert_called_once()
                    assert generate.call_args.kwargs['protocol'] == ACCUMULATED_PROTOCOL
                web.run_queue.finish(web.DATABASE, run_id)
                with ZipFile(io.BytesIO(web.export(run_id).body)) as archive:
                    assert json.loads(archive.read('manifest.json'))['scientific'] is False
            with web.report_snapshot(path) as (primary, report, db):
                expected = [dict(D=1, F=0, F_all=0)] * 4
                assert [row['metrics'] for row in report['runs']] == expected
                assert all(row['execution_budget']['available_per_revision'] == 119 for row in report['runs'])
                archive = io.BytesIO()
                web.write_session_zip(archive, primary, report, db)
            check_zip(archive.getvalue(), expected)
    print('Manual Codex technical gate, four local-double runs, D/F/F_all and ZIP/recompute passed')


def check_control_gate():
    fixture_root = Path(__file__).resolve().parents[1] / 'checks' / 'generation-4-admission'
    load = web.admission_fixtures.load
    for pair in ('route_weight', 'journal'):
        settings = web.RunSettings(
            provider='Codex', defect=pair, methods=['A', 'C'], requirements=['Full', 'Short'],
            generation_profile='technical', execution_order=web.SCIENTIFIC_V1, master_seed=52187,
        )
        with tempfile.TemporaryDirectory() as output, patch.object(web, 'DATABASE', Path(output) / 'runs.sqlite'), \
                patch.object(web.app.state, 'queue_worker', SimpleNamespace(done=lambda: False), create=True), \
                patch.object(web, 'provider_unavailability', return_value=None), \
                patch.object(web.admission_fixtures, 'load', side_effect=lambda name: load(name, fixture_root)):
            with closing(web.sqlite3.connect(web.DATABASE)) as db:
                db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
            web.run_queue.initialize(web.DATABASE)
            for enabled, intent in (
                ('0', web.MANUAL_SCIENTIFIC_CONTROL_INTENT),
                ('1', web.MANUAL_SCIENTIFIC_INTENT),
                ('1', 'generation-4-admission'),
            ):
                with patch.dict(web.os.environ, {'BENCHMARK_MANUAL_SCIENTIFIC': enabled}):
                    try:
                        web.start(settings, intent)
                    except HTTPException as error:
                        assert error.status_code == 403
                    else:
                        raise AssertionError((pair, enabled, intent))
            assert not web.run_queue.history(web.DATABASE)
            with patch.dict(web.os.environ, {'BENCHMARK_MANUAL_SCIENTIFIC': '1'}):
                session = web.start(settings, web.MANUAL_SCIENTIFIC_CONTROL_INTENT)
            assert len(session['run_ids']) == 4
            for run_id, (method, variant) in zip(session['run_ids'], (
                ('A', 'Full'), ('A', 'Short'), ('C', 'Full'), ('C', 'Short'),
            )):
                claimed, saved = web.run_queue.claim(web.DATABASE)
                assert claimed == run_id
                assert (saved['methods'], saved['requirements']) == ([method], [variant])
                assert saved['execution_order'] == web.SCIENTIFIC_V1
                assert saved['master_seed'] == 52187 and saved['repeats'] == 1
                web.run_queue.finish(web.DATABASE, run_id)
    print('Manual Codex control gate and frozen queue passed for route_weight and journal')


if __name__ == '__main__':
    check_control_gate()
    main()
