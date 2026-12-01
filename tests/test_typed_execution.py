import json
from pathlib import Path
import subprocess
import sys
import unittest

from app import argument_wire
from app.run_queue import preserved_metrics
from app.protocol_v2 import TYPED_ARTIFACT, TYPED_PROTOCOL, Target, build_artifact, read_artifact
from app.versioned_run import run_versioned


class TypedExecutionTests(unittest.TestCase):
    def test_interruption_after_fixed_replay_recovers_only_exact_typed_calls(self):
        pair = {'args': [{'$tuple': [1]}], 'kwargs': {'second': True, 'first': 2}}
        base = [
            {'stage': 'queued', 'settings': {'provenance': {'protocol_version': TYPED_PROTOCOL}}},
            {'stage': 'recheck', 'revision': 'buggy', 'case_id': 'case', 'input': pair,
             'artifact_sha256': 'digest', 'reproduction': 'REPRODUCED'},
        ]
        for keyword_values, expected in ((pair['kwargs'], 1), ({'first': 2, 'second': True}, 'UNKNOWN')):
            fixed = {'stage': 'phase_result', 'revision': 'fixed', 'phase': 'replay', 'artifact_sha256': 'digest',
                     'result': {'case_results': [{'id': 'case', 'status': 'PASS',
                                                  'input': {**pair, 'kwargs': keyword_values}}]}}
            self.assertEqual(preserved_metrics([*base, fixed]), {'D': expected, 'F': 'UNKNOWN'})

    def test_empty_search_allows_full_fixed_exploration_budget(self):
        calls, events = [], []

        def execute(revision, code, digest, budget, phase, case):
            calls.append((revision, phase, budget))
            return {'status': 'PASS', 'duration': 2, 'completed_checks': 1}

        run_versioned('C', {}, 120, lambda *_: ('source', 30), execute, events.append, protocol=TYPED_PROTOCOL)
        self.assertEqual(calls, [('buggy', 'search', 90), ('fixed', 'explore', 90)])
        self.assertEqual(events[-1]['metrics'], {'D': 0, 'F': 0})

    def test_oracle_and_precondition_receive_original_types_and_separate_copies(self):
        source = '''def predicate(base, *, exp):
    base[1].append('changed in predicate')
    return type(base) is tuple
def oracle(base, *, exp):
    base[1].append('changed in oracle')
    return type(base) is tuple and base[1] == [2, 'changed in oracle'] and exp == {'key': (False, None)}
'''
        pair = argument_wire.encode_call({'args': ((1, [2]),), 'kwargs': {'exp': {'key': (False, None)}}})
        check = {'id': 'case', **pair, 'preconditions': ['predicate'], 'oracle': 'oracle'}
        code = build_artifact({'checks': [check], 'source': source}, 'A',
                              Target('builtins', 'pow', '(base, exp, mod=None)'), artifact_version=TYPED_ARTIFACT)
        root = Path(__file__).resolve().parents[1]
        script = Path(argument_wire.__file__).read_text() + '\n' + (root / 'runner/evaluator_v2.py').read_text()
        for phase, selection in [('evaluate', None), ('recheck', {'id': 'case', 'input': pair})]:
            configuration = {'manifest': read_artifact(code), 'phase': phase, 'selection': selection, 'seed': 17}
            result = subprocess.run([sys.executable, '-B', '-c', script, json.dumps(configuration)],
                                    text=True, input=code, capture_output=True, timeout=10, check=True)
            final = json.loads(result.stdout.splitlines()[-1].removeprefix('BENCHMARK '))
            self.assertEqual((final['status'], final['input']), ('PASS', pair))

    def test_all_replays_precede_exploration_and_exhaustion_preserves_unchecked_cases(self):
        cases = [{'id': 'case', 'input': argument_wire.encode_call({'args': [(n,)], 'kwargs': {}})}
                 for n in (1, 2, 3)]
        for exhausts in (False, True):
            phases, events, requests = [], [], []

            def generate(context, budget):
                requests.append(budget)
                return 'immutable source', 20

            def execute(revision, code, digest, budget, phase, case):
                phases.append((revision, phase, budget, case))
                self.assertEqual(code, 'immutable source')
                if phase == 'search':
                    return {'status': 'TIMEOUT', 'duration': 100, 'completed_checks': 3, 'candidates': cases}
                if phase == 'replay':
                    return {'status': 'PASS', 'duration': 100 if exhausts else 5, 'completed_checks': 1}
                return {'status': 'PASS', 'duration': 5, 'completed_checks': 1}

            run_versioned('C', {}, 120, generate, execute, events.append, protocol=TYPED_PROTOCOL)
            self.assertEqual(requests, [120])
            self.assertEqual(phases[0], ('buggy', 'search', 100, None))
            self.assertEqual([x[3] for x in phases if x[1] == 'replay'], cases[:1] if exhausts else cases)
            self.assertEqual([x[2] for x in phases if x[1] == 'explore'], [] if exhausts else [85])
            result = events[-1]
            self.assertEqual(result['metrics'], {'D': 1, 'F': 'UNKNOWN' if exhausts else 0})
            self.assertEqual([case['result']['status'] for case in result['replays']],
                             ['PASS', 'NOT_RUN', 'NOT_RUN'] if exhausts else ['PASS'] * 3)
