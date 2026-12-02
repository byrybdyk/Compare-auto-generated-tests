import unittest

from app.versioned_run import run_versioned


class AccumulatedRunTests(unittest.TestCase):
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
