"""Re-run archived C artifacts on a dedicated local Runner. No provider is used."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from pathlib import Path
from time import monotonic
from uuid import uuid4
from zipfile import ZipFile

from app import observation_delivery
from app.accumulated_metrics import incomplete_delivery
from app.protocol_v2 import ACCUMULATED_PROTOCOL
from app.scientific_metrics import scientific_outcomes
from app.technical_execution import SCIENTIFIC_V1, replay_input_key
from app.versioned_run import run_versioned
from app.web import journal_event


DEFAULT_VARIANTS = ('baseline', 'buggy-per-property', 'fixed-inline', 'combined-reserve',
                    'combined-replay-reserve')
VARIANTS = (*DEFAULT_VARIANTS, 'combined')
RESERVE_VARIANTS = {'combined-reserve', 'combined-replay-reserve'}
COMBINED_VARIANTS = {'combined', *RESERVE_VARIANTS}


def archived_cases(path):
    with ZipFile(path) as archive, path.open('rb') as source:
        archive_digest = file_digest(source, 'sha256').hexdigest()
        session = json.loads(archive.read('session.json'))
        for row in session['runs']:
            settings = row['settings']
            if settings['methods'] != ['C']:
                continue
            prefix = f'runs/{row["id"]}/'
            saved_events = [event for event in json.loads(archive.read(prefix + 'events.json'))
                            if event['stage'] == 'artifact_saved']
            if not saved_events:
                continue
            [saved] = saved_events
            [member] = [name for name in archive.namelist() if name.startswith(prefix + 'artifacts/')]
            artifact = archive.read(member)
            generation = saved['generation_seconds']
            if (artifact != saved['code'].encode() or sha256(artifact).hexdigest() != saved['artifact_sha256']
                    or settings['budget'] != 120 or not 0 <= generation < 120):
                raise ValueError(f'Invalid historical inputs: {row["id"]}')
            yield row, saved, archive_digest


def compare(output, row, saved, archive_digest, variant, reserve):
    settings = row['settings']
    label = f'{settings["defect"]}-{settings["requirements"][0]}-{variant}'
    database = output / f'{label}.sqlite'
    if database.exists():
        raise FileExistsError(database)
    run_id = uuid4().hex
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE jobs (run_id TEXT PRIMARY KEY, status TEXT)')
        db.execute('CREATE TABLE events (run_id TEXT, payload TEXT)')
        db.execute("INSERT INTO jobs VALUES (?, 'RUNNING')", (run_id,))
    observation_delivery.initialize(database)
    timings, first_checks, revision_starts = {}, {}, {}
    terminal = {}
    started = monotonic()

    def publish(event):
        if event['stage'] == 'completed':
            terminal.update({key: event[key] for key in ('metrics', 'unknown_reasons', 'replay_coverage',
                             'replay_completed', 'replay_rechecks_completed', 'exploration_completed')})
            event = {'stage': 'completed', **terminal}
        with sqlite3.connect(database) as db:
            db.execute('INSERT INTO events VALUES (?, ?)',
                       (run_id, json.dumps({**event, 'client_elapsed': monotonic() - started})))

    def execute(revision, code, digest, budget, phase, case):
        delivery_id = uuid4().hex
        start = monotonic()
        revision_starts.setdefault(revision, start)
        scope = {'revision': revision, 'phase': phase, 'artifact_sha256': digest,
                 'method': 'C', 'budget': budget, 'selection': case, 'delivery_id': delivery_id,
                 'revision_elapsed': start - revision_starts[revision]}
        publish({'stage': 'phase_started', **scope})
        findings, early_rechecks = [], []
        completed = 0

        def transform(candidate):
            nonlocal completed
            event = journal_event(candidate, phase, revision, digest)
            if event['stage'] == 'check_result' and event['result']['status'] in {'PASS', 'FAIL'}:
                first_checks.setdefault(f'{revision}/{phase}', monotonic() - start)
                completed += 1
            elif event['stage'] == 'early_recheck':
                early_rechecks.append(candidate)
            elif event['stage'] in {'counterexample', 'exploration_finding'}:
                findings.append(candidate)
            return event

        def summarize(result, written, transfer_seconds):
            incomplete = (result.get('observation_delivery_incomplete', False)
                          or completed != result.get('completed_checks', 0)
                          or len(findings) != result.get('counters', {}).get('counterexamples', 0)
                          or result['status'] == 'INFRASTRUCTURE_ERROR')
            return {'stage': 'phase_result', **scope, 'result': {
                **result, 'candidates': findings,
                'early_rechecks': [{'counterexample_id': item['counterexample_id'], **item['early_recheck']}
                                   for item in early_rechecks],
                'observation_delivery_incomplete': incomplete, 'observation_transfer_seconds': transfer_seconds,
                'runner_observations': written, 'delivered_observations': written,
            }}

        submit = dict(run_id=run_id, defect=settings['defect'], revision=revision, environment='python-3.7',
                      protocol=ACCUMULATED_PROTOCOL, execution_order=SCIENTIFIC_V1, phase=phase, budget=budget,
                      code=code, artifact_sha256=digest, selection=case,
                      hypothesis_seed=settings['seeds']['hypothesis_search' if revision == 'buggy'
                                                       else 'hypothesis_explore'])
        if phase == 'search' and (variant == 'buggy-per-property' or variant in COMBINED_VARIANTS):
            submit['recheck_per_property'] = True
        result = observation_delivery.transfer(database, run_id, delivery_id, transform, summarize,
                                               submit=submit, allowance=budget + 40)
        timings[delivery_id] = monotonic() - start
        return result

    def evidence():
        with sqlite3.connect(database) as db:
            return [json.loads(payload) for payload, in db.execute('SELECT payload FROM events ORDER BY rowid')]

    def score():
        events = evidence()
        return scientific_outcomes(events, 'C', incomplete=incomplete_delivery(events))

    metadata = {'source_run_id': row['id'], 'seeds': settings['seeds'], 'archive_sha256': archive_digest,
                'artifact_sha256': saved['artifact_sha256'], 'T': 120, 'G': saved['generation_seconds'],
                'exploration_start_seconds': reserve, 'variant': variant}
    publish({'stage': 'technical_reexecution', **metadata})

    def generate(_context, _budget):
        publish(saved)
        return saved['code'], saved['generation_seconds']

    run_versioned('C', None, 120, generate, execute, publish, protocol=ACCUMULATED_PROTOCOL,
                  execution_order=SCIENTIFIC_V1, summarize_evidence=score,
                  early_fixed_replay=variant == 'fixed-inline' or variant in COMBINED_VARIANTS,
                  exploration_start_seconds=reserve, reserve_during_replay=variant == 'combined-replay-reserve')
    recomputed = score()
    assert all(recomputed[key] == value for key, value in terminal.items()), label
    phases = defaultdict(Counter)
    unique, problems, confirmed = defaultdict(set), defaultdict(set), defaultdict(set)
    replay_seen = set()
    for event in evidence():
        stage, revision, phase = event['stage'], event.get('revision'), event.get('phase')
        scope = f'{revision}/{phase}'
        if stage == 'phase_result':
            selection = event['selection']
            if phase == 'replay' and selection:
                identity = replay_input_key(selection['id'], selection['input'])
                if identity in replay_seen:
                    scope += '_recheck'
                replay_seen.add(identity)
                if event['result'].get('completed_checks'):
                    status = event['result']['status']
                    phases[scope][status] += 1
                    unique[scope].add(identity)
                    if status == 'FAIL':
                        problems[scope].add(selection['id'])
            phases[scope]['wall_seconds'] += timings[event['delivery_id']]
            if phase in {'search', 'explore'}:
                phases[scope]['stop_reason'] = event['result'].get('stop_reason')
        elif stage == 'check_result' and phase in {'search', 'explore'}:
            result = event['result']
            phases[scope][result['status']] += 1
            if 'input' in result:
                unique[scope].add(replay_input_key(result['id'], result['input']))
            if result['status'] == 'FAIL':
                problems[scope].add(result['id'])
        elif stage == 'early_recheck':
            phases[scope + '_early_recheck']['wall_seconds'] += event['result'].get('duration', 0)
            phases[scope + '_early_recheck'][event['result']['status']] += 1
        elif stage == 'recheck' and event['reproduction'] == 'REPRODUCED':
            confirmed[scope].add(replay_input_key(event['case_id'], event['input']))
    summary = {**metadata, 'run_id': run_id, **terminal, 'first_check_seconds': first_checks,
               'phases': {scope: {**values, 'unique_inputs': len(unique[scope]),
                                  'problem_properties': sorted(problems[scope])}
                          for scope, values in phases.items()},
               'strict_confirmations': {scope: len(ids) for scope, ids in confirmed.items()}}
    (output / f'{label}.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(label, terminal['metrics'], terminal['replay_coverage'], flush=True)
    return first_checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('archives', type=Path, nargs='+')
    parser.add_argument('--requirements', choices=('Full', 'Short'))
    parser.add_argument('--resume', action='store_true', help='Reuse completed comparisons with identical inputs')
    parser.add_argument('--variant', choices=VARIANTS, action='append', help='Repeat only the selected variants')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    variants = VARIANTS if args.variant else DEFAULT_VARIANTS
    for archive in args.archives:
        for row, saved, digest in archived_cases(archive):
            if args.requirements and row['settings']['requirements'] != [args.requirements]:
                continue
            reserve = None
            for variant in variants:
                calibration = reserve if variant in RESERVE_VARIANTS else None
                settings = row['settings']
                label = f'{settings["defect"]}-{settings["requirements"][0]}-{variant}'
                summary = args.output / f'{label}.json'
                if args.variant and variant not in args.variant and not (
                    variant == 'baseline' and any(mode in RESERVE_VARIANTS for mode in args.variant)
                ):
                    continue
                if args.resume and summary.exists():
                    recorded = json.loads(summary.read_bytes())
                    expected = {'source_run_id': row['id'], 'archive_sha256': digest,
                                'artifact_sha256': saved['artifact_sha256'], 'T': 120,
                                'G': saved['generation_seconds'], 'seeds': settings['seeds'],
                                'variant': variant, 'exploration_start_seconds': calibration}
                    if any(recorded[key] != value for key, value in expected.items()):
                        raise ValueError(f'Cannot resume with different inputs: {label}')
                    checks = recorded['first_check_seconds']
                else:
                    checks = compare(args.output, row, saved, digest, variant, calibration)
                if variant == 'baseline':
                    # Search and Exploration have the same startup path. Use the
                    # measured Search startup if baseline Exploration is absent.
                    reserve = checks.get('fixed/explore') or checks['buggy/search']


if __name__ == '__main__':
    main()
