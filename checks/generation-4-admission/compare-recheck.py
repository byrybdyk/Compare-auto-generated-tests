"""Compare execution orders on a dedicated local Runner, without providers."""

import argparse
import json
import sqlite3
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import monotonic
from urllib.request import Request, urlopen
from uuid import uuid4

from app import observation_delivery
from app.accumulated_metrics import metrics_from_evidence
from app.accumulated_fixture import TARGET, artifact
from app.protocol_v2 import ACCUMULATED_ARTIFACT, ACCUMULATED_PROTOCOL, build_artifact, read_artifact
from app.technical_execution import EARLY_RECHECK_V1
from app.versioned_run import run_versioned
from reexecute import verified_cases


def compare(output, label, defect, code, seeds, generation, order, *, total=120, source=None,
            replay_limit=None, archived_search=None, baseline_replays=None):
    run_id = uuid4().hex
    database = output / 'events.sqlite'
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE IF NOT EXISTS jobs (run_id TEXT PRIMARY KEY, status TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS events (run_id TEXT, payload TEXT)')
        db.execute("INSERT INTO jobs VALUES (?, 'RUNNING')", (run_id,))
    observation_delivery.initialize(database)
    phases = []
    terminal = {}
    revision_started = {}
    reproduced = set()
    exploration_properties = set()

    def publish(event):
        if event['stage'] == 'completed':
            terminal.update(event)
            event = {key: event[key] for key in ('stage', 'classification_version', 'metrics')}
        if (event['stage'] == 'recheck' and event['revision'] == 'buggy'
                and event['reproduction'] == 'REPRODUCED'):
            reproduced.add(event['counterexample_id'])
        with sqlite3.connect(database) as db:
            db.execute('INSERT INTO events VALUES (?, ?)', (run_id, json.dumps(event)))

    def execute(revision, code, digest, budget, phase, case):
        if revision == 'buggy' and archived_search is not None:
            if phase != 'search':
                raise ValueError('Archived search must include all Buggy Recheck decisions')
            publish({'stage': 'phase_result', 'revision': revision, 'phase': phase,
                     'artifact_sha256': digest, 'result': archived_search})
            return archived_search
        payload = dict(run_id=run_id, defect=defect, revision=revision, environment='python-3.7',
                       protocol=ACCUMULATED_PROTOCOL, phase=phase, budget=budget, code=code,
                       artifact_sha256=digest, selection=case,
                       hypothesis_seed=seeds['hypothesis_search' if revision == 'buggy' else 'hypothesis_explore'])
        started = monotonic()
        revision_started.setdefault(revision, started)
        if phase in {'search', 'explore'}:
            candidates, early, inputs = [], [], set()
            completed = 0

            def transform(event):
                nonlocal completed
                if 'check_result' in event:
                    check = event['check_result']
                    completed += check['status'] in {'PASS', 'FAIL'}
                    if phase == 'explore' and check['status'] in {'PASS', 'FAIL'}:
                        exploration_properties.add(check['id'])
                    if 'input' in check:
                        inputs.add(json.dumps([check['id'], check['input']], separators=(',', ':')))
                elif 'early_recheck' in event:
                    if not candidates or candidates[-1]['counterexample_id'] != event['counterexample_id']:
                        raise ValueError('Early Recheck precedes the durable counterexample')
                    early.append({'counterexample_id': event['counterexample_id'], **event['early_recheck']})
                elif 'counterexample_id' in event:
                    candidates.append(event)
                return event

            def summarize(result, written, transfer_seconds):
                incomplete = (result.get('observation_delivery_incomplete', False)
                              or completed != result.get('completed_checks')
                              or len(candidates) != result.get('counters', {}).get('counterexamples'))
                return {'stage': 'phase_result', 'revision': revision, 'phase': phase,
                        'artifact_sha256': digest,
                        'result': {**result, 'candidates': candidates, 'early_rechecks': early,
                                   'observation_delivery_incomplete': incomplete,
                                   'unique_observed_property_inputs': len(inputs),
                                   'delivered_observations': written, 'transfer_seconds': transfer_seconds}}

            result = observation_delivery.transfer(
                database, run_id, uuid4().hex, transform, summarize,
                submit={**payload, 'execution_order': order}, allowance=budget + 40,
            )
        else:
            request = Request('http://127.0.0.1:8000/jobs', data=json.dumps(payload).encode(),
                              headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=budget + 25) as response:
                result = json.load(response)
        phases.append(dict(revision=revision, phase=phase, status=result['status'], budget=budget,
                           elapsed_ms=round((monotonic() - revision_started[revision]) * 1000),
                           wall_seconds=monotonic() - started, result=result))
        if phase not in {'search', 'explore'}:
            publish({'stage': 'phase_result', 'revision': revision, 'phase': phase, 'selection': case,
                     'artifact_sha256': digest, 'budget': budget, 'result': result})
        return result

    publish(dict(stage='technical_reexecution', label=label, source_run_id=source, mode=order or ACCUMULATED_PROTOCOL,
                 artifact_sha256=sha256(code.encode()).hexdigest(), seeds=seeds, T=total, G=generation,
                 replay_limit=replay_limit))
    run_versioned('C', None, total, lambda *_: (code, generation), execute, publish,
                  protocol=ACCUMULATED_PROTOCOL, execution_order=order, replay_limit=replay_limit)
    expected_replays = [case['counterexample_id'] for case in terminal['buggy'].get('candidates', [])]
    if order:
        expected_replays.sort(key=lambda ident: ident not in reproduced)
    if replay_limit is not None:
        counts = Counter()
        properties = {case['counterexample_id']: case['id'] for case in terminal['buggy']['candidates']}
        limited = []
        for ident in expected_replays:
            prop = properties[ident]
            if counts[prop] < replay_limit:
                limited.append(ident)
                counts[prop] += 1
        expected_replays = limited
    if [case['counterexample_id'] for case in terminal['replays']] != expected_replays:
        raise ValueError('Unexpected order or missing cases in the Replay plan')

    # Read the committed evidence through a fresh connection, without checkpoint outcomes.
    with sqlite3.connect(database) as db:
        evidence = [json.loads(payload) for payload, in db.execute(
            "SELECT payload FROM events WHERE run_id=? AND json_extract(payload, '$.stage') "
            "IN ('phase_result', 'recheck', 'transfer_incompatible', 'replay_plan') ORDER BY rowid", (run_id,))]
    if metrics_from_evidence(evidence) != terminal['metrics']:
        raise ValueError(f'Independent metric mismatch for {label} ({run_id})')

    def summarize_search(result, revision):
        early = result.get('early_rechecks', [])
        phase = 'recheck' if revision == 'buggy' else 'explore_recheck'
        late = [item for item in phases if item['phase'] == phase]
        confirmed_ms = [item['elapsed_ms'] for item in early if item['result']['status'] == 'FAIL'
                        and item['result'].get('completed_checks', 0) > 0]
        confirmed_ms.extend(item['elapsed_ms'] for item in late if item['status'] == 'FAIL'
                            and item['result'].get('completed_checks', 0) > 0)
        return dict(status=result['status'], completed_checks=result.get('completed_checks', 0),
                    unique_inputs=result.get('unique_observed_property_inputs', 0),
                    findings=len(result.get('candidates', [])),
                    first_confirmation_ms=min(confirmed_ms, default=None),
                    early_rechecks=[item['result']['status'] for item in early],
                    late_rechecks=[item['status'] for item in late],
                    delivered_observations=result.get('delivered_observations', 0),
                    chain_hash=result.get('observation_chain_hash'),
                    summary_hash=result.get('observation_summary_hash'),
                    delivery_incomplete=result.get('observation_delivery_incomplete', False))

    summary = dict(label=label, run_id=run_id, source_run_id=source, mode=order or ACCUMULATED_PROTOCOL,
                   artifact_sha256=sha256(code.encode()).hexdigest(), seeds=seeds, T=total, G=generation,
                   revision_budget=total - generation, metrics=terminal['metrics'],
                   search=summarize_search(terminal['buggy'], 'buggy'),
                   exploration=summarize_search(terminal['exploration'], 'fixed'),
                   replay_counts=Counter(item['result']['status'] for item in terminal['replays']),
                   replay_not_completed=sum(item['result']['status'] not in {'PASS', 'FAIL'}
                                            for item in terminal['replays']),
                   replay_completed=terminal['replay_completed'],
                   wall_seconds_by_revision={revision: sum(item['wall_seconds'] for item in phases
                                                          if item['revision'] == revision)
                                             for revision in ('buggy', 'fixed')})
    if replay_limit is not None:
        plan = terminal['replay_plan']
        baseline_replays = baseline_replays or {}
        selected = set(expected_replays)
        summary.update(mode=plan['version'], replay_limit=replay_limit, replay_omitted=plan['omitted'],
                       selected=len(selected), selected_confirmed=len(selected & reproduced),
                       omitted_confirmed=len(reproduced - selected),
                       finding_properties=len(set(properties.values())),
                       replay_properties=len({case['id'] for case in terminal['replays']
                                              if case['result']['status'] in {'PASS', 'FAIL'}}),
                       exploration_properties=len(exploration_properties),
                       exploration_budget_seconds=next((item['budget'] for item in phases
                                                        if item['phase'] == 'explore'), None),
                       exploration_seconds=sum(item['wall_seconds'] for item in phases if item['phase'] == 'explore'),
                       replay_seconds=sum(item['wall_seconds'] for item in phases if item['phase'] == 'replay'),
                       omitted_baseline_outcomes=Counter(result for ident, result in baseline_replays.items()
                                                         if ident not in selected),
                       selected_baseline_unobserved=len(selected - baseline_replays.keys()))
    suffix = f'-{replay_limit}' if replay_limit is not None else ''
    (output / f'{label}-{summary["mode"]}{suffix}.json').write_text(
        json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary), flush=True)
    return summary


