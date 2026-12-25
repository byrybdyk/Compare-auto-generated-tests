import unittest

from app.run_queue import preserved_metrics
from app.scientific_metrics import scientific_outcomes
from app.technical_execution import SCIENTIFIC_V1
from app.versioned_run import run_versioned


def case(value, name='p'):
    return {'id': name, 'input': {'args': [value], 'kwargs': {}}}


class Evidence:
    def __init__(self, method):
        self.method = method
        self.events = [
            {'stage': 'scientific_profile', 'version': SCIENTIFIC_V1, 'method': method},
            {'stage': 'generation', 'budget': 120},
            {'stage': 'artifact_saved', 'artifact_sha256': 'fixture', 'generation_seconds': 5},
        ]

    def add(self, stage, **fields):
        self.events.append(dict(stage=stage, artifact_sha256='fixture', **fields))

    def phase(self, revision, phase, status='PASS', *, selection=None, checks=1):
        self.add('phase_result', revision=revision, phase=phase, selection=selection,
                 result=dict(status=status, complete=status in {'PASS', 'FAIL'}, completed_checks=checks))

    def finding(self, revision, phase, item, repeat='FAIL'):
        ident = str(len(self.events))
        self.add('finding', revision=revision, phase=phase, counterexample_id=ident, **item)
        if repeat:
            self.add('early_recheck', revision=revision, phase=phase, counterexample_id=ident,
                     result={'status': repeat, 'completed_checks': 1})

    def check(self, phase, item, status):
        self.add('check_result', revision='fixed', phase=phase, result={**item, 'status': status})

    def plan(self, selected, omitted):
        self.add('replay_plan', version=SCIENTIFIC_V1, limit_per_property=5,
                 selected=selected, omitted_findings=omitted, omitted=len(omitted),
                 unique_findings=len(selected) + len(omitted))

    def outcomes(self):
        return preserved_metrics(self.events)


