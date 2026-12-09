import unittest

from app.diagnostics_view import report_run
from app.reporting import build_report


def run(defect, d, f, *, status='COMPLETED', provider='Ollama', attempts=1):
    return {'id': f'{defect}-{d}-{f}-{status}', 'status': status, 'attempts': attempts,
        'settings': {'provider': provider, 'defect': defect, 'methods': ['A'], 'requirements': ['Full']},
        'events': [{'stage': 'completed', 'metrics': {'D': d, 'F': f}}]}


class ReportingTests(unittest.TestCase):
    def test_recheck_summary_preserves_finding_snapshot(self):
        record = run('one', 1, 0)
        finding = {'stage': 'counterexample', 'counterexample_id': 'first',
                   'revision': 'buggy', 'reproduction': 'NOT_RECHECKED'}
        confirmation = {**finding, 'stage': 'recheck', 'reproduction': 'REPRODUCED'}
        pending = {**finding, 'stage': 'recheck', 'counterexample_id': 'second'}
        plan = {'stage': 'replay_plan', 'selected': [{'counterexample_id': 'first',
                                                     'reproduction': 'REPRODUCED'}]}
        record['events'][:0] = [finding, confirmation, pending, plan]
        full = build_report([record])['runs'][0]
        compact = build_report([record], include_events=False, prepare_run=report_run)['runs'][0]
        self.assertEqual(full['rechecks'], {'buggy / REPRODUCED': 1, 'buggy / NOT_RECHECKED': 1})
        self.assertEqual(compact['rechecks'], full['rechecks'])
        self.assertEqual(full['reproduction'][0]['reproduction'], 'NOT_RECHECKED')
        self.assertEqual(full['events'][3]['selected'][0]['reproduction'], 'REPRODUCED')

    def test_configurations_of_the_same_model_are_not_pooled(self):
        rows = [run('a', 1, 0), run('b', 0, 'UNKNOWN')]
        for item, configuration in zip(rows, ['ctx4096', 'ctx8192']):
            item['settings']['provenance'] = {
                'protocol_version': 'generation-2', 'configuration_id': configuration,
                'model': 'same-model', 'digest': 'same-digest',
            }
        groups = build_report(rows)['scientific_groups']
        self.assertEqual([group['configuration_id'] for group in groups], ['ctx4096', 'ctx8192'])

    def test_groups_separate_historical_protocols_and_exclude_pilots(self):
        historical = run('old', 1, 0)
        modern = run('new', 0, 'UNKNOWN')
        pilot = run('pilot', 1, 1)
        for record in (modern, pilot):
            record['settings']['provenance'] = {'protocol_version': 'generation-2',
                                                'classification_version': 'execution-2'}
        pilot['settings']['generation_profile'] = 'pilot'
        report = build_report([historical, modern, pilot])
        self.assertEqual(len(report['descriptive_groups']), 3)
        self.assertEqual([group['protocol_version'] for group in report['scientific_groups']], ['0.1', 'generation-2'])
    def test_missing_historical_timing_is_na_and_retained_g_is_not_zero(self):
        record = run('one', 1, 0)
        self.assertIsNone(build_report([record])['runs'][0]['generation_seconds'])
        self.assertIsNone(build_report([record])['runs'][0]['elapsed_seconds'])
        record['events'].insert(0, {'stage': 'buggy', 'generation_seconds': 1.87})
        self.assertEqual(build_report([record])['runs'][0]['generation_seconds'], 1.87)

    def test_elapsed_time_uses_run_boundaries_including_overhead(self):
        record = run('one', 1, 0)
        record['events'].insert(0, {'stage': 'queued', 'created_at': '2026-12-01T10:00:00+00:00'})
        record['events'].insert(1, {'stage': 'generation', 'at': '2026-12-01T10:00:05+00:00'})
        record['events'][-1]['at'] = '2026-12-01T10:00:18.250+00:00'
        self.assertEqual(build_report([record])['runs'][0]['elapsed_seconds'], 13.25)

    def test_generation_time_does_not_count_carried_time_or_duplicate_attempt_twice(self):
        record = run('one', 1, 0)
        record['events'] = [
            {'stage': 'attempt_started', 'attempt': 1, 'carried_generation_seconds': 0},
            {'stage': 'generation_stopped', 'generation_seconds': 2},
            {'stage': 'attempt_started', 'attempt': 2, 'carried_generation_seconds': 2},
            {'stage': 'artifact_saved', 'generation_seconds': 5},
            {'stage': 'generation_stopped', 'generation_seconds': 5.1}]
        self.assertAlmostEqual(build_report([record])['runs'][0]['generation_seconds'], 5.1)

    def test_unstarted_excluded_zero_is_na_and_mock_is_never_scientific(self):
        before = run('two', 'UNKNOWN', 'UNKNOWN', status='CANCELLED_BEFORE_START', attempts=0)
        zero = build_report([before])
        self.assertIsNone(zero['descriptive_groups'][0]['D']['lower'])
        self.assertEqual(zero['descriptive_groups'][0]['D']['denominator'], 0)
        partial = build_report([run('one', 1, 'UNKNOWN', status='CANCELLED_DURING_EXECUTION'), before])
        self.assertEqual(partial['descriptive_groups'][0]['D']['lower'], 1)
        self.assertEqual(partial['descriptive_groups'][0]['D']['denominator'], 1)
        self.assertEqual(partial['descriptive_groups'][0]['F']['upper'], 1)
        self.assertIsNone(partial['descriptive_groups'][0]['F']['defined'])
        self.assertEqual(partial['scientific_groups'], [])
        mock = build_report([run('one', 1, 1, provider='Mock')])
        self.assertEqual(mock['scientific_groups'], [])
        self.assertFalse(mock['descriptive_groups'][0]['scientific'])

    def test_all_unknown_defect_remains_in_bounds_and_quota_time_is_separate(self):
        unknown = run('two', 'UNKNOWN', 'UNKNOWN')
        unknown['events'] += [{'stage': 'quota_wait', 'waiting_since': 10}, {'stage': 'quota_probe', 'wait_seconds': 2}]
        report = build_report([run('one', 1, 0), unknown], now=15)
        self.assertEqual(report['descriptive_groups'][0]['D']['lower'], 0.5)
        self.assertEqual(report['descriptive_groups'][0]['D']['upper'], 1)
        self.assertEqual(report['descriptive_groups'][0]['D']['defined'], 1)
        self.assertEqual(report['descriptive_groups'][0]['D']['coverage'], 0.5)
        self.assertEqual(report['descriptive_groups'][0]['quota_wait_seconds'], 2)

    def test_equal_defect_weights_and_independent_d_f_coverage(self):
        report = build_report([run('one', 1, 0), run('one', 1, 'UNKNOWN'), run('two', 0, 'UNKNOWN')])
        group = report['descriptive_groups'][0]
        self.assertEqual(group['D']['lower'], 0.5)
        self.assertEqual(group['D']['defined'], 0.5)
        self.assertEqual(group['F']['lower'], 0)
        self.assertEqual(group['F']['upper'], 0.75)
        self.assertEqual(group['F']['defined'], 0)
        self.assertEqual(group['D']['covered_defects'], 2)
        self.assertEqual(group['F']['covered_defects'], 1)
        self.assertEqual(group['F']['unknown_runs'], 2)

