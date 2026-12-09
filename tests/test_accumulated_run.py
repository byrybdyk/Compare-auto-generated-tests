import unittest

from app.versioned_run import run_versioned
from app.run_queue import preserved_metrics
from app.technical_execution import EARLY_RECHECK_V1


class AccumulatedRunTests(unittest.TestCase):
    def test_limited_replay_freezes_prioritized_unique_plan_before_fixed(self):
        forward = {'args': [], 'kwargs': {'x': 1, 'y': 2}}
        reverse = {'args': [], 'kwargs': {'y': 2, 'x': 1}}
        cases = [{'id': prop, 'input': wire, 'counterexample_id': str(index)}
                 for index, (prop, wire) in enumerate([('a', forward), ('b', forward), ('a', reverse), ('a', reverse)])]
        for fixed_findings, expected_f in (([], 'UNKNOWN'), ([cases[0]], 1)):
            with self.subTest(expected_f=expected_f):
                events, fixed_calls = [], []

                def execute(revision, code, digest, budget, phase, selection):
                    if phase == 'search':
                        return {'status': 'TIMEOUT', 'duration': budget, 'completed_checks': 4,
                                'candidates': cases, 'early_rechecks': [
                                    {'counterexample_id': '2', 'result': {'status': 'FAIL', 'completed_checks': 1}}]}
                    self.assertTrue(any(event['stage'] == 'replay_plan' for event in events))
                    self.assertEqual((revision, code), ('fixed', 'immutable'))
                    fixed_calls.append((phase, selection, budget))
                    if phase == 'explore':
                        return {'status': 'FAIL' if fixed_findings else 'PASS', 'duration': 1,
                                'completed_checks': 1, 'candidates': fixed_findings}
                    return {'status': 'FAIL' if phase == 'explore_recheck' else 'PASS',
                            'duration': 1, 'completed_checks': 1}

                run_versioned('C', {}, 120, lambda *_: ('immutable', 20), execute, events.append,
                              protocol='generation-4', execution_order=EARLY_RECHECK_V1, replay_limit=1)
                plan = next(event for event in events if event['stage'] == 'replay_plan')
                self.assertEqual([case['counterexample_id'] for case in plan['selected']], ['2', '1'])
                self.assertEqual((plan['unique_findings'], plan['omitted']), (3, 1))
                self.assertEqual([phase for phase, _, _ in fixed_calls[:3]], ['replay', 'replay', 'explore'])
                self.assertEqual(fixed_calls[0][2], 100)
                self.assertLessEqual(fixed_calls[2][2], 98)
                self.assertEqual(events[-1]['buggy']['candidates'], cases)
                self.assertEqual(events[-1]['metrics'], {'D': 1, 'F': expected_f})

    def test_replay_limit_requires_the_technical_execution_order(self):
        for order, limit in ((None, 1), (EARLY_RECHECK_V1, True), (EARLY_RECHECK_V1, 2)):
            with self.subTest(order=order, limit=limit), self.assertRaisesRegex(ValueError, 'Replay limit'):
                run_versioned('C', {}, 120, None, None, None, protocol='generation-4',
                              execution_order=order, replay_limit=limit)

    def test_early_confirmation_prioritizes_replay_even_after_search_deadline(self):
        cases = [{'id': identifier, 'input': {'args': [value], 'kwargs': {}},
                  'counterexample_id': str(value)}
                 for identifier, value in [('first', 1), ('second', 2), ('first', 3)]]
        calls, events = [], []

        def execute(revision, code, digest, budget, phase, selection):
            calls.append((phase, selection))
            if phase == 'search':
                return {'status': 'TIMEOUT', 'duration': budget, 'completed_checks': 3, 'candidates': cases,
                        'early_rechecks': [
                            {'counterexample_id': case['counterexample_id'],
                             'result': {'status': status, 'completed_checks': 1}}
                            for case, status in zip(cases, ('PASS', 'FAIL'))
                        ]}
            self.assertIn(phase, {'replay', 'explore'})
            return {'status': 'PASS', 'duration': 1, 'completed_checks': 1}

        run_versioned('C', {}, 120, lambda *_: ('immutable', 20), execute, events.append,
                      protocol='generation-4', execution_order=EARLY_RECHECK_V1)

        self.assertEqual([case['input']['args'][0] for phase, case in calls if phase == 'replay'], [2, 1, 3])
        self.assertEqual([event['reproduction'] for event in events if event['stage'] == 'recheck'],
                         ['UNSTABLE', 'REPRODUCED', 'NOT_RECHECKED'])
        self.assertEqual(events[-1]['metrics'], {'D': 1, 'F': 0})

    def test_search_uses_all_budget_but_fixed_receives_all_findings(self):
        cases = [{'id': 'property', 'input': {'args': [value], 'kwargs': {}},
                  'counterexample_id': str(value)} for value in (1, 2, 3)]
        calls, events = [], []

        def execute(revision, code, digest, budget, phase, selection):
            calls.append((revision, phase, selection))
            if phase == 'search':
                events.extend({'stage': 'counterexample', **case} for case in cases)
                return {'status': 'TIMEOUT', 'duration': budget, 'completed_checks': 3, 'candidates': cases}
            return {'status': 'PASS', 'duration': 1, 'completed_checks': 1}

        run_versioned('C', {}, 120, lambda context, time: ('immutable', 20), execute,
                      events.append, protocol='generation-4')
        self.assertEqual([event['counterexample_id'] for event in events if event['stage'] == 'counterexample'],
                         ['1', '2', '3'])
        self.assertEqual([event['reproduction'] for event in events if event['stage'] == 'recheck'],
                         ['NOT_RECHECKED'] * 3)
        self.assertEqual([item['input'] for _, phase, item in calls if phase == 'replay'],
                         [case['input'] for case in cases])
        self.assertEqual(events[-1]['metrics'], {'D': 'UNKNOWN', 'F': 0})

    def run_c(self, replay):
        case = {'id': 'property', 'input': {'args': [{'$tuple': [1]}], 'kwargs': {}},
                'counterexample_id': 'finding'}
        calls, events = [], []

        def execute(revision, code, digest, budget, phase, selection):
            calls.append((revision, phase, code, budget, selection))
            if phase == 'search':
                return {'status': 'FAIL', 'duration': 1, 'completed_checks': 4,
                        'candidates': [case] if replay is not None else []}
            status = {'recheck': 'FAIL', 'replay': replay, 'explore': 'PASS'}[phase]
            return {'status': status, 'duration': 1, 'completed_checks': int(status in {'PASS', 'FAIL'})}

        run_versioned('C', {}, 120, lambda context, time: ('immutable', 20), execute,
                      events.append, protocol='generation-4')
        return calls, events[-1]

    def test_incomplete_replay_prevents_exploration(self):
        calls, terminal = self.run_c('TIMEOUT')
        self.assertEqual([call[:2] for call in calls],
                         [('buggy', 'search'), ('buggy', 'recheck'), ('fixed', 'replay')])
        self.assertEqual(terminal['metrics']['F'], 'UNKNOWN')
        self.assertEqual(terminal['classification_version'], 'execution-4')

    def test_replay_precedes_exploration_and_preserves_wire_value(self):
        calls, terminal = self.run_c('PASS')
        self.assertEqual([call[1] for call in calls], ['search', 'recheck', 'replay', 'explore'])
        self.assertEqual(calls[1][4], calls[2][4])
        self.assertTrue(all(call[2] == 'immutable' for call in calls))
        self.assertEqual([calls[i][3] for i in (0, 2)], [100, 100])
        self.assertEqual(terminal['metrics'], {'D': 1, 'F': 0})

    def test_empty_replay_leaves_the_fixed_budget_to_exploration(self):
        calls, terminal = self.run_c(None)
        self.assertEqual([call[1] for call in calls], ['search', 'explore'])
        self.assertEqual(calls[1][3], 100)
        self.assertTrue(terminal['replay_completed'])

    def test_partial_event_recovery_requires_confirmed_recheck(self):
        classified = {'stage': 'queued', 'settings': {'provenance': {'protocol_version': 'generation-4'}}}
        wire = {'args': [{'$tuple': [1]}], 'kwargs': {}}
        confirmation = {'stage': 'recheck', 'revision': 'buggy', 'reproduction': 'REPRODUCED',
                        'case_id': 'case', 'input': wire, 'artifact_sha256': 'digest'}
        replay = {'stage': 'check_result', 'revision': 'fixed', 'phase': 'replay',
                  'artifact_sha256': 'digest', 'result': {'id': 'case', 'input': wire, 'status': 'PASS'}}
        unreproduced = {**confirmation, 'revision': 'fixed', 'reproduction': 'NOT_RECHECKED'}
        self.assertEqual(preserved_metrics([classified, confirmation, replay, unreproduced]),
                         {'D': 1, 'F': 'UNKNOWN'})
