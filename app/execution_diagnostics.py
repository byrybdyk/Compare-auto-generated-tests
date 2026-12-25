"""Reconcile descriptive execution counts using the retained primary journal."""

from collections import Counter, defaultdict

from app.accumulated_metrics import incomplete_delivery
from app.scientific_metrics import scientific_method, scientific_outcomes
from app.technical_execution import replay_input_key

SUBSTANTIVE = {'PASS', 'FAIL'}
PHASE_EVENTS = {'phase_started', 'phase_result', 'phase_skipped'}
DETAIL_FIELDS = ('detail', 'stage', 'path', 'code', 'position', 'line', 'column')


def diagnostic_snapshot(events):
    method = scientific_method(events)
    if not method:
        return None
    incomplete = incomplete_delivery(events)
    reason_sources = {}
    outcomes = scientific_outcomes(events, method, incomplete=incomplete, reason_sources=reason_sources)
    return execution_diagnostics(events, method, incomplete=incomplete, outcomes=outcomes, reason_sources=reason_sources)


def _identity(case):
    if isinstance(case, dict) and isinstance(case.get('input'), dict) and (
        set(case['input']) == {'args', 'kwargs'}
    ):
        return replay_input_key(case.get('case_id', case.get('id')), case['input'])
    return None


def _reproduction(result):
    if result.get('observation_delivery_incomplete') or not result.get('completed_checks'):
        return 'NOT_RECHECKED'
    return {'FAIL': 'REPRODUCED', 'PASS': 'UNSTABLE'}.get(result.get('status'), 'NOT_RECHECKED')


def _scope_sort(item):
    return tuple(value or '' for value in item[0])


