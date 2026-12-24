"""Independently audit the archived and experimental C schedules from primary events."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile


SUBSTANTIVE = {'PASS', 'FAIL'}


def identity(row):
    return row['id'], json.dumps(row['input'], separators=(',', ':'), ensure_ascii=False)


def status(result):
    if result.get('completed_checks', 0) > 0 and result.get('status') in SUBSTANTIVE:
        return result['status']


def audit(events):
    discovered, replayed, raw_rechecks = {}, {}, defaultdict(set)
    exploration, exploration_ids, fixed_failures = defaultdict(set), {}, set()
    phases, unresolved_deliveries = {}, set()
    sequences = Counter()
    samples, failed_properties = defaultdict(set), defaultdict(set)
    measurements = defaultdict(Counter)
    transfer = incomplete = budget_stop = False
    plan = None
    fixed_attempts = []
    reserved_replays = deferred_rechecks = 0
    for event in events:
        kind = event['stage']
        revision, phase = event.get('revision'), event.get('phase')
        result = event.get('result', {})
        selection = event.get('selection')
        delivery = event.get('delivery_id')
        if 'delivery_sequence' in event:
            sequences[delivery] += 1
            incomplete |= delivery is None or sequences[delivery] != event['delivery_sequence']
        if kind == 'transfer_incompatible':
            transfer = True
        elif kind == 'replay_plan':
            assert plan is None
            plan = event
        elif kind == 'counterexample':
            assert event['counterexample_id'] not in discovered
            discovered[event['counterexample_id']] = identity(event)
        elif kind == 'early_recheck':
            measurements[revision + '/early_recheck']['calls'] += 1
            measurements[revision + '/early_recheck']['runner_seconds'] += result.get('duration', 0)
            if revision == 'buggy':
                assert event['counterexample_id'] in discovered
                raw_rechecks['buggy', 'search', discovered[event['counterexample_id']]].add(status(result))
        elif kind == 'check_result' and phase in {'search', 'explore'}:
            scope = revision + '/' + phase
            measurements[scope][result['status']] += 1
            if 'input' in result and result['status'] in SUBSTANTIVE:
                key = identity(result)
                samples[scope].add(key)
                if phase == 'explore':
                    exploration[key].add(result['status'])
                if result['status'] == 'FAIL':
                    failed_properties[scope].add(key[0])
                    if phase == 'explore':
                        fixed_failures.add(('explore', key))
        elif kind == 'phase_started' and delivery:
            unresolved_deliveries.add(delivery)
        elif kind == 'recheck_deferred':
            deferred_rechecks += 1
        elif kind in {'phase_result', 'phase_skipped'}:
            unresolved_deliveries.discard(delivery)
            incomplete |= bool(result.get('observation_delivery_incomplete'))
            if delivery:
                incomplete |= not (sequences[delivery] == result.get('delivered_observations')
                                   == result.get('runner_observations'))
            if revision == 'fixed':
                budget_stop |= result.get('stop_reason') == 'BUDGET_EXHAUSTED' or result['status'] == 'TIMEOUT'
            scope = revision + '/' + phase
            if phase == 'replay' and selection and identity(selection) in replayed:
                scope += '_recheck'
            measurements[scope]['runner_seconds'] += result.get('duration', 0)
            if selection and status(result):
                samples[scope].add(identity(selection))
                measurements[scope][status(result)] += 1
                if status(result) == 'FAIL':
                    failed_properties[scope].add(selection['id'])
            if not selection:
                phases[revision] = result
                continue
            key = identity(selection)
            outcome = None if result.get('observation_delivery_incomplete') else status(result)
            if revision == 'buggy':
                raw_rechecks['buggy', 'search', key].add(outcome)
            elif phase == 'replay':
                if key in replayed:
                    raw_rechecks['fixed', 'replay', key].add(outcome)
                else:
                    reserved_replays += result.get('stop_reason') == 'EXPLORATION_RESERVE'
                    replayed[key] = outcome
                    if outcome:
                        fixed_attempts.append(key)
                    if outcome == 'FAIL':
                        fixed_failures.add(('replay', key))
            elif phase == 'explore_recheck':
                raw_rechecks['fixed', 'explore', key].add(outcome)
        if kind == 'early_recheck' and revision == 'fixed':
            # Findings are recorded before the corresponding strict result.
            raw_rechecks['fixed', 'explore', exploration_ids[event['counterexample_id']]].add(status(result))
        if kind == 'exploration_finding':
            exploration_ids[event['counterexample_id']] = identity(event)

    def confirmed(revision, phase, key):
        return raw_rechecks[revision, phase, key] == {'FAIL'}

    findings = list(dict.fromkeys(discovered.values()))
    groups = defaultdict(list)
    ordered = sorted(findings, key=lambda key: not confirmed('buggy', 'search', key))
    for key in ordered:
        groups[key[0]].append(key)
    scores = {key: index for group in groups.values() for index, key in enumerate(group)}
    selected = [key for key in ordered if scores[key] < 5]
    omitted = [key for key in ordered if scores[key] >= 5]
    assert plan['limit_per_property'] == 5
    assert [identity(case) for case in plan['selected']] == selected
    assert [identity(case) for case in plan['omitted_findings']] == omitted
    assert list(replayed) == selected[:len(replayed)], 'Replay must follow the frozen plan'
    clean = not (incomplete or unresolved_deliveries or transfer)
    replay_complete = list(replayed) == selected and all(replayed.values())
    fixed_confirmed = {key for phase, key in fixed_failures if confirmed('fixed', phase, key)}
    for key, outcome in replayed.items():
        if outcome:
            exploration[key].add(outcome)
    passed = {key for key in findings if exploration[key] == {'PASS'}}
    buggy, fixed = phases.get('buggy', {}), phases.get('fixed', {})

    def usable(result):
        return (result.get('status') in SUBSTANTIVE | {'TIMEOUT'}
                and not result.get('counters', {}).get('technical_errors')
                and not result.get('observation_delivery_incomplete'))

    def ended(result):
        return (usable(result) and (result.get('complete') or result['status'] == 'TIMEOUT')
                or result.get('status') == 'NO_CHECKS' and not result.get('counters', {}).get('technical_errors'))

    fixed_complete = ended(fixed) and usable(fixed) and fixed.get('completed_checks', 0) > 0
    F = ('UNKNOWN' if fixed_failures else 0 if
         clean and fixed_complete and replay_complete and not fixed.get('counters', {}).get('failures')
         else 'UNKNOWN')
    if fixed_confirmed:
        F = 1
    D = 'UNKNOWN'
    witnesses = {key[0] for key in passed if confirmed('buggy', 'search', key)}
    if witnesses:
        D = 1
    elif clean and ended(buggy) and (ended(fixed) or budget_stop and fixed.get('status') in {None, 'NOT_RUN'}):
        if all(confirmed('buggy', 'search', key) and key in passed | fixed_confirmed for key in findings):
            D = 0
    return {'metrics': {'D': D, 'F': F, 'F_all': 'UNKNOWN' if F == 0 and len(passed) < len(findings) else F},
            'confirmed_buggy': sum(confirmed('buggy', 'search', key) for key in findings),
            'confirmed_fixed': len(fixed_confirmed), 'planned': len(selected), 'replayed': len(fixed_attempts),
            'replay_results': dict(Counter(replayed[key] for key in fixed_attempts)),
            'saved': len(findings), 'exploration_checks': fixed.get('completed_checks', 0),
            'replay_skipped_for_exploration': reserved_replays, 'deferred_rechecks': deferred_rechecks,
            'replay_skipped_for_exploration': reserved_replays, 'deferred_rechecks': deferred_rechecks,
            'replay_skipped_for_exploration': reserved_replays, 'deferred_rechecks': deferred_rechecks,
            'detection_properties': sorted(witnesses),
            'fixed_confirmed_properties': sorted({key[0] for key in fixed_confirmed}),
            'phases': {scope: {**values, 'unique_inputs': len(samples[scope]),
                               'problem_properties': sorted(failed_properties[scope])}
                       for scope, values in measurements.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+', type=Path)
    for path in parser.parse_args().paths:
        if path.suffix == '.sqlite':
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                events = [json.loads(payload) for payload, in db.execute('SELECT payload FROM events ORDER BY rowid')]
            expected = json.loads(path.with_suffix('.json').read_bytes())['metrics']
            result = audit(events)
            assert result['metrics'] == expected, (path, result, expected)
            print(path.stem, json.dumps(result), flush=True)
        else:
            with ZipFile(path) as archive:
                session = json.loads(archive.read('session.json'))
                for row in session['runs']:
                    if row['settings']['methods'] != ['C']:
                        continue
                    events = json.loads(archive.read(f'runs/{row["id"]}/events.json'))
                    if not any(event['stage'] == 'artifact_saved' for event in events):
                        continue
                    terminal = next(event for event in events if event['stage'] == 'completed')
                    result = audit(events)
                    assert result['metrics'] == terminal['metrics'], (path, row['id'], result, terminal['metrics'])
                    print(path.stem, row['settings']['requirements'][0], json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