def synthetic_edge(case):
    base = artifact('C')
    source = base.split('\n', 2)[2]
    checks = read_artifact(base)['checks']
    if case == 'no-findings':
        source = source.replace('window_total(readings, window) == 0', 'window_total(readings, window) >= 0')
    elif case == 'fixed-failure':
        source = source.replace('window_total(readings, window) == 0', 'window_total(readings, window) != 0')
    else:
        body = 'return window_total(readings, window) == int(active)' if case == 'unstable-first' else '''
    if not active:
        sleep(30)
    return window_total(readings, window) == 1'''
        source += f'''
from time import sleep
active = False

def early_inputs():
    global active
    active = True
    return st.just({{"args": [[0], (0, 0)], "kwargs": {{}}}})

def early(readings, window):
    {body}
'''
        checks = [dict(id='early', oracle='early', strategy='early_inputs', preconditions=[]), *checks]
    return build_artifact({'source': source, 'checks': checks}, 'C', TARGET,
                          artifact_version=ACCUMULATED_ARTIFACT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--archives', type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--edges-only', action='store_true')
    modes.add_argument('--archives-only', action='store_true')
    args = parser.parse_args()
    if args.archives_only and not args.archives:
        parser.error('--archives-only requires --archives')
    args.output.mkdir()
    observation_delivery.ROOT = 'http://127.0.0.1:8000/observations'
    seeds = dict(hypothesis_search=17, hypothesis_explore=17)
    cases = [] if args.archives_only else [('synthetic', 'synthetic-typed', artifact('C'), seeds, 115, None)]
    if args.edges_only:
        cases = [(name, 'synthetic-typed', synthetic_edge(name), seeds, 114, None)
                 for name in ('no-findings', 'unstable-first', 'recheck-timeout', 'fixed-failure')]
    if args.archives:
        for pair in ('intervals', 'reservations'):
            for row, code, _, duration in verified_cases(args.archives / f'{pair}.zip'):
                settings = row['settings']
                if settings['methods'] == ['C']:
                    cases.append((f'{pair}-{settings["requirements"][0]}', pair, code,
                                  settings['seeds'], duration, row['id']))
    for label, defect, code, seeds, generation, source in cases:
        for order in (None, EARLY_RECHECK_V1):
            summary = compare(args.output, label, defect, code, seeds, generation, order, source=source)
            if summary['search']['delivery_incomplete'] or summary['exploration']['delivery_incomplete']:
                raise RuntimeError(f'Incomplete delivery for {label} in {summary["mode"]}')
            if order and args.edges_only:
                expected = {
                    'no-findings': [],
                    'unstable-first': ['PASS', 'FAIL'],
                    'recheck-timeout': ['TIMEOUT'],
                    'fixed-failure': [],
                }
                if summary['search']['early_rechecks'] != expected[label]:
                    raise RuntimeError(f'Unexpected Buggy Recheck sequence for {label}')
                if label == 'no-findings' and summary['search']['findings']:
                    raise RuntimeError('No-findings scenario produced a counterexample')
                if label == 'recheck-timeout' and (
                    summary['search']['status'] != 'TIMEOUT' or summary['search']['findings'] != 1
                ):
                    raise RuntimeError('Timed-out Recheck did not preserve the finding at the deadline')
                if label == 'fixed-failure' and summary['exploration']['early_rechecks'] != ['FAIL']:
                    raise RuntimeError('Fixed failure was not confirmed during Exploration')


if __name__ == '__main__':
    main()
