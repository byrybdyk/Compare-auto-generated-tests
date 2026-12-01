import json
from pathlib import Path
import subprocess
import sys
import unittest

from app import protocol_v2
from app.protocol_v2 import Target, build_artifact, read_artifact


class EvaluatorTests(unittest.TestCase):
    def run_artifact(self, checks, source, selector=None, phase='evaluate', method='A'):
        target = Target('builtins', 'pow', '(base, exp, mod=None)')
        code = build_artifact({'checks': checks, 'source': source}, method, target)
        path = Path(protocol_v2.__file__).resolve().parents[1] / 'runner' / 'evaluator_v2.py'
        config = json.dumps({'phase': phase, 'selection': selector, 'seed': 17, 'manifest': read_artifact(code)})
        result = subprocess.run([sys.executable, '-B', str(path), config], text=True,
                                input=code, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [json.loads(line.removeprefix('BENCHMARK ')) for line in result.stdout.splitlines()]

    def test_batch_evaluates_kwargs_expected_exception_and_skips(self):
        source = '''def equals(base, exp):
    return pow(base=base, exp=exp) == 8
def raises(base, exp):
    try:
        pow(base, exp)
    except ZeroDivisionError:
        return True
    return False
def skip(*args, **kwargs):
    return False
def skipped(base, exp):
    return pow(base, exp) > base
def arity(base, exp):
    return pow(base, exp) > base
'''
        checks = [
            {'id': 'kwargs', 'args': [2], 'kwargs': {'exp': 3}, 'preconditions': [], 'oracle': 'equals'},
            {'id': 'exception', 'args': [0, -1], 'kwargs': {}, 'preconditions': [], 'oracle': 'raises'},
            {'id': 'skipped', 'args': [2, 3], 'kwargs': {}, 'preconditions': ['skip'], 'oracle': 'skipped'},
            {'id': 'arity', 'args': [2], 'kwargs': {}, 'preconditions': [], 'oracle': 'arity'},
        ]
        events = self.run_artifact(checks, source)
        self.assertEqual([(e['id'], e['status']) for e in events if e['type'] == 'result'],
                         [('kwargs', 'PASS'), ('exception', 'PASS'), ('skipped', 'PRECONDITION_SKIPPED'),
                          ('arity', 'ARGUMENT_INCOMPATIBLE')])
        self.assertEqual([e['id'] for e in events if e['type'] == 'started'], ['kwargs', 'exception'])

    def test_retains_original_mutable_arguments_for_replay(self):
        source = 'def check(base, exp):\n    base.append(exp)\n    return False\n'
        event = self.run_artifact([
            {'id': 'case', 'args': [[1]], 'kwargs': {'exp': 3}, 'preconditions': [], 'oracle': 'check'},
        ], source)[-1]
        self.assertEqual(event['input'], {'args': [[1]], 'kwargs': {'exp': 3}})
