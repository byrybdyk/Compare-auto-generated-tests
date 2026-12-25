"""Re-execute the archived generation-4 artifacts inside an isolated Compose project."""

import argparse
import hashlib
import json
import math
import sqlite3
from pathlib import Path
from time import monotonic
from zipfile import ZipFile


def verified_cases(path):
    pair = path.stem
    expected = dict(line.split()[::-1] for line in
                    (path.parent / 'SHA256SUMS').read_text(encoding='ascii').splitlines())
    with path.open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != expected[path.name]:
            raise ValueError(f'Archive checksum mismatch: {path.name}')

    with ZipFile(path) as archive:
        manifest = json.loads(archive.read('manifest.json'))

        def member(name):
            payload = archive.read(name)
            if hashlib.sha256(payload).hexdigest() != manifest['files'][name]:
                raise ValueError(f'Member checksum mismatch: {name}')
            return payload

        session = json.loads(member('session.json'))
        if manifest['scientific'] or manifest['protocol_version'] != 'generation-4':
            raise ValueError('Expected a technical generation-4 archive')
        original_fixture = json.loads(member(f'inputs/{pair}.json'))
        frozen_fixture = Path(__file__).with_name('technical') / f'{pair}.json'
        if original_fixture != json.loads(frozen_fixture.read_bytes()):
            raise ValueError(f'Archived fixture differs from the frozen fixture: {pair}')
        for row in session['runs']:
            settings = row['settings']
            if (settings['defect'] != pair or settings['provider'] != 'Codex'
                    or settings['generation_profile'] != 'technical'
                    or settings['budget'] != 120 or len(settings['methods']) != 1
                    or len(settings['requirements']) != 1):
                raise ValueError(f'Unexpected archived configuration: {row["id"]}')
            prefix = f'runs/{row["id"]}'
            [artifact] = [name for name in manifest['files'] if name.startswith(prefix + '/artifacts/')]
            payload = member(artifact)
            [event] = [event for event in json.loads(member(prefix + '/events.json'))
                       if event['stage'] == 'artifact_saved']
            digest = hashlib.sha256(payload).hexdigest()
            duration = event['generation_seconds']
            if (digest != event['artifact_sha256'] or payload != event['code'].encode()
                    or not math.isfinite(duration) or not 0 < duration < settings['budget']):
                raise ValueError(f'Invalid historical artifact evidence: {row["id"]}')
            yield row, payload.decode('utf-8'), digest, duration


def run_case(web, row, code, digest, duration, output):
    settings = web.RunSettings.model_validate(row['settings'])
    session_id, [run_id] = web.run_queue.enqueue(web.DATABASE, settings.model_dump())
    claimed, configuration = web.run_queue.claim(web.DATABASE)
    if claimed != run_id or configuration['seeds'] != settings.seeds:
        raise RuntimeError('Historical seeds or claim did not match')
    web.save(run_id, {'stage': 'technical_reexecution', 'source_run_id': row['id'],
                      'artifact_sha256': digest, 'historical_generation_seconds': duration,
                      'execution_budget_seconds': settings.budget - duration})
    started = monotonic()
    web.run_fixture(run_id, settings, archived_artifact=(code, duration))
    web.run_queue.finish(web.DATABASE, run_id)
    execution_seconds = monotonic() - started
    with sqlite3.connect(web.DATABASE) as db:
        primary_events = db.execute('SELECT count(*) FROM events WHERE run_id=?', (run_id,)).fetchone()[0]
    _, report = web.report_snapshot(session_id)
    [result] = report['runs']
    if report['scientific_groups']:
        raise RuntimeError('Technical re-execution entered a scientific group')
    if result['execution_budget']['llm_requests'] != 0:
        raise RuntimeError('Technical re-execution recorded a model request')
    phase_fields = ('status', 'stop_reason', 'duration', 'completed_checks', 'counters',
                    'runner_observations', 'delivered_observations', 'event_queue_peak',
                    'observation_journal_seconds', 'observation_transfer_seconds')
    phases = [
        {'revision': event['revision'], 'phase': event['phase'],
         **{key: event['result'][key] for key in phase_fields if key in event['result']}}
        for event in result['events'] if event['stage'] == 'phase_result'
    ]
    terminal = next(event for event in result['events'] if event['stage'] == 'completed')
    summary = {
        'technical_reexecution': True, 'source_run_id': row['id'], 'new_run_id': run_id,
        'source_artifact_sha256': digest, 'generation_seconds': duration,
        'budget_per_revision_seconds': settings.budget - duration,
        'wall_execution_seconds': execution_seconds, 'primary_events': primary_events,
        'method': settings.methods[0], 'requirements': settings.requirements[0],
        'metrics': result['metrics'], 'delivery_incomplete': result['observation_delivery_incomplete'],
        'phase_results': phases, 'execution_counters': result['execution_counters'],
        'exploration_stop_reason': terminal.get('exploration', {}).get('stop_reason'),
        'replay_completed': terminal.get('replay_completed'),
    }
    key = f'{settings.defect}-{settings.methods[0]}-{settings.requirements[0]}'
    (output / f'{key}.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    del report, result
    (output / f'{key}.zip').write_bytes(web.export_session(session_id).body)
    print(key, summary['metrics'], primary_events, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--pair', choices=('intervals', 'reservations'))
    parser.add_argument('--method', choices=('A', 'C'))
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    pairs = [args.pair] if args.pair else ['intervals', 'reservations']
    cases = [case for pair in pairs for case in verified_cases(args.archives / f'{pair}.zip')]
    if len(cases) != 4 * len(pairs) or len({case[0]['id'] for case in cases}) != len(cases):
        raise ValueError('Archived technical matrix is incomplete')
    if args.method:
        cases = [case for case in cases if case[0]['settings']['methods'] == [args.method]]
    if args.verify_only:
        for row, _, digest, duration in cases:
            print(row['id'], digest, duration)
        return

    args.output.mkdir()
    if Path('/run/secrets/benchmark_codex_gateway').exists() or Path('/data/runs.sqlite').exists():
        raise RuntimeError('Use an isolated project with an empty SQLite volume and no Gateway credentials')
    from app import web

    for row, code, digest, duration in cases:
        run_case(web, row, code, digest, duration, args.output)


if __name__ == '__main__':
    main()
