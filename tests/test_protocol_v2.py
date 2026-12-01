import unittest

from app.protocol_v2 import build_artifact, read_artifact, Target
from app.versioned_run import run_versioned
from app.run_queue import preserved_metrics


class ArtifactContractTests(unittest.TestCase):
    def test_batch_keeps_model_owned_oracles_inputs_and_preconditions(self):
        target = Target('fixture', 'transform', '(value, *, strict=False)')
        source = (
            'from fixture import transform\n'
            'def expected(value, *, strict=False):\n'
            '    return transform(value, strict=strict) == 4\n'
            'def raises(value, *, strict=False):\n'
            '    try:\n'
            '        transform(value, strict=strict)\n'
            '    except ValueError:\n'
            '        return True\n'
            '    return False\n'
        )
        cases = [
            {'id': 'number', 'args': [2], 'kwargs': {}, 'preconditions': [], 'oracle': 'expected'},
            {'id': 'exception', 'args': [-1], 'kwargs': {'strict': True}, 'preconditions': [], 'oracle': 'raises'},
        ]
        code = build_artifact({'source': source, 'checks': cases}, 'A', target)
        self.assertEqual(read_artifact(code)['checks'], cases)
        self.assertTrue(code.endswith(source))

    def test_direct_return_of_target_result_is_rejected(self):
        source = ('from fixture import transform as transform_value\n'
                  'def oracle(value):\n    return transform_value(value)\n'
                  'def strategy():\n    return None\n')
        with self.assertRaisesRegex(ValueError, 'directly'):
            build_artifact({'source': source, 'checks': [
                {'id': 'property', 'preconditions': [], 'oracle': 'oracle', 'strategy': 'strategy'},
            ]}, 'C', Target('fixture', 'transform', '(value)'))

    def test_local_alias_cannot_hide_a_direct_oracle_call(self):
        source = ('def oracle(value):\n'
                  '    from fixture import transform as transform_value\n'
                  '    return transform_value(value)\n'
                  'def strategy():\n    return None\n')
        with self.assertRaisesRegex(ValueError, 'directly'):
            build_artifact({'source': source, 'checks': [
                {'id': 'property', 'preconditions': [], 'oracle': 'oracle', 'strategy': 'strategy'},
            ]}, 'C', Target('fixture', 'transform', '(value)'))


class VersionedRunTests(unittest.TestCase):
    def test_batch_keeps_detection_and_unknown_fixed_coverage_after_infrastructure_failure(self):
        events = []
        requests = []
        input_ = {'args': [1], 'kwargs': {}}
        failed = {'id': 'case', 'input': input_, 'status': 'FAIL'}
        passed = {**failed, 'status': 'PASS'}

        def execute(revision, code, digest, budget, phase, selection):
            requests.append((revision, code, budget, phase, selection))
            if revision == 'buggy':
                return {'status': 'FAIL', 'duration': 2, 'case_results': [failed], 'completed_checks': 1}
            return {'status': 'INFRASTRUCTURE_ERROR', 'case_results': [passed],
                    'complete': False, 'completed_checks': 1}

        run_versioned('A', {'requirements': 'fixture'}, 20, lambda *_: ('code', 3), execute, events.append)
        self.assertEqual(events[-1]['metrics'], {'D': 1, 'F': 'UNKNOWN'})
        self.assertEqual([(r[0], r[2], r[3]) for r in requests],
                         [('buggy', 17, 'evaluate'), ('buggy', 15, 'recheck'), ('fixed', 17, 'evaluate')])
        self.assertEqual({r[1] for r in requests}, {'code'})

    def test_c_replays_same_candidate_then_explores_remaining_fixed_budget(self):
        events = []
        requests = []
        candidate = {'id': 'case', 'input': {'args': [], 'kwargs': {'n': 1}}}
        results = iter([
            {'status': 'FAIL', 'duration': 10, 'candidates': [candidate], 'completed_checks': 1},
            {'status': 'PASS', 'duration': 1, 'completed_checks': 1},
            {'status': 'PASS', 'duration': 2, 'completed_checks': 3},
        ])

        def execute(revision, code, digest, budget, phase, selection):
            requests.append((revision, phase, budget, selection, digest))
            return next(results)

        run_versioned('C', {'requirements': 'fixture'}, 12, lambda *_: ('code', 2), execute, events.append)
        self.assertEqual(events[-1]['metrics'], {'D': 1, 'F': 0})
        self.assertEqual([x[:4] for x in requests],
                         [('buggy', 'search', 10, None), ('fixed', 'replay', 10, candidate),
                          ('fixed', 'explore', 9, None)])
        self.assertEqual(len({x[4] for x in requests}), 1)

    def test_partial_buggy_with_a_passing_case_never_sets_d_to_zero(self):
        case = {'id': 'first', 'input': {'args': [1], 'kwargs': {}}, 'status': 'PASS'}
        for failure in ('TIMEOUT', 'INFRASTRUCTURE_ERROR', 'EXECUTION_EXCEPTION'):
            with self.subTest(failure=failure):
                events = []
                results = iter([
                    {'status': failure, 'case_results': [case], 'completed_checks': 1},
                    {'status': 'PASS', 'case_results': [case], 'completed_checks': 1, 'complete': True},
                ])
                run_versioned('A', {}, 20, lambda *_: ('code', 1), lambda *_: next(results), events.append)
                self.assertEqual(events[-1]['metrics'], {'D': 'UNKNOWN', 'F': 0})

    def test_c_distinguishes_contract_failure_missing_evaluation_and_skips(self):
        for status, d in [('ARTIFACT_CONTRACT', 0), ('ARGUMENT_INCOMPATIBLE', 0),
                          ('INFRASTRUCTURE_ERROR', 'UNKNOWN'), ('NO_CHECKS', 'UNKNOWN'),
                          ('EXECUTION_EXCEPTION', 'UNKNOWN')]:
            with self.subTest(status=status):
                events = []
                run_versioned('C', {}, 20, lambda *_: ('code', 1),
                              lambda *_: {'status': status, 'completed_checks': 0}, events.append)
                self.assertEqual(events[-1]['metrics'], {'D': d, 'F': 'UNKNOWN'})

    def test_d_is_preserved_if_cancelled_immediately_after_fixed_phase(self):
        case = {'id': 'case', 'input': {'args': [], 'kwargs': {'n': 1}}, 'status': 'PASS'}
        evidence = [
            {'stage': 'queued', 'settings': {'provenance': {'protocol_version': 'generation-2'}}},
            {'stage': 'recheck', 'revision': 'buggy', 'case_id': 'case',
             'input': case['input'], 'artifact_sha256': 'hash', 'reproduction': 'REPRODUCED'},
            {'stage': 'phase_result', 'revision': 'fixed', 'phase': 'replay', 'artifact_sha256': 'hash',
             'result': {'case_results': [case]}},
        ]
        self.assertEqual(preserved_metrics(evidence), {'D': 1, 'F': 'UNKNOWN'})
