import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app import run_queue


class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'runs.sqlite'
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
        run_queue.initialize(self.path)
        self.session, self.ids = run_queue.enqueue(self.path, {'budget': 120, 'repeats': 2, 'requirements': ['Full'], 'methods': ['A']})

    def test_cancel_before_start_has_no_intermediate_denominator(self):
        self.assertEqual(run_queue.request_cancel(self.path, self.session), [])
        self.assertIsNone(run_queue.claim(self.path))
        summary = run_queue.session_summary(self.path, self.session)
        self.assertEqual(summary['cancelled_before_start'], 2)
        self.assertIsNone(summary['intermediate_denominator'])
        self.assertEqual(summary['started'], 0)

    def test_cancellation_preserves_known_metrics_and_survives_restart(self):
        run_queue.claim(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)',
                       (self.ids[0], json.dumps({'stage': 'outcome_checkpoint', 'outcomes': {'D': 1, 'F': 'UNKNOWN'}})))
        self.assertEqual(run_queue.request_cancel(self.path, self.session), [self.ids[0]])
        self.assertIsNone(run_queue.claim(self.path))
        run_queue.finalize_cancel(self.path, self.ids[0])
        run_queue.record_cancel_stop(self.path, self.ids[0], 'late cleanup error', 'cancellation_cleanup_failed')
        run_queue.initialize(self.path)
        run_queue.recover_interrupted(self.path)
        self.assertIsNone(run_queue.claim(self.path))
        self.assertFalse(run_queue.resume(self.path, self.ids[0]))
        runs = run_queue.read_session(self.path, self.session)
        self.assertEqual([run['status'] for run in runs], ['CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'])
        summary = run_queue.session_summary(self.path, self.session)
        self.assertEqual(summary['intermediate_denominator'], 1)
        self.assertEqual(summary['cancelled_during_execution'], 1)
        with sqlite3.connect(self.path) as db:
            terminal = json.loads(db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id DESC LIMIT 1', (self.ids[0],)).fetchone()[0])
        self.assertEqual(terminal['metrics'], {'D': 1, 'F': 'UNKNOWN'})

    def test_completed_result_is_not_reclassified_when_cancel_races_with_job_finish(self):
        run_queue.claim(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)',
                       (self.ids[0], json.dumps({'stage': 'completed', 'metrics': {'D': 0, 'F': 0}})))
        self.assertEqual(run_queue.request_cancel(self.path, self.session), [])
        self.assertEqual([r['status'] for r in run_queue.read_session(self.path, self.session)],
                         ['COMPLETED', 'CANCELLED_BEFORE_START'])
        self.assertEqual(run_queue.session_summary(self.path, self.session)['completed'], 1)


if __name__ == '__main__':
    unittest.main()
