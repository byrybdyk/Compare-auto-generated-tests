import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app import run_queue


class QuotaQueueTests(unittest.TestCase):
    def test_nonquota_pause_keeps_consumed_generation_time_and_blocks_queue(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'queue.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
            run_queue.initialize(path)
            _, ids = run_queue.enqueue(path, {'budget': 120, 'repeats': 2, 'requirements': ['Full'], 'methods': ['A']})
            run_queue.claim(path, now=1)
            run_queue.pause(path, ids[0], 'UNKNOWN_PROVIDER_ERROR', 37.5)
            self.assertIsNone(run_queue.claim(path, now=100))
            self.assertTrue(run_queue.resume(path, ids[0]))
            self.assertEqual(run_queue.generation_spent(path, ids[0]), 37.5)
            self.assertEqual(run_queue.claim(path, now=101)[0], ids[0])

    def test_confirmed_quota_blocks_later_runs_and_retries_same_settings_with_backoff(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'queue.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
            run_queue.initialize(path)
            settings = {'budget': 120, 'repeats': 2, 'requirements': ['Full'], 'methods': ['A']}
            _, ids = run_queue.enqueue(path, settings)
            run_id, configuration = run_queue.claim(path, now=100)
            run_queue.wait_for_quota(path, run_id, now=100)
            self.assertIsNone(run_queue.claim(path, now=100.5))
            retry, retried_settings = run_queue.claim(path, now=101)
            self.assertEqual(retry, ids[0])
            self.assertEqual(configuration, retried_settings)
            run_queue.wait_for_quota(path, retry, now=101)
            self.assertIsNone(run_queue.claim(path, now=102))
            retry, _ = run_queue.claim(path, now=103)
            self.assertEqual(retry, ids[0])
            self.assertEqual(run_queue.attempt_count(path, retry), 3)
            run_queue.finish(path, retry)
            self.assertEqual(run_queue.claim(path, now=104)[0], ids[1])


if __name__ == '__main__':
    unittest.main()
