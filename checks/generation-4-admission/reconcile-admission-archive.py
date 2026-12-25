"""Reconcile a trusted generation-4 admission export without using the provider or Runner."""

import argparse
from collections import Counter
from hashlib import file_digest, sha256
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


CELLS = [('A', 'Full'), ('A', 'Short'), ('C', 'Full'), ('C', 'Short')]


def reconcile(path, expected_hash, fixture, seed, report_path, recompute):
    if not __debug__:
        raise SystemExit('Run the archive audit with Python assertions enabled')
    with path.open('rb') as stream:
        assert file_digest(stream, 'sha256').hexdigest() == expected_hash, path
    with ZipFile(path) as archive:
        def read(name):
            return json.loads(archive.read(name))

        manifest = read('manifest.json')
        members = archive.namelist()
        assert len(members) == len(set(members)) and archive.testzip() is None
        assert set(members) == set(manifest['files']) | {'manifest.json'}
        for name, digest in manifest['files'].items():
            with archive.open(name) as stream:
                assert file_digest(stream, 'sha256').hexdigest() == digest, name
        primary = read('primary.json')
        metrics = read('metrics.json')
        if report_path:
            report = json.loads(report_path.read_bytes())
            assert all(report[key] == value for key, value in metrics.items()), report_path
        if recompute:
            with TemporaryDirectory() as work:
                archive.extractall(work)
                output = subprocess.check_output(
                    [sys.executable, '-I', '-B', '-X', 'utf8', 'recompute.py'], cwd=work)
                assert json.loads(output) == metrics

        assert primary['id'] == manifest['session_id'] == read('session.json')['id']
        assert [(row['method'], row['requirements']) for row in metrics['runs']] == CELLS
        assert not metrics['scientific_groups']
        fixtures = Path(__file__).parent
        config = json.loads((fixtures / 'sha256.json').read_bytes())
        fixture_path = next(name for name in config if name.endswith(f'/{fixture}.json'))
        frozen = (fixtures / fixture_path).read_bytes()
        assert sha256(frozen).hexdigest() == config[fixture_path]
        assert read(f'inputs/{fixture}.json') == json.loads(frozen)

        counts = Counter()
        for position, (record, row) in enumerate(zip(primary['records'], metrics['runs'], strict=True), 1):
            for key in ('id', 'status', 'settings', 'events'):
                assert record[key] == row[key], (position, key)
            events = record['events']
            run = f"runs/{row['id']}"
            assert events == read(f'{run}/events.json')
            assert row['defect'] == fixture
            settings = row['settings']
            assert (settings['planned_position'], settings['actual_position']) == (position, position)
            assert settings['master_seed'] == seed and settings['repeat_index'] == 1
            assert all([row[singular]] == settings[plural] for singular, plural in (
                ('method', 'methods'), ('requirements', 'requirements')))
            terminal = next(event for event in reversed(events) if event['stage'] == 'completed')
            for key, value in row['metrics'].items():
                assert terminal['metrics'].get(key, 'UNKNOWN') == value, (position, key)
            for index, event in enumerate(events):
                if event['stage'] == 'artifact_saved':
                    data = archive.read(f'{run}/artifacts/{index}.py')
                    assert data == event['code'].encode() and sha256(data).hexdigest() == event['artifact_sha256']
                    counts['artifacts'] += 1
            audit_execution(row, counts)
            counts['events'] += len(events)
        assert metrics['intermediate'] == manifest['intermediate']
        if counts['incomplete_cells']:
            assert metrics['intermediate'] and manifest['observation_delivery_incomplete']
        counts['manifest_members'] = len(manifest['files'])
        print(json.dumps({'session': primary['id'], 'fixture': fixture, 'sha256': expected_hash,
                          'intermediate': metrics['intermediate'], 'report_compared': bool(report_path),
                          'recomputed': recompute, **counts}, sort_keys=True))


def audit_execution(row, counts):
    events = row['events']
    budget = row['execution_budget']
    assert budget['T'] == 120 and isclose(budget['T'] - budget['G'], budget['available_per_revision'])
    assert isclose(sum(budget['revision_seconds'].values()), row['phase_seconds'] or 0)
    phases = [event for event in events if event['stage'] == 'phase_result']
    starts = [event for event in events if event['stage'] == 'phase_started']
    skipped = [event for event in events if event['stage'] == 'phase_skipped']
    counts['skipped_phases'] += len(skipped)
    incomplete = row['observation_delivery_incomplete']
    counts['incomplete_cells'] += incomplete
    if not incomplete:
        def identity(event):
            return (event['revision'], event['phase'], event.get('delivery_id'),
                    event['artifact_sha256'], json.dumps(event.get('selection'), sort_keys=True))

        assert [identity(event) for event in starts] == [identity(event) for event in phases]
        for revision, duration in budget['revision_seconds'].items():
            results = [event['result'] for event in phases if event['revision'] == revision]
            assert isclose(sum(result['duration'] for result in results), duration)
            cleanup = sum(result.get('cleanup_seconds', 0) for result in results)
            assert duration - cleanup <= budget['available_per_revision'] + 1e-6
        for phase in phases:
            result = phase['result']
            if 'runner_observations' in result:
                assert result['runner_observations'] == result['delivered_observations']

    gateway = Counter(event['event']['type'] for event in events if event['stage'] == 'generation_event')
    if row['provider'] == 'Codex':
        assert gateway['started'] == gateway['completed'] == 1
        assert gateway['request'] == budget['llm_requests']
        counts['gateway_starts'] += 1
        counts['local_requests'] += gateway['request']

    plan = next((event for event in events if event['stage'] == 'replay_plan'), None)
    if plan is not None:
        def replay_identity(event, selection):
            return (event['artifact_sha256'], selection['id'], json.dumps(selection['input'], separators=(',', ':')))

        planned = [replay_identity(item, item) for item in plan['selected']]
        replay, unexecuted = [], []
        failed = set()
        exploring = False
        for event, after in zip(events, events[1:]):
            if event['stage'] == 'phase_started' and event['phase'] == 'explore':
                exploring = True
            if event['stage'] not in {'phase_result', 'phase_skipped'} or event['phase'] != 'replay':
                continue
            identity = replay_identity(event, event['selection'])
            if event.get('recheck_mode') or (after['stage'] == 'recheck' and after.get('phase') == 'replay'):
                assert identity in failed
                if event['stage'] == 'phase_result':
                    counts['replay_rechecks'] += 1
                continue
            assert not exploring
            if event['stage'] == 'phase_skipped':
                assert event['result']['stop_reason']
                unexecuted.append(identity)
                continue
            replay.append(identity)
            if event['result']['status'] == 'FAIL':
                failed.add(identity)
        # Replay can stop at the revision deadline or skip entries to preserve Exploration.
        remaining = iter(planned)
        assert all(pair in remaining for pair in replay)
        assert all(pair in planned and pair not in replay for pair in unexecuted)
        if row.get('replay_completed'):
            assert replay == planned
        by_property = Counter(item['id'] for item in plan['selected'])
        assert max(by_property.values(), default=0) <= plan['limit_per_property']
        assert len(set(planned)) == len(planned)
        counts['matched_replay_results'] += len(replay)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('sha256')
    parser.add_argument('fixture')
    parser.add_argument('seed', type=int)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--recompute', action='store_true', help='Execute recompute.py from a trusted export')
    args = parser.parse_args()
    reconcile(args.archive, args.sha256, args.fixture, args.seed, args.report, args.recompute)
