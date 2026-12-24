"""Independently audit the archived and experimental C schedules from primary events."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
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
            'detection_properties': sorted(witnesses),
            'fixed_confirmed_properties': sorted({key[0] for key in fixed_confirmed}),
            'phases': {scope: {**values, 'unique_inputs': len(samples[scope]),
                               'problem_properties': sorted(failed_properties[scope])}
                       for scope, values in measurements.items()}}


def audit_unreserved(events, metadata, result):
    remaining = 120 - metadata['G']
    assert metadata['T'] == 120 and 0 < remaining <= 120
    assert metadata['exploration_start_seconds'] is None
    assert result['replay_skipped_for_exploration'] == result['deferred_rechecks'] == 0
    combined = metadata['variant'] == 'combined'
    starts, finishes = {}, {}
    first_budget, max_deadline_delta = {}, defaultdict(float)
    observed_failures, saved_inputs = defaultdict(set), defaultdict(set)
    saved_findings = {}
    confirmed_properties = set()
    pending_buggy = None
    fixed_order = []
    replayed = set()
    plan = None
    revision_budgets = defaultdict(list)
    for event in events:
        stage, revision, phase = event['stage'], event.get('revision'), event.get('phase')
        outcome = event.get('result', {})
        scope = revision, phase
        if stage == 'phase_started':
            assert revision != 'fixed' or plan is not None
            budget, elapsed = event['budget'], event['revision_elapsed']
            first_budget.setdefault(revision, budget)
            assert 0 < budget <= remaining and elapsed >= 0
            delta = elapsed + budget - remaining
            # The scheduler samples the clock just before invoking the client callback.
            assert delta <= 0.01, event
            max_deadline_delta[revision] = max(max_deadline_delta[revision], delta)
            if revision_budgets[revision]:
                assert budget < revision_budgets[revision][-1], event['delivery_id']
            revision_budgets[revision].append(budget)
            starts[event['delivery_id']] = event
        elif stage == 'phase_result':
            start = starts[event['delivery_id']]
            assert not outcome.get('observation_delivery_incomplete')
            assert outcome['status'] != 'INFRASTRUCTURE_ERROR'
            finishes[event['delivery_id']] = event
            if outcome['status'] in SUBSTANTIVE:
                work = outcome.get('container_create_seconds', 0) + outcome.get('process_seconds', 0)
                assert work <= start['budget'], event['delivery_id']
            if scope == ('buggy', 'search') and pending_buggy is not None:
                assert outcome['status'] == 'TIMEOUT'
        elif stage == 'check_result' and phase in {'search', 'explore'}:
            if scope == ('buggy', 'search'):
                assert pending_buggy is None, 'Search resumed before the early Recheck'
            if outcome['status'] == 'FAIL':
                observed_failures[scope].add(identity(outcome))
        elif stage in {'counterexample', 'exploration_finding'}:
            key = identity(event)
            assert key not in saved_inputs[scope] and event['counterexample_id'] not in saved_findings
            saved_inputs[scope].add(key)
            saved_findings[event['counterexample_id']] = key
            if scope == ('buggy', 'search'):
                covered = key[0] in confirmed_properties if combined else bool(confirmed_properties)
                if not covered:
                    pending_buggy = event['counterexample_id']
        elif stage == 'early_recheck' and scope == ('buggy', 'search'):
            assert event['counterexample_id'] == pending_buggy
            key = saved_findings[pending_buggy]
            if status(outcome) == 'FAIL':
                assert event['elapsed_ms'] / 1000 - outcome.get('cleanup_seconds', 0) <= remaining + 0.01
                confirmed_properties.add(key[0])
            pending_buggy = None
        elif stage == 'replay_plan':
            plan = event

        if scope == ('fixed', 'replay'):
            if stage in {'phase_result', 'phase_skipped'}:
                key = identity(event['selection'])
                if key not in replayed:
                    fixed_order.append(('replay', key, status(outcome)))
                    replayed.add(key)
            elif stage == 'recheck':
                key = identity({'id': event['case_id'], 'input': event['input']})
                fixed_order.append(('recheck', key, event['reproduction']))
        if scope == ('fixed', 'explore') and stage == 'phase_started':
            assert replayed == set(map(identity, plan['selected']))
            assert all(value is not None if kind == 'replay' else value != 'NOT_RECHECKED'
                       for kind, _, value in fixed_order)

    assert starts.keys() == finishes.keys()
    assert all(value == remaining for value in first_budget.values())
    assert replayed == set(map(identity, plan['selected']))
    assert dict(observed_failures) == dict(saved_inputs)
    properties, delayed, expected_order = set(), [], []
    for kind, key, value in fixed_order:
        if kind == 'replay':
            expected_order.append((kind, key))
            if value == 'FAIL':
                if combined and key[0] not in properties:
                    expected_order.append(('recheck', key))
                    properties.add(key[0])
                else:
                    delayed.append(('recheck', key))
    assert [(kind, key) for kind, key, _ in fixed_order] == expected_order + delayed
    ordered_inputs = [[case['id'], case['input']] for case in plan['selected']]
    return {'events': len(events), 'phase_calls': len(starts), 'first_budget_seconds': first_budget,
            'replay_plan_sha256': sha256(json.dumps(ordered_inputs, separators=(',', ':')).encode()).hexdigest(),
            'max_client_deadline_delta_seconds': dict(max_deadline_delta),
            'saved_exploration_findings': len(saved_inputs['fixed', 'explore']),
            'client_seconds': next(event['client_elapsed'] for event in events if event['stage'] == 'completed')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+', type=Path)
    sources = {}
    paths = sorted(parser.parse_args().paths, key=lambda path: path.suffix == '.sqlite')
    for path in paths:
        if path.suffix == '.sqlite':
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                events = [json.loads(payload) for payload, in db.execute('SELECT payload FROM events ORDER BY rowid')]
            summary = json.loads(path.with_suffix('.json').read_bytes())
            result = audit(events)
            assert result['metrics'] == summary['metrics'], (path, result, summary['metrics'])
            if summary['variant'] in {'baseline', 'combined'} and 'client_elapsed' in events[0]:
                [recorded] = [event for event in events if event['stage'] == 'technical_reexecution']
                [saved] = [event for event in events if event['stage'] == 'artifact_saved']
                assert sha256(saved['code'].encode()).hexdigest() == summary['artifact_sha256']
                assert saved['generation_seconds'] == summary['G']
                for key in ('archive_sha256', 'artifact_sha256', 'seeds', 'G', 'T', 'source_run_id', 'variant',
                            'exploration_start_seconds'):
                    assert recorded[key] == summary[key], (path, key)
                if sources:
                    for key, value in sources[summary['source_run_id']].items():
                        assert summary[key] == value, (path, key)
                for actual, expected in (('planned', 'selected'), ('replayed', 'completed'), ('saved', 'saved'),
                                         ('exploration_checks', 'exploration_checks')):
                    assert result[actual] == summary['replay_coverage'][expected], (path, actual)
                result['unreserved_admission'] = audit_unreserved(events, summary, result)
            print(path.stem, json.dumps(result), flush=True)
        else:
            with ZipFile(path) as archive, path.open('rb') as source:
                digest = file_digest(source, 'sha256').hexdigest()
                session = json.loads(archive.read('session.json'))
                for row in session['runs']:
                    if row['settings']['methods'] != ['C']:
                        continue
                    events = json.loads(archive.read(f'runs/{row["id"]}/events.json'))
                    saved = next((event for event in events if event['stage'] == 'artifact_saved'), None)
                    if saved is None:
                        continue
                    sources[row['id']] = {'archive_sha256': digest, 'artifact_sha256': saved['artifact_sha256'],
                                          'G': saved['generation_seconds'], 'seeds': row['settings']['seeds'],
                                          'T': row['settings']['budget']}
                    terminal = next(event for event in events if event['stage'] == 'completed')
                    result = audit(events)
                    assert result['metrics'] == terminal['metrics'], (path, row['id'], result, terminal['metrics'])
                    print(path.stem, row['settings']['requirements'][0], json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
