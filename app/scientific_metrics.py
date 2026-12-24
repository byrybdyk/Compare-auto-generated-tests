"""Recompute the approved generation-4 outcomes from primary run evidence."""

from collections import Counter, defaultdict

from app.technical_execution import SCIENTIFIC_ORDERS, SCIENTIFIC_REPLAY_LIMIT, SCIENTIFIC_V1, replay_input_key

SUBSTANTIVE = {'PASS', 'FAIL'}
GENERATION_FAILURES = {
    'BUDGET_EXHAUSTED', 'INVALID_RESULT', 'OUTPUT_LIMIT_EXCEEDED', 'RESULT_TOO_LARGE', 'ARTIFACT_CONTRACT',
}


def scientific_profile(events):
    for event in events:
        if event['stage'] == 'scientific_profile' and event.get('version') in SCIENTIFIC_ORDERS:
            return event['version'], event['method']
        settings = event.get('settings', {})
        if event['stage'] == 'queued' and settings.get('execution_order') in SCIENTIFIC_ORDERS:
            return settings['execution_order'], settings['methods'][0]
    return SCIENTIFIC_V1, None


def scientific_method(events):
    return scientific_profile(events)[1]


def scientific_outcomes(events, method, *, incomplete, reason_sources=None):
    def key(case):
        return replay_input_key(case['id'], case['input'])

    def check_status(result):
        return result.get('status') if result.get('completed_checks', 0) else None

    def usable(result):
        return (result.get('status') in SUBSTANTIVE | {'TIMEOUT'}
                and not result.get('counters', {}).get('technical_errors')
                and not result.get('observation_delivery_incomplete'))

    buggy_phase = 'evaluate' if method == 'A' else 'search'
    fixed_phase = 'evaluate' if method == 'A' else 'explore'
    phases, findings, replay, plan = {}, {}, {}, None
    statuses, fixed_failures, repeats = defaultdict(set), set(), defaultdict(set)
    findings_by_id = {}
    digest = None
    generation_failed = exhausted = transfer = False
    generation_budget = None
    fixed_budget_boundary = False
    ambiguous_exception = set()
    termination_reason = None
    finding_indices, fixed_failure_indices = {}, {}
    for event_index, event in enumerate(events):
        stage = event['stage']
        if stage == 'generation':
            generation_budget = event['budget']
        elif stage == 'generation_stopped':
            generation_failed = event.get('reason') in GENERATION_FAILURES
            exhausted = event.get('reason') == 'BUDGET_EXHAUSTED'
            termination_reason = event.get('reason')
        elif stage == 'artifact_saved':
            digest = event['artifact_sha256']
            exhausted = generation_budget is not None and event['generation_seconds'] >= generation_budget
            generation_failed = exhausted
            termination_reason = 'BUDGET_EXHAUSTED' if exhausted else None
        if digest is None or event.get('artifact_sha256') != digest:
            continue
        revision, phase = event.get('revision'), event.get('phase')
        if stage == 'transfer_incompatible':
            transfer = True
        elif stage == 'replay_plan':
            plan = event
        elif stage in {'counterexample', 'finding', 'exploration_finding'} and 'counterexample_id' in event:
            identity = key(event)
            findings_by_id[event['counterexample_id']] = identity
            if revision == 'buggy':
                findings.setdefault(identity, event)
                if reason_sources is not None:
                    finding_indices.setdefault(identity, event_index)
            else:
                fixed_failures.add((phase, identity))
                if reason_sources is not None:
                    fixed_failure_indices.setdefault((phase, identity), event_index)
        elif stage == 'early_recheck':
            identity = findings_by_id.get(event.get('counterexample_id'))
            if identity is not None:
                status = check_status(event['result'])
                repeats[revision, phase, identity].add(
                    'REPRODUCED' if status == 'FAIL' else 'UNSTABLE' if status == 'PASS' else 'NOT_RECHECKED')
        elif stage in {'phase_result', 'phase_skipped', 'check_result'}:
            result = event['result']
            if (result.get('status') == 'UNEXPECTED_EXCEPTION_UNVERIFIED'
                    or result.get('counters', {}).get('unexpected_exception_unverified')):
                ambiguous_exception.add(revision)
            if stage != 'check_result':
                at_budget = result.get('stop_reason') == 'BUDGET_EXHAUSTED' or result.get('status') == 'TIMEOUT'
                exhausted |= at_budget
                fixed_budget_boundary |= revision == 'fixed' and at_budget
                reason = result.get('stop_reason')
                if reason not in {None, 'COMPLETED', 'NO_CHECKS', 'REPLAY_INCOMPLETE'}:
                    termination_reason = reason
                selection = event.get('selection')
                if selection:
                    identity = key(selection)
                    status = check_status(result) if usable(result) else None
                    if phase == 'replay' and identity not in replay:
                        replay[identity] = status
                        if status == 'FAIL':
                            fixed_failures.add(('replay', identity))
                            if reason_sources is not None:
                                fixed_failure_indices.setdefault(('replay', identity), event_index)
                    elif phase in {'replay', 'recheck', 'explore_recheck'}:
                        original = 'replay' if phase == 'replay' else buggy_phase if revision == 'buggy' else fixed_phase
                        repeats[revision, original, identity].add(
                            'REPRODUCED' if status == 'FAIL' else 'UNSTABLE' if status == 'PASS' else 'NOT_RECHECKED')
                    continue
                if not selection:
                    phases[revision, phase] = result
            if revision != 'fixed' or phase != fixed_phase:
                continue
            for case in [result] if stage == 'check_result' else result.get('case_results', []):
                if 'input' not in case:
                    continue
                identity = key(case)
                if identity in findings:
                    statuses[identity].add(case['status'])
                if case['status'] == 'FAIL':
                    fixed_failures.add((phase, identity))
                    if reason_sources is not None:
                        fixed_failure_indices.setdefault((phase, identity), event_index)

    def reproduced(revision, phase, identity):
        return repeats[revision, phase, identity] == {'REPRODUCED'}

    buggy = phases.get(('buggy', buggy_phase), {})
    fixed = phases.get(('fixed', fixed_phase), {})
    selected, omitted = [], []
    replay_complete = None
    replay_rechecks_complete = None
    if method == 'C':
        ordered = sorted(findings, key=lambda identity: not reproduced('buggy', buggy_phase, identity))
        counts = Counter()
        for identity in ordered:
            name = findings[identity]['id']
            (selected if counts[name] < SCIENTIFIC_REPLAY_LIMIT else omitted).append(identity)
            counts[name] += 1
        valid_plan = bool(plan and plan.get('version') == scientific_profile(events)[0]
                          and plan.get('limit_per_property') == SCIENTIFIC_REPLAY_LIMIT
                          and [key(case) for case in plan.get('selected', [])] == selected
                          and [key(case) for case in plan.get('omitted_findings', [])] == omitted
                          and plan.get('omitted') == len(omitted)
                          and plan.get('unique_findings') == len(findings))
        replay_complete = (valid_plan and list(replay) == selected
                           and all(replay[identity] in SUBSTANTIVE for identity in selected))
        replay_rechecks_complete = replay_complete and all(
            repeats['fixed', 'replay', identity] in ({'REPRODUCED'}, {'UNSTABLE'})
            for identity in selected if replay.get(identity) == 'FAIL')
        if valid_plan:
            for identity in selected:
                if replay.get(identity) in SUBSTANTIVE:
                    statuses[identity].add(replay[identity])
    else:
        valid_plan = True

    fixed_confirmed = {identity for phase, identity in fixed_failures if reproduced('fixed', phase, identity)}
    fixed_positive = bool(fixed_confirmed)
    passed = {identity for identity, values in statuses.items() if values == {'PASS'}}
    detected = any(reproduced('buggy', buggy_phase, identity) for identity in passed)
    unresolved = [identity for identity in findings if (
        not reproduced('buggy', buggy_phase, identity)
        or identity not in passed and identity not in fixed_confirmed)]
    clean_evidence = not incomplete and not transfer
    fixed_complete = bool(usable(fixed) and fixed.get('completed_checks') and (
        fixed.get('complete') if method == 'A' else fixed.get('complete') or fixed.get('status') == 'TIMEOUT'))
    no_fixed_failure = not (fixed_failures or fixed.get('status') == 'FAIL'
                            or fixed.get('counters', {}).get('failures'))
    F = (1 if fixed_positive else 0 if clean_evidence and fixed_complete and no_fixed_failure
         and (method == 'A' or replay_complete) else 'UNKNOWN')
    F_all = F if F != 0 or len(passed) == len(findings) else 'UNKNOWN'
    model_failure = (not buggy.get('completed_checks')
                     and 'buggy' not in ambiguous_exception
                     and buggy.get('status') in {'ARTIFACT_CONTRACT', 'ARGUMENT_INCOMPATIBLE'})
    def ended(result):
        return (usable(result) and (result.get('complete') or result.get('status') == 'TIMEOUT')
                or result.get('status') == 'NO_CHECKS' and not result.get('counters', {}).get('technical_errors'))

    finished_or_budget = ended(buggy) and (
        ended(fixed) or fixed_budget_boundary and fixed.get('status') in {None, 'NOT_RUN'})
    D = (1 if detected else 0 if clean_evidence and (
        generation_failed or model_failure or finished_or_budget and not unresolved and valid_plan) else 'UNKNOWN')
    reasons = {}
    if D == 'UNKNOWN':
        reasons['D'] = (['UNRESOLVED_BUGGY_FINDINGS'] if unresolved else []) + (
            ['INCOMPLETE_OBSERVATIONS'] if incomplete else ['TRANSFER_INCOMPATIBLE'] if transfer else
            ['INCOMPLETE_RUN'] if not (finished_or_budget and valid_plan) else [])
    if F == 'UNKNOWN':
        reasons['F'] = [
            reason for reason, applies in (
                ('INCOMPLETE_OBSERVATIONS', incomplete), ('TRANSFER_INCOMPATIBLE', transfer),
                ('FIXED_FAILURE_NOT_CONFIRMED', not no_fixed_failure), ('FIXED_EVALUATION_INCOMPLETE', not fixed_complete),
                ('REPLAY_INCOMPLETE', method == 'C' and not replay_complete),
                ('REPLAY_RECHECK_INCOMPLETE', method == 'C' and replay_complete and not replay_rechecks_complete),
            ) if applies
        ]
    if F_all == 'UNKNOWN':
        reasons['F_all'] = reasons.get('F', []) + (
            ['BUGGY_FINDINGS_WITHOUT_FIXED_PASS'] if len(passed) != len(findings) else [])
    for metric, revisions in {'D': {'buggy', 'fixed'}, 'F': {'fixed'}, 'F_all': {'fixed'}}.items():
        if metric in reasons and ambiguous_exception & revisions:
            reasons[metric].append('UNEXPECTED_EXCEPTION_UNVERIFIED')
    if reason_sources is not None:
        if unresolved:
            reason_sources['UNRESOLVED_BUGGY_FINDINGS'] = finding_indices[unresolved[0]]
        if len(passed) != len(findings):
            reason_sources['BUGGY_FINDINGS_WITHOUT_FIXED_PASS'] = next(
                finding_indices[identity] for identity in findings if identity not in passed)
        unconfirmed_sources = [index for (phase, identity), index in fixed_failure_indices.items()
                               if not reproduced('fixed', phase, identity)]
        if unconfirmed_sources:
            reason_sources['FIXED_FAILURE_NOT_CONFIRMED'] = min(unconfirmed_sources)
    coverage = None
    if method == 'C':
        completed = [identity for identity in selected if replay.get(identity) in SUBSTANTIVE]
        coverage = {
            'saved': len(findings), 'selected': len(selected) if valid_plan else None,
            'completed': len(completed) if valid_plan else None, 'omitted': len(omitted) if valid_plan else None,
            'finding_properties': len({case['id'] for case in findings.values()}),
            'replay_properties': len({findings[identity]['id'] for identity in completed}),
            'exploration_properties': sum(row.get('PASS', 0) + row.get('FAIL', 0) > 0
                                          for row in fixed.get('properties', {}).values()),
            'exploration_checks': fixed.get('completed_checks', 0),
        }
    return {'metrics': {'D': D, 'F': F, 'F_all': F_all}, 'unknown_reasons': reasons,
            'termination_reason': ('OBSERVATION_DELIVERY_ERROR' if incomplete else
                                   'TRANSFER_INCOMPATIBLE' if transfer else termination_reason),
            'budget_exhausted': bool(exhausted), 'replay_completed': replay_complete,
            'replay_rechecks_completed': replay_rechecks_complete,
            'exploration_completed': fixed_complete if method == 'C' else None,
            'execution_completed': clean_evidence and ended(buggy) and fixed_complete
                                   and (method == 'A' or bool(replay_rechecks_complete)),
            'replay_coverage': coverage}
