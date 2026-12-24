import unittest
from collections import Counter
from unittest.mock import patch

from app.argument_wire import encode_call
from app.protocol_v2 import ACCUMULATED_PROTOCOL
from app.technical_execution import SCIENTIFIC_V1
from app.versioned_run import Evaluation
from runner import evaluator_v2


class CSchedulingTests(unittest.TestCase):
    def test_search_retries_and_resumes_each_property_independently(self):
        try:
            from hypothesis import strategies as st
        except ImportError:
            self.skipTest('Hypothesis requires the test environment')

        calls = Counter()

        def evaluate(check, *_args, **_kwargs):
            calls[check['id']] += 1
            return 'FAIL'

        def strategy():
            return st.integers().map(lambda value: {'args': [value], 'kwargs': {}})

        checks = [{'id': identifier, 'strategy': 'strategy'} for identifier in ('first', 'second')]
        configuration = {'seed': 123, 'phase': 'search', 'early_recheck': True, 'recheck_per_property': True}
        with patch.object(evaluator_v2, 'PROPERTY_EXAMPLES', 4), patch.object(evaluator_v2, 'emit'), \
                patch.object(evaluator_v2, 'encode_call', encode_call, create=True), \
                patch.object(evaluator_v2, 'evaluate', side_effect=evaluate), \
                patch.object(evaluator_v2.sys.stdin, 'readline', side_effect=['0\n', '1\n', '1\n']) as replies:
            evaluator_v2.accumulated_search(checks, {'strategy': strategy}, None, None, configuration,
                                            chunk_sizes=(2,))
        self.assertEqual(replies.call_count, 3)
        self.assertEqual(calls, {'first': 4, 'second': 4})

    def run_schedule(self, *, early, budget=20, reserve=None, reserve_during_replay=False):
        cases = [
            {'id': prop, 'counterexample_id': str(index), 'input': {'args': [index], 'kwargs': {}}}
            for index, prop in enumerate(('first', 'first', 'second', 'second'))
        ]
        calls, events = [], []

        def execute(revision, _code, _digest, _budget, phase, case):
            calls.append((revision, phase, case['input']['args'][0] if case else None))
            if phase == 'search':
                return {'status': 'FAIL', 'duration': 1, 'completed_checks': 4, 'candidates': cases}
            if phase == 'explore':
                return {'status': 'PASS', 'duration': 1, 'completed_checks': 1, 'complete': True}
            status = 'PASS' if revision == 'fixed' and case['input']['args'] == [3] else 'FAIL'
            return {'status': status, 'duration': 1, 'completed_checks': 1}

        evaluation = Evaluation(budget, execute, events.append, '', ACCUMULATED_PROTOCOL,
                                execution_order=SCIENTIFIC_V1, replay_limit=5, early_fixed_replay=early,
                                exploration_start_seconds=reserve, reserve_during_replay=reserve_during_replay)
        evaluation.run_c()
        return [index for revision, phase, index in calls if revision == 'fixed' and phase == 'replay'], events

    def test_fixed_rechecks_first_failure_per_property_without_reordering_plan(self):
        baseline, baseline_events = self.run_schedule(early=False)
        inline, inline_events = self.run_schedule(early=True)
        self.assertEqual(baseline, [0, 1, 2, 3, 0, 1, 2])
        self.assertEqual(inline, [0, 0, 1, 2, 2, 3, 1])
        self.assertEqual(next(event for event in baseline_events if event['stage'] == 'replay_plan'),
                         next(event for event in inline_events if event['stage'] == 'replay_plan'))

    def test_reserve_defers_late_recheck_to_run_exploration(self):
        fixed, events = self.run_schedule(early=True, budget=7, reserve=1.5)
        self.assertEqual(fixed, [0, 0, 1, 2, 2, 3])
        self.assertTrue(any(event['stage'] == 'recheck_deferred' for event in events))
        self.assertFalse(any(event['stage'] == 'phase_skipped' and event['phase'] == 'explore'
                             for event in events))

    def test_replay_reserve_keeps_the_unexecuted_suffix_in_the_plan(self):
        fixed, events = self.run_schedule(early=True, budget=6, reserve=1.5, reserve_during_replay=True)
        self.assertEqual(fixed, [0, 0, 1, 2, 2])
        plan = next(event for event in events if event['stage'] == 'replay_plan')
        self.assertEqual([case['counterexample_id'] for case in plan['selected']], ['0', '1', '2', '3'])
        replay_skip = next(event for event in events if event['stage'] == 'phase_skipped')
        self.assertEqual(replay_skip['selection']['input']['args'], [3])
        self.assertEqual(replay_skip['result']['stop_reason'], 'EXPLORATION_RESERVE')

    def test_phase_preserves_reserve_when_admission_runs_out_of_time(self):
        events = []

        def unexpected_execution(*_args):
            self.fail('Strict call would consume the Exploration reserve')

        evaluation = Evaluation(1, unexpected_execution, events.append, '', ACCUMULATED_PROTOCOL,
                                execution_order=SCIENTIFIC_V1)
        result = evaluation.phase('fixed', 'replay', {'id': 'first'}, reserve=1)
        self.assertEqual(result['stop_reason'], 'EXPLORATION_RESERVE')
        self.assertEqual(evaluation.budgets['fixed'], 1)
        self.assertEqual(events[0]['stage'], 'phase_skipped')
