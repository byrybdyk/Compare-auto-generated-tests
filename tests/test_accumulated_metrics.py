import unittest

from app.accumulated_metrics import incomplete_delivery, metrics_from_evidence
from app.reporting import build_report
from app.technical_execution import LIMITED_REPLAY_V1


def phase(revision, name, status='PASS', completed=1, **fields):
    return {'stage': 'phase_result', 'revision': revision, 'phase': name, 'artifact_sha256': 'fixture',
            'result': {'status': status, 'completed_checks': completed, **fields}}


class AccumulatedMetricsTests(unittest.TestCase):
    def test_limited_replay_does_not_conflate_ordered_keyword_inputs(self):
        first = {'id': 'property', 'input': {'args': [], 'kwargs': {'x': 1, 'y': 2}}}
        second = {'id': 'property', 'input': {'args': [], 'kwargs': {'y': 2, 'x': 1}}}
        search = phase('buggy', 'search', 'FAIL', candidates=[first, second])
        confirmation = {**phase('buggy', 'recheck', 'FAIL'), 'selection': first}
        plan = {'stage': 'replay_plan', 'version': LIMITED_REPLAY_V1}
        replay = {**phase('fixed', 'replay'), 'selection': second}
        explore = phase('fixed', 'explore')
        self.assertEqual(metrics_from_evidence([search, confirmation, plan, replay, explore]),
                         {'D': 'UNKNOWN', 'F': 'UNKNOWN'})

    def test_incomplete_delivery_blocks_negatives_and_marks_report_intermediate(self):
        queued = {'stage': 'queued', 'settings': {'provenance': {'protocol_version': 'generation-4'}}}
        search = phase('buggy', 'search')
        explore = phase('fixed', 'explore')
        start = {key: value for key, value in explore.items() if key != 'result'}
        start['stage'] = 'phase_started'
        for interrupted in ([start], [start, phase('fixed', 'explore', observation_delivery_incomplete=True)]):
            events = [queued, search, *interrupted, {'stage': 'completed', 'metrics': {'D': 0, 'F': 0}}]
            self.assertTrue(incomplete_delivery(events))
            report = build_report([{'id': 'case', 'status': 'COMPLETED', 'events': events,
                                    'settings': {**queued['settings'], 'methods': ['C'], 'requirements': ['Full']}}])
            self.assertTrue(report['intermediate'])
            self.assertTrue(report['runs'][0]['observation_delivery_incomplete'])
            self.assertEqual(report['runs'][0]['metrics'], {'D': 'UNKNOWN', 'F': 'UNKNOWN'})

    def test_incomplete_delivery_retains_prior_positive_but_rejects_pending_replay(self):
        case = {'id': 'property', 'input': {'args': [1], 'kwargs': {}}}
        recheck = {**phase('buggy', 'recheck', 'FAIL'), 'selection': case}
        fixed_recheck = {**phase('fixed', 'explore_recheck', 'FAIL'), 'selection': case}
        replay = {**phase('fixed', 'replay'), 'selection': case}
        observation = {**replay, 'stage': 'check_result', 'result': {**case, 'status': 'PASS'}}
        start = {**replay, 'stage': 'phase_started'}
        lost = phase('fixed', 'explore', 'INFRASTRUCTURE_ERROR', observation_delivery_incomplete=True)
        self.assertEqual(metrics_from_evidence([recheck, start, observation]), {'D': 'UNKNOWN', 'F': 'UNKNOWN'})
        self.assertEqual(metrics_from_evidence([recheck, start, observation, replay, fixed_recheck, lost]),
                         {'D': 1, 'F': 1})

    def test_negatives_require_phase_evidence_and_ignore_saved_values(self):
        claimed = {'stage': 'completed', 'metrics': {'D': 1, 'F': 0}}
        search = phase('buggy', 'search')
        explore = phase('fixed', 'explore')
        self.assertEqual(metrics_from_evidence([claimed]), {'D': 'UNKNOWN', 'F': 'UNKNOWN'})
        self.assertEqual(metrics_from_evidence([search, claimed]), {'D': 0, 'F': 'UNKNOWN'})
        self.assertEqual(metrics_from_evidence([search, explore, claimed]), {'D': 0, 'F': 0})
        for interrupted in (phase('fixed', 'explore', 'CANCELLED', completed=0),
                            phase('fixed', 'explore', 'TIMEOUT', completed=0),
                            phase('fixed', 'explore', 'TIMEOUT', counters={'technical_errors': 1})):
            self.assertEqual(metrics_from_evidence([search, interrupted]), {'D': 0, 'F': 'UNKNOWN'})

    def test_missing_replay_and_conflicting_rechecks_remain_unknown(self):
        case = {'id': 'property', 'input': {'args': [1], 'kwargs': {}}}
        search = phase('buggy', 'search', 'FAIL', candidates=[case])
        explore = phase('fixed', 'explore')
        replay = phase('fixed', 'replay', case_results=[{**case, 'status': 'PASS'}])
        reproduction = {'stage': 'recheck', 'revision': 'buggy', 'phase': 'recheck',
                        'case_id': case['id'], 'input': case['input'], 'artifact_sha256': 'fixture',
                        'reproduction': 'REPRODUCED'}
        self.assertEqual(metrics_from_evidence([search, explore]), {'D': 'UNKNOWN', 'F': 'UNKNOWN'})
        self.assertEqual(metrics_from_evidence([search, reproduction, replay, explore]), {'D': 1, 'F': 0})
        conflict = {**reproduction, 'reproduction': 'UNSTABLE'}
        self.assertEqual(metrics_from_evidence([search, reproduction, conflict, replay, explore]),
                         {'D': 'UNKNOWN', 'F': 0})

    def test_selected_summary_survives_cancellation_before_recheck_marker(self):
        case = {'id': 'property', 'input': {'args': [1], 'kwargs': {}}}
        recheck = {**phase('fixed', 'explore_recheck', 'FAIL'), 'selection': case}
        self.assertEqual(metrics_from_evidence([recheck]), {'D': 'UNKNOWN', 'F': 1})

    def test_partial_pass_cannot_override_selected_replay_timeout(self):
        case = {'id': 'property', 'input': {'args': [1], 'kwargs': {}}}
        search = phase('buggy', 'search', 'FAIL', candidates=[case])
        recheck = {**phase('buggy', 'recheck', 'FAIL'), 'selection': case}
        observation = {'stage': 'check_result', 'revision': 'fixed', 'phase': 'replay',
                       'artifact_sha256': 'fixture', 'result': {**case, 'status': 'PASS'}}
        replay = {**phase('fixed', 'replay', 'TIMEOUT', case_results=[observation['result']]), 'selection': case}
        self.assertEqual(metrics_from_evidence([search, recheck, observation, replay]),
                         {'D': 'UNKNOWN', 'F': 'UNKNOWN'})
