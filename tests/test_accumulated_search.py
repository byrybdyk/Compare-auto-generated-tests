import json
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec('hypothesis'), 'Requires pinned evaluation image')
class AccumulatedSearchTests(unittest.TestCase):
    def run_search(self, phase):
        source = '''
from hypothesis import strategies as st

def broad():
    return st.integers().map(lambda n: {"args": [n], "kwargs": {}})

def rejects_negatives(value):
    return value >= 0

def finite():
    return st.sampled_from([1, 2]).map(lambda n: {"args": [n], "kwargs": {}})

def accepts_finite(value):
    return True

def broken():
    raise TypeError("fixture")
'''
        checks = [
            dict(id='broad', strategy='broad', oracle='rejects_negatives', preconditions=[]),
            dict(id='finite', strategy='finite', oracle='accepts_finite', preconditions=[]),
            dict(id='broken', strategy='broken', oracle='accepts_finite', preconditions=[]),
        ]
        manifest = dict(version='checks-4', checks=checks,
                        target=dict(module='builtins', name='abs', signature='(x)'))
        config = dict(phase=phase, selection=None, seed=17, manifest=manifest)
        program = json.dumps(config) + '\n' + source
        evaluator = '\n'.join((ROOT / path).read_text(encoding='utf-8')
                              for path in ('app/argument_wire.py', 'runner/evaluator_v2.py'))
        output = subprocess.check_output([sys.executable, '-IBu', '-c', evaluator],
                                         input=program.encode(), timeout=40)
        return [json.loads(line[len(b'BENCHMARK '):]) for line in output.splitlines()]

    def test_search_and_exploration_continue_after_failure_and_property_fault(self):
        for phase in ('search', 'explore'):
            with self.subTest(phase=phase):
                events = self.run_search(phase)
                results = [event for event in events if event['type'] == 'result']
                broad = [event for event in results if event['id'] == 'broad']
                self.assertGreater(len(broad), 100)
                self.assertGreater(sum(event['status'] == 'FAIL' for event in broad), 1)
                self.assertEqual(len([event for event in results if event['id'] == 'finite']), 2)
                ended = {event['id']: event for event in events if event['type'] == 'property_finished'}
                self.assertEqual(ended['finite']['reason'], 'STRATEGY_EXHAUSTED')
                self.assertEqual(ended['broken']['reason'], 'STRATEGY_ERROR')
                self.assertEqual(ended['broad']['reason'], 'EXAMPLE_LIMIT')
                self.assertEqual(len({event['seed'] for event in ended.values()}), 3)
                first_finite = next(i for i, event in enumerate(results) if event['id'] == 'finite')
                self.assertLessEqual(first_finite, 32)
