"""Batch evaluation under the existing separate Buggy and Fixed budgets."""
from collections import Counter
from hashlib import sha256
from time import monotonic

from app.protocol_v2 import (ACCUMULATED_EXECUTION, ACCUMULATED_PROTOCOL, CLASSIFICATION_VERSION,
                             TYPED_EXECUTION, TYPED_PROTOCOL, canonical)
from app.technical_execution import EARLY_RECHECK_V1, LIMITED_REPLAY_V1, REPLAY_LIMITS, replay_input_key
from app.technical_execution import SCIENTIFIC_ORDERS, SCIENTIFIC_REPLAY_LIMIT, SCIENTIFIC_V1, SCIENTIFIC_V2

DEFINITE_MODEL_FAILURES = {'ARTIFACT_CONTRACT', 'ARGUMENT_INCOMPATIBLE'}
SUBSTANTIVE = {'PASS', 'FAIL'}
STOPPED = {'TIMEOUT', 'INFRASTRUCTURE_ERROR', 'CANCELLED', 'EXECUTION_EXCEPTION'}
CLASSIFICATIONS = {TYPED_PROTOCOL: TYPED_EXECUTION, ACCUMULATED_PROTOCOL: ACCUMULATED_EXECUTION}


def input_key(case):
    return canonical({'id': case['id'], 'input': case['input']})


def selection(case):
    return {'id': case['id'], 'input': case['input']}


def check_status(result):
    if result.get('completed_checks', 0) > 0 and result['status'] in SUBSTANTIVE:
        return result['status']
    return None


