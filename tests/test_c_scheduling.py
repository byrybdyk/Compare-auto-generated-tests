import unittest

from app.protocol_v2 import ACCUMULATED_PROTOCOL
from app.technical_execution import SCIENTIFIC_V1
from app.versioned_run import Evaluation


class CSchedulingTests(unittest.TestCase):
    def run_schedule(self, *, early, budget=20, reserve=None):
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
                                exploration_start_seconds=reserve)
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
