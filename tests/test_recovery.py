import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app import run_queue


class RecoveryTests(unittest.TestCase):
    def test_confirmed_outcomes_survive_later_infrastructure_interruption(self):
        common = {'stage': 'phase_result', 'artifact_sha256': 'one', 'arguments': ['x', {}], 'phase': 'evaluate', 'method': 'A'}
        events = [{**common, 'revision': 'buggy', 'result': {'status': 'FAIL'}},
                  {**common, 'revision': 'buggy', 'phase': 'recheck', 'result': {'status': 'FAIL'}},
                  {**common, 'revision': 'fixed', 'result': {'status': 'PASS'}}]
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 1, 'F': 0})
        events[-1] = {**common, 'revision': 'fixed', 'result': {'status': 'FAIL'}}
        events.append({**common, 'revision': 'fixed', 'phase': 'recheck', 'result': {'status': 'FAIL'}})
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 0, 'F': 1})

    def test_unstable_a_and_completed_zero_outcomes_match_normal_controller(self):
        common = {'stage': 'phase_result', 'artifact_sha256': 'one', 'arguments': [1], 'method': 'A', 'phase': 'evaluate'}
        events = [{**common, 'revision': 'buggy', 'result': {'status': 'FAIL'}},
                  {**common, 'revision': 'buggy', 'phase': 'recheck', 'result': {'status': 'PASS'}},
                  {**common, 'revision': 'fixed', 'result': {'status': 'PASS'}}]
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 'UNKNOWN', 'F': 0})
        self.assertEqual(run_queue.preserved_metrics([events[1], events[2]]), {'D': 0, 'F': 0})

    def test_timeout_search_candidate_and_budget_exhausted_fixed_failure_survive(self):
        common = {'stage': 'phase_result', 'artifact_sha256': 'one', 'method': 'C'}
        events = [{**common, 'revision': 'buggy', 'phase': 'search',
                   'result': {'status': 'TIMEOUT', 'candidates': [[1]]}},
                  {**common, 'revision': 'fixed', 'phase': 'replay', 'arguments': [1], 'result': {'status': 'PASS'}}]
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 1, 'F': 'UNKNOWN'})
        events.append({**common, 'revision': 'fixed', 'phase': 'explore', 'budget': 2,
                       'result': {'status': 'FAIL', 'duration': 2, 'candidates': [[2]]}})
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 1, 'F': 1})
        events[-1]['result']['status'] = 'TIMEOUT'
        events[-1]['result']['completed_checks'] = 1
        self.assertEqual(run_queue.preserved_metrics(events), {'D': 1, 'F': 1})

    def test_restart_preserves_wait_and_closes_unrecoverable_execution_without_new_attempt(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'runs.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
            run_queue.initialize(path)
            _, ids = run_queue.enqueue(path, {'budget': 120, 'repeats': 2, 'requirements': ['Full'], 'methods': ['A']})
            run_queue.claim(path, now=1)
            run_queue.wait_for_quota(path, ids[0], now=1)
            run_queue.recover_interrupted(path)
            self.assertIsNone(run_queue.claim(path, now=1.5))
            run_queue.claim(path, now=2)
            with sqlite3.connect(path) as db:
                db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (ids[0], json.dumps({'stage': 'buggy', 'code': 'saved artifact'})))
            self.assertEqual(run_queue.recover_interrupted(path), [ids[0]])
            with sqlite3.connect(path) as db:
                events = [json.loads(r[0]) for r in db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id', (ids[0],))]
            self.assertEqual(events[-1]['reason'], 'INFRASTRUCTURE_INTERRUPTED')
            self.assertEqual(events[-1]['metrics'], {'D': 'UNKNOWN', 'F': 'UNKNOWN'})
            self.assertTrue(any(e.get('code') == 'saved artifact' for e in events))
            self.assertEqual(run_queue.attempt_count(path, ids[0]), 2)
            self.assertEqual(run_queue.claim(path, now=3)[0], ids[1])


if __name__ == '__main__':
    unittest.main()
