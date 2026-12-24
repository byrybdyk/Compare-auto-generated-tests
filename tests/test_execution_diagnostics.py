import unittest

from app.execution_diagnostics import diagnostic_snapshot
from app.technical_execution import SCIENTIFIC_V1, SCIENTIFIC_V2


def case(value, name='p'):
    return {'id': name, 'input': {'args': [value], 'kwargs': {}}}


def event(stage, **fields):
    return {'stage': stage, 'artifact_sha256': 'sha', **fields}


def phase(stage, phase_name, delivery_id, *, revision='fixed', **fields):
    return event(stage, phase=phase_name, delivery_id=delivery_id, revision=revision, **fields)


def check(status, **fields):
    return {'type': 'result', 'status': status, 'check_started': True, **fields}


class ExecutionDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.prefix = [event('scientific_profile', method='C', version=SCIENTIFIC_V2),
                       event('artifact_saved', generation_seconds=0)]

    def test_partial_replay_redelivery_typed_repetitions_and_repeated_recheck(self):
        a, b, c = case({'$tuple': [1]}), case([1]), case(2)
        first_check = phase('check_result', 'search', 'search', revision='buggy', delivery_sequence=1,
                            result=check('PASS', **a))
        events = self.prefix + [
            phase('phase_started', 'search', 'search', revision='buggy'),
            first_check,
            first_check,
            phase('check_result', 'search', 'search', revision='buggy', delivery_sequence=2,
                  result=check('PASS', **case({'$tuple': [1]}, name='other'))),
            phase('check_result', 'search', 'search', revision='buggy', delivery_sequence=3,
                  result=check('FAIL', **b)),
            phase('counterexample', 'search', 'search', revision='buggy', delivery_sequence=4,
                  counterexample_id='finding', **b),
            phase('early_recheck', 'search', 'search', revision='buggy', delivery_sequence=5,
                  counterexample_id='finding', result={'status': 'FAIL', 'completed_checks': 1}),
            phase('phase_result', 'search', 'search', revision='buggy',
                  result={'status': 'FAIL', 'complete': True, 'streamed': True, 'completed_checks': 3,
                          'runner_observations': 5, 'delivered_observations': 5}),
            event('recheck', phase='recheck', revision='buggy', source='early', reproduction='REPRODUCED',
                  case_id=b['id'], input=b['input']),
            event('replay_plan', selected=[a, b, c], omitted=0, version=SCIENTIFIC_V2),
            phase('phase_result', 'replay', 'first', selection=b, result={'status': 'FAIL', 'completed_checks': 1,
                  'case_results': [check('FAIL', **b)], 'runner_observations': 0, 'delivered_observations': 0}),
            phase('phase_result', 'replay', 'second', selection=b, recheck_mode='late',
                  result={'status': 'FAIL', 'completed_checks': 1,
                  'case_results': [check('FAIL', **b)], 'runner_observations': 0, 'delivered_observations': 0}),
            phase('phase_result', 'replay', 'third', selection=b, recheck_mode='late',
                  result={'status': 'PASS', 'completed_checks': 1,
                  'case_results': [check('PASS', **b)], 'runner_observations': 0, 'delivered_observations': 0}),
            phase('phase_started', 'replay', 'fourth', selection=a),
            phase('phase_result', 'replay', 'fourth', selection=a, result={'status': 'TIMEOUT', 'completed_checks': 0,
                  'runner_observations': 0, 'delivered_observations': 0}),
            phase('phase_skipped', 'replay', None, selection=c, result={'status': 'NOT_RUN', 'completed_checks': 0}),
            phase('phase_skipped', 'explore', None, result={'status': 'NOT_RUN', 'stop_reason': 'REPLAY_INCOMPLETE',
                                                           'completed_checks': 0}),
        ]
        summary = diagnostic_snapshot(events)
        buggy, fixed = summary['rechecks']
        self.assertEqual((buggy['early'], buggy['late'], buggy['REPRODUCED']), (1, 0, 1))
        self.assertEqual((fixed['early'], fixed['late'], fixed['REPRODUCED'], fixed['UNSTABLE']), (0, 2, 1, 1))
        self.assertEqual(summary['replay'], {'saved': 1, 'planned': 3, 'attempted': 2, 'completed': 1, 'omitted': 0,
                                            'incomplete': 1, 'not_attempted': 1, 'explicitly_skipped': 1})
        self.assertEqual(summary['exploration']['status'], 'NOT_RUN')
        self.assertEqual(summary['exploration']['reason'], 'REPLAY_INCOMPLETE')
        counts = {(row['revision'], row['phase'], row['operation']): row for row in summary['typed_calls']}
        search = counts['buggy', 'search', 'phase']
        self.assertEqual((search['observed_calls'], search['unique_inputs'], search['repeat_calls']), (3, 2, 1))
        repeat = counts['fixed', 'replay', 'late_recheck']
        self.assertEqual((repeat['observed_calls'], repeat['unique_inputs'], repeat['repeat_calls']), (2, 1, 1))
        clean = diagnostic_snapshot([value for index, value in enumerate(events) if index != 4])
        for field in ('rechecks', 'replay', 'exploration', 'typed_calls'):
            if field == 'exploration':
                self.assertEqual(summary[field]['status'], clean[field]['status'])
            else:
                self.assertEqual(summary[field], clean[field])

    def test_history_missing_fields_reports_unlinked_and_missing_evidence(self):
        a = case(1)
        events = [event('scientific_profile', method='A', version=SCIENTIFIC_V1),
                  event('artifact_saved', generation_seconds=0),
                  phase('phase_result', 'evaluate', None, revision='buggy',
                        result={'status': 'PASS', 'completed_checks': 2}),
                  event('early_recheck', result={'status': 'FAIL', 'completed_checks': 1}),
                  event('recheck', phase='recheck', revision='fixed', case_id='p', input=a['input'],
                        reproduction='NOT_RECHECKED')]
        summary = diagnostic_snapshot(events)
        self.assertIsNone(summary['replay'])
        self.assertTrue(summary['incomplete'])
        self.assertEqual(sum(row['unlinked_markers'] for row in summary['rechecks']), 1)
        self.assertIn('CHECK_EVIDENCE_MISSING', {entry['reason'] for entry in summary['evidence']})
        self.assertEqual(summary['metrics']['F'], 'UNKNOWN')

    def test_contract_uses_concrete_schema_violation_with_journal_position(self):
        events = self.prefix[:1] + [
            {'stage': 'generation_event', 'event': {'type': 'artifact_rejected', 'stage': 'checks-4',
                                                   'detail': 'Expected exactly the fields version and checks',
                                                   'path': '$.checks'}},
            {'stage': 'generation_stopped', 'reason': 'ARTIFACT_CONTRACT'},
        ]
        summary = diagnostic_snapshot(events)
        self.assertEqual(summary['metrics']['D'], 0)
        failure = summary['evidence'][0]
        self.assertEqual((failure['reason'], failure['phase'], failure['event_index']),
                         ('ARTIFACT_CONTRACT', 'generation', 1))
        self.assertEqual(failure['details']['path'], '$.checks')
        self.assertIn('fields', failure['details']['detail'])
        self.assertIsNone(summary['unknown_evidence']['F']['FIXED_EVALUATION_INCOMPLETE'])