class Evaluation:
    def __init__(self, budget, execute, publish, code, protocol=None, *, execution_order=None, replay_limit=None,
                 early_fixed_replay=False, exploration_start_seconds=None, reserve_during_replay=False):
        self.budgets = {'buggy': budget, 'fixed': budget}
        self.deadlines = {}
        self.execute = execute
        self.publish = publish
        self.accumulated = protocol == ACCUMULATED_PROTOCOL
        self.typed = protocol in CLASSIFICATIONS
        self.classification = CLASSIFICATIONS.get(protocol, CLASSIFICATION_VERSION)
        self.code = code
        self.digest = sha256(code.encode()).hexdigest()
        self.outcomes = {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
        self.transfer_failures = False
        self.fixed_replay_recheck_interrupted = False
        self.observation_delivery_incomplete = False
        self.execution_order = execution_order
        self.replay_limit = replay_limit
        self.early_fixed_replay = early_fixed_replay
        self.exploration_start_seconds = exploration_start_seconds
        self.reserve_during_replay = reserve_during_replay
        self.fixed_replay_cost = 0
        self.scientific = execution_order in SCIENTIFIC_ORDERS
        self.reproductions = {}
        if self.scientific:
            self.classification = execution_order

    def phase(self, revision, phase, case=None, *, reserve=0, recheck_mode=None):
        start = monotonic()
        left = self.budgets[revision]
        if self.accumulated:
            if revision in self.deadlines:
                left = min(left, self.deadlines[revision] - start)
            else:
                self.deadlines[revision] = start + left
        if left <= reserve:
            self.budgets[revision] = max(0, left)
            reason = 'BUDGET_EXHAUSTED' if left <= 0 else 'EXPLORATION_RESERVE'
            result = {'status': 'NOT_RUN', 'stop_reason': reason, 'completed_checks': 0}
            if self.scientific:
                self.publish({'stage': 'phase_skipped', 'revision': revision, 'phase': phase, 'selection': case,
                              'artifact_sha256': self.digest, 'result': result,
                              **({'recheck_mode': recheck_mode} if recheck_mode else {})})
            return result
        if recheck_mode:
            case = {**case, 'recheck_mode': recheck_mode}
        result = self.execute(revision, self.code, self.digest, left - reserve, phase, case)
        if self.accumulated and result.get('observation_delivery_incomplete'):
            self.observation_delivery_incomplete = True
            result = {**result, 'status': 'INFRASTRUCTURE_ERROR', 'complete': False, 'case_results': []}
        used = result.get('duration')
        if self.accumulated:
            used = max(monotonic() - start, used or 0)
        self.budgets[revision] = max(0, left - (used if isinstance(used, (int, float)) else monotonic() - start))
        if self.exploration_start_seconds is not None and phase == 'replay' and check_status(result):
            self.fixed_replay_cost = max(self.fixed_replay_cost, used)
        return result

    def checkpoint(self):
        if self.scientific:
            return
        self.publish({'stage': 'outcome_checkpoint', 'classification_version': self.classification,
                      'outcomes': dict(self.outcomes)})

    def confirmed(self, revision, case, phase='recheck', *, observed=None, early=False):
        source = 'early' if early or observed is not None and phase != 'replay' else 'late'
        if observed is None and self.budgets[revision] <= 0:
            source = 'not_started'
            status = 'NOT_RECHECKED'
            interrupted = True
        else:
            result = observed if observed is not None else self.phase(
                revision, phase, selection(case), recheck_mode=source if self.scientific else None)
            interrupted = (result['status'] in {'TIMEOUT', 'CANCELLED', 'INFRASTRUCTURE_ERROR', 'NOT_RUN'}
                           or self.scientific and check_status(result) is None)
            status = ('REPRODUCED' if check_status(result) == 'FAIL' else
                      'NOT_RECHECKED' if (interrupted if self.accumulated else result['status'] == 'TIMEOUT')
                      else 'UNSTABLE')
        if self.accumulated and revision == 'fixed' and phase == 'replay':
            self.fixed_replay_recheck_interrupted |= interrupted
        if self.scientific:
            self.reproductions[revision, replay_input_key(case['id'], case['input'])] = status
        self.publish({'stage': 'recheck', 'revision': revision, 'phase': phase, 'case_id': case['id'],
                      'input': case['input'], 'arguments': case['input']['args'],
                      'artifact_sha256': self.digest, 'reproduction': status,
                      **({'source': source} if self.scientific else {}),
                      **({'counterexample_id': case['counterexample_id']} if 'counterexample_id' in case else {})})
        return status == 'REPRODUCED' if self.accumulated else status != 'UNSTABLE'

    def confirmations(self, revision, source, phase):
        early = {}
        if self.scientific or self.execution_order == EARLY_RECHECK_V1:
            early = {item['counterexample_id']: item['result'] for item in source.get('early_rechecks', [])}
        for case in source.get('candidates', []):
            yield case, self.confirmed(revision, case, phase, observed=early.get(case.get('counterexample_id')))

    def tag_transfer(self, result, case):
        if result['status'] in {'ARGUMENT_INCOMPATIBLE', 'TARGET_INTERFACE_MISSING'}:
            self.transfer_failures = True
            self.publish({'stage': 'transfer_incompatible', 'case_id': case['id'], 'input': case['input'],
                          'reason': result['status'], 'artifact_sha256': self.digest})

    def run_a(self):
        buggy = self.phase('buggy', 'evaluate')
        buggy_cases = {input_key(case): case for case in buggy.get('case_results', [])
                       if case.get('status') in SUBSTANTIVE and 'input' in case}
        candidates = [case for case in buggy_cases.values() if case['status'] == 'FAIL']
        reliable = set()
        if self.scientific:
            for case, reproduced in self.confirmations('buggy', buggy, 'recheck'):
                if reproduced:
                    reliable.add(input_key(case))
        for case in [] if self.scientific else candidates:
            self.publish({'stage': 'finding', 'revision': 'buggy', 'case_id': case['id'],
                          'input': case['input'], 'artifact_sha256': self.digest})
            if self.confirmed('buggy', case):
                reliable.add(input_key(case))
        fixed = self.phase('fixed', 'evaluate')
        fixed_cases = {input_key(case): case for case in fixed.get('case_results', []) if 'input' in case}
        if buggy_cases and fixed['status'] == 'TARGET_INTERFACE_MISSING':
            self.tag_transfer(fixed, {'id': None, 'input': None})
        pending = False
        for case in candidates:
            key = input_key(case)
            outcome = fixed_cases.get(key, {})
            if key in reliable and outcome.get('status') == 'PASS':
                self.outcomes['D'] = 1
                self.checkpoint()
            elif key not in reliable or outcome.get('status') not in SUBSTANTIVE:
                pending = True
        uncertain_fixed = False
        if self.scientific:
            for _, reproduced in self.confirmations('fixed', fixed, 'recheck'):
                if reproduced:
                    self.outcomes['F'] = 1
                    self.checkpoint()
                else:
                    uncertain_fixed = True
        for key, case in fixed_cases.items():
            if key in buggy_cases:
                self.tag_transfer(case, case)
            if case['status'] == 'FAIL' and not self.scientific:
                self.publish({'stage': 'finding', 'revision': 'fixed', 'case_id': case['id'],
                              'input': case['input'], 'artifact_sha256': self.digest})
                if self.confirmed('fixed', case):
                    self.outcomes['F'] = 1
                    self.checkpoint()
                else:
                    uncertain_fixed = True
        if self.outcomes['D'] != 1 and not pending and not self.transfer_failures:
            model_failure = buggy['status'] in DEFINITE_MODEL_FAILURES and not buggy_cases
            observed = bool(buggy_cases) and buggy.get('complete') and fixed.get('complete')
            if model_failure or observed:
                self.outcomes['D'] = 0
        fixed_complete = bool(fixed.get('complete') and fixed.get('completed_checks', 0) > 0
                              and not uncertain_fixed and not self.transfer_failures)
        if self.outcomes['F'] != 1 and fixed_complete:
            self.outcomes['F'] = 0
        reason = ('TRANSFER_INCOMPATIBLE' if self.transfer_failures else
                  next((result['status'] for result in (buggy, fixed) if result['status'] not in SUBSTANTIVE), None))
        return {'buggy': buggy, 'fixed': fixed, 'execution_completed': fixed_complete, 'reason': reason}

    def plan_replay(self, confirmed):
        counts, selected, omitted, seen = Counter(), [], [], set()
        for case, reproduced in confirmed:
            key = replay_input_key(case['id'], case['input'])
            if key in seen:
                continue
            seen.add(key)
            if counts[case['id']] < self.replay_limit:
                selected.append((case, reproduced))
                counts[case['id']] += 1
            else:
                omitted.append(case)
        plan = {'stage': 'replay_plan', 'version': self.execution_order if self.scientific else LIMITED_REPLAY_V1,
                'limit_per_property': self.replay_limit,
                'artifact_sha256': self.digest, 'unique_findings': len(seen),
                'omitted': len(seen) - len(selected),
                'selected': [{'counterexample_id': case['counterexample_id'], **selection(case)}
                             for case, _ in selected]}
        if self.scientific:
            def describe(case):
                return {**case, 'reproduction': self.reproductions['buggy', replay_input_key(case['id'], case['input'])]}

            plan.update(selected=[describe(case) for case, _ in selected],
                        omitted_findings=[describe(case) for case in omitted])
        self.publish(plan)
        return selected, plan

    def fixed_recheck(self, case, deferred, *, early=False):
        reserve = self.exploration_start_seconds
        if reserve is None:
            return self.confirmed('fixed', case, 'replay', early=early)
        # Strict calls have the same isolation and launch path as Replay.
        left = min(self.budgets['fixed'], self.deadlines['fixed'] - monotonic())
        if left <= reserve + self.fixed_replay_cost:
            deferred.append(case)
            self.publish({'stage': 'recheck_deferred', 'revision': 'fixed', 'phase': 'replay',
                          'selection': selection(case), 'artifact_sha256': self.digest,
                          'remaining_seconds': left, 'exploration_start_seconds': reserve,
                          'strict_call_seconds': self.fixed_replay_cost})
            return False
        observed = self.phase('fixed', 'replay', selection(case), reserve=reserve,
                              recheck_mode=('early' if early else 'late') if self.scientific else None)
        return self.confirmed('fixed', case, 'replay', observed=observed)

    def fixed_replay(self, case, reserved_stop):
        if not self.reserve_during_replay:
            return self.phase('fixed', 'replay', selection(case)), False
        reserve = self.exploration_start_seconds
        left = self.budgets['fixed']
        if 'fixed' in self.deadlines:
            left = min(left, self.deadlines['fixed'] - monotonic())
        if reserved_stop or left <= reserve + self.fixed_replay_cost:
            result = {'status': 'NOT_RUN', 'stop_reason': 'EXPLORATION_RESERVE', 'completed_checks': 0}
            self.publish({'stage': 'phase_skipped', 'revision': 'fixed', 'phase': 'replay',
                          'artifact_sha256': self.digest, 'selection': selection(case), 'result': result})
            return result, True
        result = self.phase('fixed', 'replay', selection(case), reserve=reserve)
        reason = result.get('stop_reason')
        return result, reason == 'EXPLORATION_RESERVE' or (
            result['status'] == 'TIMEOUT' and reason == 'BUDGET_EXHAUSTED'
        )

    def run_c(self):
        buggy = self.phase('buggy', 'search')
        candidates = buggy.get('candidates', [])
        replays = []
        pending = False
        fixed_replays_complete = True
        replay_interrupted = False
        reserved_stop = False
        buggy_confirmations = list(self.confirmations('buggy', buggy, 'recheck')) if self.typed else [
            (case, None) for case in candidates
        ]
        if self.scientific or self.execution_order == EARLY_RECHECK_V1:
            buggy_confirmations.sort(key=lambda item: not item[1])
        plan = None
        if self.replay_limit is not None:
            buggy_confirmations, plan = self.plan_replay(buggy_confirmations)
            pending = bool(plan['omitted'])
        fixed_failures = []
        early_fixed_properties = set()
        deferred_rechecks = []

        for case, confirmation in buggy_confirmations:
            reliable = confirmation if self.typed else self.confirmed('buggy', case)
            replay, reserved_stop = self.fixed_replay(case, reserved_stop)
            if not reserved_stop:
                replay_interrupted |= replay['status'] in {'TIMEOUT', 'CANCELLED', 'INFRASTRUCTURE_ERROR', 'NOT_RUN'}
                if self.scientific:
                    replay_interrupted |= check_status(replay) is None
            self.tag_transfer(replay, case)
            outcome = check_status(replay)
            fixed_failure = outcome == 'FAIL' and not self.typed and self.confirmed('fixed', case, 'replay')
            if outcome == 'FAIL' and self.typed:
                if self.early_fixed_replay and case['id'] not in early_fixed_properties:
                    fixed_failure = self.fixed_recheck(case, deferred_rechecks, early=True)
                    if fixed_failure or self.execution_order != SCIENTIFIC_V2:
                        early_fixed_properties.add(case['id'])
                    pending |= not fixed_failure
                    fixed_replays_complete &= fixed_failure
                else:
                    fixed_failures.append(case)
            if reliable and outcome == 'PASS':
                self.outcomes['D'] = 1
            pending |= not reliable or not outcome or (outcome == 'FAIL' and not self.typed and not fixed_failure)
            fixed_replays_complete &= bool(outcome) and (outcome != 'FAIL' or self.typed or fixed_failure)
            if fixed_failure:
                self.outcomes['F'] = 1
            self.checkpoint()
            replays.append({**case, 'result': replay})
        for case in fixed_failures:
            if self.fixed_recheck(case, deferred_rechecks):
                self.outcomes['F'] = 1
                self.checkpoint()
            else:
                pending = True
                fixed_replays_complete = False
        explore = ({'status': 'NOT_RUN', 'stop_reason': 'REPLAY_INCOMPLETE', 'completed_checks': 0}
                   if self.accumulated and (replay_interrupted or self.fixed_replay_recheck_interrupted)
                   else self.phase('fixed', 'explore'))
        if self.scientific and explore.get('stop_reason') == 'REPLAY_INCOMPLETE':
            self.publish({'stage': 'phase_skipped', 'revision': 'fixed', 'phase': 'explore',
                          'artifact_sha256': self.digest, 'result': explore})
        unstable = False
        for case, reproduced in self.confirmations('fixed', explore, 'explore_recheck'):
            if reproduced:
                self.outcomes['F'] = 1
                self.checkpoint()
            else:
                unstable = True
        for case in deferred_rechecks:
            if self.confirmed('fixed', case, 'replay'):
                self.outcomes['F'] = 1
        search_valid = (buggy['status'] in SUBSTANTIVE | {'TIMEOUT'} and buggy.get('completed_checks', 0) > 0)
        if self.accumulated:
            search_valid = search_valid and not buggy.get('counters', {}).get('technical_errors')
        detection_complete = search_valid and not pending
        exploration_complete = (explore['status'] in SUBSTANTIVE | {'TIMEOUT'}
                                and explore.get('completed_checks', 0) > 0 and not unstable)
        if self.accumulated:
            exploration_complete = exploration_complete and not explore.get('counters', {}).get('technical_errors')
        if self.outcomes['D'] != 1:
            if (not candidates and not buggy.get('completed_checks', 0)
                    and buggy['status'] in DEFINITE_MODEL_FAILURES) or detection_complete:
                self.outcomes['D'] = 0
        exhaustive = plan is None or not plan['omitted']
        if self.outcomes['F'] != 1 and exhaustive and search_valid and fixed_replays_complete and exploration_complete:
            self.outcomes['F'] = 0
        observed_results = [buggy, *(case['result'] for case in replays), explore] if self.typed else [buggy, explore]
        reason = ('TRANSFER_INCOMPATIBLE' if self.transfer_failures else
                  next((result['status'] for result in observed_results
                        if result['status'] not in SUBSTANTIVE | {'NOT_RUN'}), None))
        return {'buggy': buggy, 'replays': replays, 'exploration': explore, 'replay_completed': fixed_replays_complete,
                'exploration_completed': exploration_complete, 'reason': reason,
                **({'replay_plan': plan} if plan is not None else {})}


def run_versioned(method, context, budget, generate, execute, publish, *, protocol=None, execution_order=None,
                  replay_limit=None, summarize_evidence=None, early_fixed_replay=False,
                  exploration_start_seconds=None, reserve_during_replay=False):
    scientific = execution_order in SCIENTIFIC_ORDERS
    if early_fixed_replay or exploration_start_seconds is not None:
        if execution_order != SCIENTIFIC_V1 or method != 'C' or not early_fixed_replay or (
            exploration_start_seconds is not None and not 0 < exploration_start_seconds < budget
        ):
            raise ValueError('Experimental scheduling requires the generation-4 method C contract')
    if reserve_during_replay and exploration_start_seconds is None:
        raise ValueError('Replay reservation requires a measured Exploration startup cost')
    if scientific:
        if (protocol != ACCUMULATED_PROTOCOL or method not in {'A', 'C'} or budget != 120
                or replay_limit is not None or summarize_evidence is None):
            raise ValueError('Scientific generation-4 requires A/C and the approved 120-second budget')
        if execution_order == SCIENTIFIC_V2:
            if method != 'C':
                raise ValueError('Scientific generation-4 v2 requires method C')
            early_fixed_replay = True
        replay_limit = SCIENTIFIC_REPLAY_LIMIT if method == 'C' else None
        publish({'stage': 'scientific_profile', 'version': execution_order, 'method': method})
    if not scientific and execution_order is not None and (
        execution_order != EARLY_RECHECK_V1 or protocol != ACCUMULATED_PROTOCOL or method != 'C'
    ):
        raise ValueError('Unsupported technical execution order')
    if not scientific and replay_limit is not None and (execution_order != EARLY_RECHECK_V1 or type(replay_limit) is not int
                                     or replay_limit not in REPLAY_LIMITS):
        raise ValueError('Unsupported technical Replay limit')
    publish({'stage': 'generation', 'budget': budget})
    code, used = generate(context, budget)
    classification = execution_order if scientific else CLASSIFICATIONS.get(protocol, CLASSIFICATION_VERSION)
    if used >= budget:
        publish({'stage': 'completed', 'reason': 'BUDGET_EXHAUSTED',
                 'classification_version': classification, 'metrics': {'D': 0, 'F': 'UNKNOWN'},
                 **(summarize_evidence() if scientific else {})})
        return
    lifecycle = Evaluation(budget - used, execute, publish, code, protocol, execution_order=execution_order,
                           replay_limit=replay_limit, early_fixed_replay=early_fixed_replay,
                           exploration_start_seconds=exploration_start_seconds,
                           reserve_during_replay=reserve_during_replay)
    result = lifecycle.run_a() if method == 'A' else lifecycle.run_c()
    if lifecycle.observation_delivery_incomplete:
        lifecycle.outcomes = {key: 1 if value == 1 else 'UNKNOWN' for key, value in lifecycle.outcomes.items()}
        result['observation_delivery_incomplete'] = True
    lifecycle.checkpoint()
    publish({'stage': 'completed', 'artifact_sha256': lifecycle.digest,
             **({'execution_order': execution_order} if execution_order is not None else {}),
             'classification_version': classification, 'metrics': lifecycle.outcomes, **result,
             **(summarize_evidence() if scientific else {})})