class ScientificMetrics(unittest.TestCase):
    def test_strict_a_detection_and_fixed_failure_are_independent(self):
        ev = Evidence('A')
        ev.finding('buggy', 'evaluate', case(1))
        ev.phase('buggy', 'evaluate', 'FAIL')
        ev.check('evaluate', case(1), 'PASS')
        ev.finding('fixed', 'evaluate', case(2))
        ev.phase('fixed', 'evaluate', 'TIMEOUT')
        self.assertEqual(ev.outcomes(), {'D': 1, 'F': 1, 'F_all': 1})

    def test_unstable_buggy_is_not_detection(self):
        ev = Evidence('A')
        ev.finding('buggy', 'evaluate', case(1), 'PASS')
        ev.phase('buggy', 'evaluate', 'FAIL')
        ev.check('evaluate', case(1), 'PASS')
        ev.phase('fixed', 'evaluate')
        self.assertEqual(ev.outcomes(), {'D': 'UNKNOWN', 'F': 0, 'F_all': 0})

    def test_exploration_budget_boundary_can_complete_protocol_f(self):
        ev = Evidence('C')
        first = case(0)
        chosen = [case(i) for i in range(1, 6)]
        ev.finding('buggy', 'search', first, 'PASS')
        for item in chosen:
            ev.finding('buggy', 'search', item)
        ev.phase('buggy', 'search', 'FAIL')
        ev.plan(chosen, [first])
        for item in chosen:
            ev.phase('fixed', 'replay', selection=item)
        ev.phase('fixed', 'explore', 'TIMEOUT')
        self.assertEqual(ev.outcomes(), {'D': 1, 'F': 0, 'F_all': 'UNKNOWN'})
        ev.check('explore', first, 'PASS')
        self.assertEqual(ev.outcomes(), {'D': 1, 'F': 0, 'F_all': 0})

    def test_replay_budget_boundary_preserves_detection(self):
        ev = Evidence('C')
        items = [case(1), case(2)]
        for item in items:
            ev.finding('buggy', 'search', item)
        ev.phase('buggy', 'search', 'TIMEOUT')
        ev.plan(items, [])
        ev.phase('fixed', 'replay', selection=items[0])
        ev.phase('fixed', 'replay', 'TIMEOUT', selection=items[1], checks=0)
        self.assertEqual(ev.outcomes(), {'D': 1, 'F': 'UNKNOWN', 'F_all': 'UNKNOWN'})

    def test_selected_fixed_failure_requires_recheck(self):
        ev = Evidence('C')
        item = case(1)
        ev.finding('buggy', 'search', item)
        ev.phase('buggy', 'search', 'FAIL')
        ev.plan([item], [])
        ev.phase('fixed', 'replay', 'FAIL', selection=item)
        self.assertEqual(ev.outcomes(), {'D': 'UNKNOWN', 'F': 'UNKNOWN', 'F_all': 'UNKNOWN'})
        ev.phase('fixed', 'replay', 'FAIL', selection=item)
        ev.phase('fixed', 'explore')
        self.assertEqual(ev.outcomes(), {'D': 0, 'F': 1, 'F_all': 1})

    def test_no_examples_and_incomplete_delivery_do_not_establish_zero_f(self):
        ev = Evidence('C')
        ev.phase('buggy', 'search')
        ev.plan([], [])
        ev.phase('fixed', 'explore', 'TIMEOUT', checks=0)
        self.assertEqual(ev.outcomes(), {'D': 0, 'F': 'UNKNOWN', 'F_all': 'UNKNOWN'})
        ev.add('phase_started', revision='fixed', phase='explore', delivery_id='lost')
        self.assertEqual(ev.outcomes(), dict.fromkeys(('D', 'F', 'F_all'), 'UNKNOWN'))

    def test_a_ambiguous_exception_does_not_count_as_fixed_failure(self):
        ev = Evidence('A')
        ev.phase('buggy', 'evaluate')
        ev.check('evaluate', case(0), 'UNEXPECTED_EXCEPTION_UNVERIFIED')
        ev.phase('fixed', 'evaluate', 'UNEXPECTED_EXCEPTION_UNVERIFIED', checks=0)
        result = scientific_outcomes(ev.events, 'A', incomplete=False)
        self.assertEqual(result['metrics'], dict.fromkeys(('D', 'F', 'F_all'), 'UNKNOWN'))
        self.assertIn('UNEXPECTED_EXCEPTION_UNVERIFIED', result['unknown_reasons']['F'])

    def test_generation_failure_remains_in_d_denominator(self):
        ev = Evidence('A')
        ev.add('generation_stopped', reason='INVALID_RESULT')
        self.assertEqual(ev.outcomes(), {'D': 0, 'F': 'UNKNOWN', 'F_all': 'UNKNOWN'})

    def test_artifact_error_does_not_hide_unverified_exception(self):
        ev = Evidence('A')
        ev.add('phase_result', revision='buggy', phase='evaluate',
               result={'status': 'ARTIFACT_CONTRACT', 'completed_checks': 0,
                       'counters': {'unexpected_exception_unverified': 1}})
        ev.phase('fixed', 'evaluate')
        result = scientific_outcomes(ev.events, 'A', incomplete=False)
        self.assertEqual(result['metrics'], {'D': 'UNKNOWN', 'F': 0, 'F_all': 0})
        self.assertIn('UNEXPECTED_EXCEPTION_UNVERIFIED', result['unknown_reasons']['D'])

    def test_interrupted_mandatory_recheck_blocks_exploration(self):
        events, calls = [], []
        finding = {**case(1), 'counterexample_id': 'first'}

        def execute(revision, code, digest, budget, phase, selection):
            calls.append((revision, phase))
            if phase == 'search':
                return {'status': 'FAIL', 'duration': 0.1, 'completed_checks': 1, 'candidates': [finding],
                        'early_rechecks': [{'counterexample_id': 'first',
                                            'result': {'status': 'FAIL', 'completed_checks': 1}}]}
            if calls.count(('fixed', 'replay')) == 1:
                return {'status': 'FAIL', 'duration': 0.1, 'completed_checks': 1}
            return {'status': 'TIMEOUT', 'duration': budget, 'completed_checks': 0,
                    'stop_reason': 'BUDGET_EXHAUSTED'}

        run_versioned('C', None, 120, lambda *_: ('code', 119), execute, events.append,
                      protocol='generation-4', execution_order=SCIENTIFIC_V1, summarize_evidence=lambda: {})
        self.assertEqual(calls, [('buggy', 'search'), ('fixed', 'replay'), ('fixed', 'replay')])
        self.assertEqual(events[-1]['exploration']['stop_reason'], 'REPLAY_INCOMPLETE')