def execution_diagnostics(events, method, *, incomplete, outcomes, reason_sources=None):
    delivered, closed = set(), set()
    scoped_calls = defaultdict(Counter)
    observed_results = Counter()
    findings, findings_by_id = defaultdict(set), {}
    attempts, historical_open = {}, {}
    classifications = {}
    markers = {}
    notes = {}
    replay = {}
    plan, explore = None, None
    phase_starts = {}
    metric_evidence = {}
    reason_positions = defaultdict(list)
    for reason, index in (reason_sources or {}).items():
        reason_positions[index].append(reason)
    digest = None

    def note(reason, revision, phase, index, details=None):
        if not reason:
            return
        details = details or {}
        scope = reason, revision, phase
        old = notes.get(scope)
        if old is None or sum(key in details for key in DETAIL_FIELDS) > len(old['details']):
            notes[scope] = {'reason': reason, 'revision': revision, 'phase': phase, 'event_index': index,
                            'details': {key: details[key] for key in DETAIL_FIELDS if key in details}}

    def calls(scope, results, fallback=None):
        identities = scoped_calls[scope]
        for result in results:
            if result.get('check_started', result.get('status') in SUBSTANTIVE):
                wire = result.get('input', fallback)
                identity = _identity({'input': wire})
                identities[identity] += 1

    def phase_outcome(revision, phase, result, index):
        status = result.get('status')
        reason = result.get('stop_reason') or status
        if reason not in SUBSTANTIVE | {'COMPLETED', None}:
            note(reason, revision, phase, index, result)

    def reference(reason, scope, index):
        metric_evidence[reason] = {'event_index': index, 'revision': scope[0], 'phase': scope[1]}

    for index, event in enumerate(events):
        stage = event['stage']
        delivery = event.get('delivery_id')
        if delivery and 'delivery_sequence' in event:
            position = (delivery, event['delivery_sequence'])
            if position in delivered:
                continue
            delivered.add(position)
        if stage == 'artifact_saved':
            digest = event.get('artifact_sha256')
        if event.get('artifact_sha256') not in {None, digest} and digest is not None:
            continue
        revision, phase = event.get('revision'), event.get('phase')
        scope = revision, phase
        for reason in reason_positions.get(index, ()):
            reference(reason, scope, index)
        result = event.get('result', {})
        if stage == 'generation_stopped':
            note(event.get('reason'), None, 'generation', index, event.get('evidence'))
        elif stage == 'generation_event' and event.get('event', {}).get('type') == 'artifact_rejected':
            note('ARTIFACT_CONTRACT', None, 'generation', index, event['event'])
        elif stage == 'transfer_incompatible':
            note(event.get('reason') or 'TRANSFER_INCOMPATIBLE', 'fixed', phase or 'transfer', index)
            reference('TRANSFER_INCOMPATIBLE', ('fixed', phase or 'transfer'), index)
        elif stage == 'completed' and event.get('reason'):
            note(event['reason'], None, None, index)
        elif stage == 'replay_plan':
            plan = event
            reference('REPLAY_INCOMPLETE', ('fixed', 'replay'), index)
        elif stage in {'counterexample', 'finding', 'exploration_finding'}:
            identity = _identity(event)
            if identity is not None:
                findings[scope].add(identity)
                if event.get('counterexample_id'):
                    findings_by_id[event['counterexample_id']] = (scope, identity, event['input'])
        elif stage == 'early_recheck':
            finding = findings_by_id.get(event.get('counterexample_id'))
            if finding:
                scope, identity, wire = finding
            else:
                identity = _identity(event)
                wire = event.get('input')
                note('RECHECK_INPUT_UNLINKED', *scope, index)
            attempts[('early', delivery or index, event.get('delivery_sequence', index))] = (
                scope, 'early', identity, result, index)
            cases = result.get('case_results', [])
            if not cases and result.get('completed_checks', 0) == 1 and result.get('status') in SUBSTANTIVE:
                cases = [result]
            calls((*scope, 'early_recheck'), cases, fallback=wire)
            phase_outcome(*scope, result, index)
        elif stage == 'recheck':
            identity = _identity(event)
            origin = (('evaluate' if method == 'A' else 'search') if revision == 'buggy'
                      else 'explore' if phase == 'explore_recheck' else 'evaluate') if phase != 'replay' else 'replay'
            markers[((revision, origin), identity)] = (event.get('reproduction'), index, event.get('source'))
        elif stage == 'check_result':
            operation = classifications.get(delivery, (scope, 'phase')) if delivery else (
                historical_open.get(scope, (None, scope, 'phase'))[1:])
            observed_results.setdefault(delivery or scope, 0)
            observed_results[delivery or scope] += result.get('status') in SUBSTANTIVE
            calls((*operation[0], operation[1]), [result])
            if result.get('status') not in SUBSTANTIVE | {'PRECONDITION_SKIPPED', None}:
                note(result['status'], *scope, index, result)
            if result.get('status') == 'UNEXPECTED_EXCEPTION_UNVERIFIED':
                reference('UNEXPECTED_EXCEPTION_UNVERIFIED', scope, index)
        elif stage in PHASE_EVENTS:
            identity = _identity(event.get('selection'))
            started = stage == 'phase_started'
            if delivery and delivery in closed:
                continue
            previous = historical_open.get(scope) if not delivery and not started else None
            key = delivery or (previous[0] if previous else index)
            if phase == 'replay' and identity is not None:
                mode = event.get('recheck_mode')
                if mode:
                    operation = f'{mode}_recheck'
                else:
                    entry = replay.setdefault(identity, {'invocation': key, 'result': None})
                    if key == entry['invocation']:
                        operation = 'phase'
                    elif plan and len(replay) < len(plan.get('selected', [])):
                        operation = 'early_recheck'
                    else:
                        operation = 'late_recheck'
                origin = scope
                if operation == 'phase' and not started:
                    entry['result'] = result
            elif phase in {'recheck', 'explore_recheck'}:
                operation = 'late_recheck'
                origin = (revision, 'explore' if phase == 'explore_recheck'
                          else 'search' if method == 'C' and revision == 'buggy' else 'evaluate')
            else:
                operation, origin = 'phase', scope
            scoped_calls.setdefault((*origin, operation), Counter())
            if started:
                phase_starts.setdefault(key, (scope, index))
                if delivery:
                    classifications.setdefault(delivery, (origin, operation))
                else:
                    historical_open[scope] = key, origin, operation
            else:
                phase_starts.pop(key, None)
                if delivery:
                    closed.add(delivery)
                else:
                    historical_open.pop(scope, None)
                phase_outcome(*scope, result, index)
                cases = result.get('case_results', [])
                if not result.get('streamed') and (delivery or scope) not in observed_results:
                    fallback = (event.get('selection') or {}).get('input')
                    calls((*origin, operation), cases, fallback=fallback)
                recorded = observed_results.pop(delivery or scope, sum(
                    case.get('status') in SUBSTANTIVE for case in cases))
                if result.get('completed_checks', 0) > recorded:
                    note('CHECK_EVIDENCE_MISSING', *scope, index)
                if result.get('observation_delivery_incomplete'):
                    reference('INCOMPLETE_OBSERVATIONS', scope, index)
                if phase == 'replay' and operation == 'phase' and (
                    not result.get('completed_checks') or result.get('status') not in SUBSTANTIVE
                ):
                    reference('REPLAY_INCOMPLETE', scope, index)
                if phase == 'replay' and operation != 'phase' and _reproduction(result) == 'NOT_RECHECKED':
                    reference('REPLAY_RECHECK_INCOMPLETE', scope, index)
                if revision == 'fixed' and phase == 'evaluate':
                    reference('FIXED_EVALUATION_INCOMPLETE', scope, index)
            if operation in {'early_recheck', 'late_recheck'}:
                mode = 'early' if operation == 'early_recheck' else 'late'
                if started:
                    attempts.setdefault(key, (origin, mode, identity, None, index))
                else:
                    mode = 'skipped' if stage == 'phase_skipped' else mode
                    attempts[key] = origin, mode, identity, result, index
            if phase == 'explore':
                explore = (result, index)

    rechecks = defaultdict(Counter)
    linked = set()
    for scope, mode, identity, result, _ in attempts.values():
        counts = rechecks[scope]
        if mode == 'skipped':
            counts['not_attempted'] += 1
        else:
            counts[mode] += 1
            counts[_reproduction(result or {})] += 1
        if identity:
            linked.add((scope, identity))
    for (scope, identity), (status, index, source) in markers.items():
        if source == 'not_started':
            rechecks[scope]['not_attempted'] += 1
            note('NOT_RECHECKED', *scope, index)
        elif (scope, identity) not in linked:
            rechecks[scope]['unlinked_markers'] += 1
            note(status or 'RECHECK_RESULT_MISSING', *scope, index)
    if phase_starts:
        scope, index = next(iter(phase_starts.values()))
        note('PHASE_RESULT_MISSING', *scope, index)
        if 'INCOMPLETE_OBSERVATIONS' not in metric_evidence:
            reference('INCOMPLETE_OBSERVATIONS', scope, index)
        reference('INCOMPLETE_RUN', scope, index)

    replay_summary = exploration = None
    if method == 'C':
        selected = {_identity(case) for case in plan['selected']} if plan and 'selected' in plan else None
        if selected is not None:
            selected.discard(None)
        replay_summary = {'saved': len(findings['buggy', 'search']), 'planned': None, 'omitted': None,
                          'attempted': None, 'completed': None, 'incomplete': None, 'not_attempted': None}
        if selected is not None:
            completed = skipped = attempted = 0
            for identity in selected:
                if identity not in replay:
                    continue
                result = replay[identity]['result'] or {}
                if result.get('status') == 'NOT_RUN':
                    skipped += 1
                    continue
                attempted += 1
                if result.get('status') in SUBSTANTIVE and result.get('completed_checks') and (
                    not result.get('observation_delivery_incomplete')
                ):
                    completed += 1
            replay_summary.update(planned=len(selected), omitted=plan.get('omitted'), completed=completed,
                                  attempted=attempted, incomplete=attempted - completed,
                                  not_attempted=len(selected) - attempted, explicitly_skipped=skipped)
        explore_counts = scoped_calls.get(('fixed', 'explore', 'phase'), {})
        result, position = explore or ({}, None)
        if position is not None:
            reference('FIXED_EVALUATION_INCOMPLETE', ('fixed', 'explore'), position)
        exploration = {'status': result.get('status') or ('RUNNING' if explore else None),
                       'reason': result.get('stop_reason'), 'event_index': position,
                       'completed_checks': result.get('completed_checks'),
                       'observed_calls': sum(explore_counts.values()) if explore else None,
                       'observed_findings': len(findings['fixed', 'explore']) if explore else None}

    if incomplete or any(row['unlinked_markers'] for row in rechecks.values()):
        if evidence := metric_evidence.get('INCOMPLETE_OBSERVATIONS'):
            note('INCOMPLETE_OBSERVATIONS', evidence['revision'], evidence['phase'], evidence['event_index'])
        else:
            note('INCOMPLETE_OBSERVATIONS', None, None, None)
    unknown = {metric: reasons for metric, reasons in outcomes.get('unknown_reasons', {}).items()}
    for metric, value in outcomes.get('metrics', {}).items():
        if value == 'UNKNOWN' and not unknown.get(metric):
            unknown[metric] = ['INSUFFICIENT_EVIDENCE']
    return {
        'metrics': outcomes['metrics'],
        'rechecks': [{'revision': revision, 'phase': phase,
                      **{key: counts[key] for key in ('early', 'late', 'REPRODUCED', 'UNSTABLE', 'NOT_RECHECKED',
                                                       'not_attempted', 'unlinked_markers')}}
                     for (revision, phase), counts in sorted(rechecks.items(), key=_scope_sort)],
        'replay': replay_summary,
        'exploration': exploration,
        'typed_calls': [{'revision': revision, 'phase': phase, 'operation': operation,
                         'observed_calls': sum(identities.values()), 'inputs_recorded': sum(identities.values()) - identities[None],
                         'unique_inputs': len(identities) - (None in identities),
                         'repeat_calls': sum(identities.values()) - identities[None] - (len(identities) - (None in identities))}
                        for (revision, phase, operation), identities in sorted(scoped_calls.items(), key=_scope_sort)],
        'evidence': list(notes.values()),
        'unknown': unknown,
        'unknown_evidence': {metric: {reason: metric_evidence.get(reason) for reason in reasons}
                             for metric, reasons in unknown.items()},
        'incomplete': bool(incomplete or any(row['unlinked_markers'] for row in rechecks.values())
                           or any(key[0] in {'CHECK_EVIDENCE_MISSING', 'RECHECK_INPUT_UNLINKED'} for key in notes)),
    }
