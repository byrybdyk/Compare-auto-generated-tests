"""Reconstruct execution-4 outcomes from recorded observations."""
from app.protocol_v2 import canonical
from app.technical_execution import LIMITED_REPLAY_V1, replay_input_key


def incomplete_delivery(events):
    pending = set()
    cursors = {}
    incomplete = False
    for event in events:
        delivery_id = event.get('delivery_id')
        if 'delivery_sequence' in event:
            expected = cursors.get(delivery_id, 0) + 1
            incomplete |= delivery_id is None or event['delivery_sequence'] != expected
            cursors[delivery_id] = expected
        if event['stage'] in {'phase_started', 'phase_result'}:
            scope = delivery_id or (event.get('artifact_sha256'), event.get('revision'), event.get('phase'))
            if event['stage'] == 'phase_started':
                pending.add(scope)
            else:
                pending.discard(scope)
                incomplete |= bool(event['result'].get('observation_delivery_incomplete'))
                if delivery_id:
                    summary = event['result']
                    incomplete |= not (summary.get('runner_observations') == summary.get('delivered_observations')
                                       == cursors.get(delivery_id, 0))
    return incomplete or bool(pending)


def metrics_from_evidence(events):
    limited = any(event['stage'] == 'replay_plan' and event.get('version') == LIMITED_REPLAY_V1 for event in events)

    def input_key(property_id, wire_input):
        return replay_input_key(property_id, wire_input) if limited else canonical([property_id, wire_input])

    phases, checks, confirmations = {}, {}, {}
    replay_attempts = {}
    pending_replays = set()
    pending_evaluations = set()
    transfers = set()
    budget_exhausted = False
    budget = None
    for event in events:
        stage = event['stage']
        digest = event.get('artifact_sha256')
        if stage == 'transfer_incompatible':
            transfers.add(digest)
        if stage == 'generation':
            budget = event.get('budget')
            budget_exhausted = False
        if stage == 'artifact_saved' and budget is not None:
            budget_exhausted = event['generation_seconds'] >= budget
        if stage == 'generation_stopped':
            budget_exhausted = event.get('reason') in {
                'BUDGET_EXHAUSTED', 'INVALID_RESULT', 'OUTPUT_LIMIT_EXCEEDED', 'RESULT_TOO_LARGE', 'ARTIFACT_CONTRACT',
            }
        if stage not in {'phase_started', 'phase_result', 'check_result', 'recheck'}:
            continue
        revision = event['revision']
        phase = event.get('phase', 'recheck')
        scope = (digest, revision, phase)
        if stage == 'phase_started':
            selection = event.get('selection')
            if phase == 'replay' and selection:
                pending_replays.add((*scope, input_key(selection['id'], selection['input'])))
            if phase == 'evaluate':
                pending_evaluations.add(scope)
            continue
        if stage == 'recheck':
            key = input_key(event['case_id'], event['input'])
            confirmations.setdefault((*scope, key), set()).add(event['reproduction'])
            continue
        result = event['result']
        if stage == 'phase_result':
            if result.get('observation_delivery_incomplete'):
                continue
            pending_evaluations.discard(scope)
            selection = event.get('selection')
            if selection:
                key = input_key(selection['id'], selection['input'])
                observed = (*scope, key)
                status = result.get('status') if result.get('completed_checks', 0) else None
                confirmation = phase in {'recheck', 'explore_recheck'}
                if phase == 'replay':
                    pending_replays.discard(observed)
                    confirmation = replay_attempts.get(observed) == 'FAIL'
                    replay_attempts.setdefault(observed, status)
                    if not confirmation:
                        checks[observed] = {status} if status in {'PASS', 'FAIL'} else set()
                if confirmation and status in {'PASS', 'FAIL'}:
                    value = 'REPRODUCED' if status == 'FAIL' else 'UNSTABLE'
                    confirmations.setdefault(observed, set()).add(value)
                continue
            phases[scope] = result
        if revision != 'fixed' or phase not in {'evaluate', 'replay'}:
            continue
        cases = result.get('case_results', []) if stage == 'phase_result' else [result]
        for case in cases:
            if 'id' in case and 'input' in case:
                key = input_key(case['id'], case['input'])
                checks.setdefault((*scope, key), set()).add(case['status'])

    def reproduced(digest, revision, phase, key):
        return confirmations.get((digest, revision, phase, key)) == {'REPRODUCED'}

    def keys(result, field, statuses=None):
        return {input_key(case['id'], case['input']) for case in result.get(field, [])
                if 'input' in case and (statuses is None or case['status'] in statuses)}

    def usable(result):
        return (result.get('status') in {'PASS', 'FAIL', 'TIMEOUT'}
                and result.get('completed_checks', 0) > 0
                and not result.get('counters', {}).get('technical_errors'))

    metrics = {'D': 0 if budget_exhausted else 'UNKNOWN', 'F': 'UNKNOWN'}
    if any(revision == 'fixed' and values == {'REPRODUCED'}
           for (_, revision, _, _), values in confirmations.items()):
        metrics['F'] = 1
    for (digest, revision, phase, key), statuses in checks.items():
        if (revision == 'fixed' and phase in {'evaluate', 'replay'} and statuses == {'PASS'}
                and (digest, revision, phase, key) not in pending_replays
                and (digest, revision, phase) not in pending_evaluations
                and reproduced(digest, 'buggy', 'recheck', key)):
            metrics['D'] = 1
    for (digest, revision, phase), buggy in phases.items():
        if revision != 'buggy' or phase not in {'evaluate', 'search'}:
            continue
        is_search = phase == 'search'
        fixed_phase = 'replay' if is_search else 'evaluate'
        fixed = phases.get((digest, 'fixed', 'explore' if is_search else 'evaluate'), {})
        candidates = keys(buggy, 'candidates') if is_search else keys(buggy, 'case_results', {'FAIL'})
        outcomes = [checks.get((digest, 'fixed', fixed_phase, key), set()) for key in candidates]
        replay_complete = all(status in ({'PASS'}, {'FAIL'}) for status in outcomes)
        fixed_confirmed = all(status != {'FAIL'} or reproduced(digest, 'fixed', 'replay', key)
                              for key, status in zip(candidates, outcomes))
        buggy_confirmed = all(reproduced(digest, 'buggy', 'recheck', key) for key in candidates)
        model_failure = (not buggy.get('completed_checks', 0)
                         and buggy.get('status') in {'ARTIFACT_CONTRACT', 'ARGUMENT_INCOMPATIBLE'})
        valid_buggy = usable(buggy) if is_search else buggy.get('complete') and buggy.get('completed_checks', 0)
        valid_fixed = usable(fixed) if is_search else fixed.get('complete') and fixed.get('completed_checks', 0)
        if metrics['D'] != 1 and digest not in transfers and (
                model_failure or (valid_buggy and (is_search or fixed.get('complete'))
                                  and buggy_confirmed and replay_complete and (fixed_confirmed or not is_search))):
            metrics['D'] = 0
        fixed_recheck_phase = 'explore_recheck' if is_search else 'recheck'
        fixed_findings = keys(fixed, 'candidates') if is_search else keys(fixed, 'case_results', {'FAIL'})
        if (metrics['F'] != 1 and digest not in transfers and valid_fixed
                and (not is_search or (valid_buggy and replay_complete and fixed_confirmed))
                and all(reproduced(digest, 'fixed', fixed_recheck_phase, key) for key in fixed_findings)):
            metrics['F'] = 0
    if incomplete_delivery(events):
        return {key: 1 if value == 1 else 'UNKNOWN' for key, value in metrics.items()}
    return metrics
