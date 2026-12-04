import json
import sqlite3
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

from app import observation_delivery as delivery
from runner.observation_journal import ObservationJournal


class ObservationDeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)
        self.runner = ObservationJournal(path / 'runner.sqlite')
        self.worker = path / 'worker.sqlite'
        with sqlite3.connect(self.worker) as db:
            db.executescript("""
                CREATE TABLE events(run_id TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE jobs(run_id TEXT PRIMARY KEY, status TEXT NOT NULL);
                INSERT INTO jobs VALUES ('run','RUNNING');
            """)
        delivery.initialize(self.worker)
        self.runner.start('phase', 'run', 'hash')
        self.runner.append('phase', [{'index': index} for index in range(500)])
        self.runner.finish('phase', {'status': 'TIMEOUT'})

    def transfer(self, request, *, recovered=False):
        with patch.object(delivery, 'request', request):
            return delivery.transfer(
                self.worker, 'run', 'phase',
                lambda observation: {'stage': 'check_result', **observation},
                lambda result, count, _: {'stage': 'phase_result', 'result': {**result, 'count': count}},
                recovered=recovered,
            )

    def page(self, phase_id, *, after=None, acknowledge=None):
        if acknowledge is not None:
            self.assertTrue(delivery.read_cursor(self.worker, phase_id)[1])
            self.assertTrue(self.runner.acknowledge(phase_id, acknowledge))
            return {"acknowledged": acknowledge}
        return self.runner.read(phase_id, after)

    def test_disconnect_resume_preserves_order_and_acknowledges_after_commit(self):
        attempted = []

        def disconnected(phase_id, *, after=None, acknowledge=None):
            if acknowledge is None:
                attempted.append(after)
                if attempted == [0, 256]:
                    raise IncompleteRead(b'incomplete response')
            return self.page(phase_id, after=after, acknowledge=acknowledge)

        result = self.transfer(disconnected)
        self.assertEqual(attempted, [0, 256, 256])
        self.assertEqual(result['count'], 500)
        self.assertIsNone(self.transfer(self.page))
        with sqlite3.connect(self.worker) as db:
            events = [json.loads(payload) for payload, in db.execute('SELECT payload FROM events ORDER BY rowid')]
        self.assertEqual([event['index'] for event in events[:-1]], list(range(500)))
        self.assertEqual(events[-1]['result'], result)

    def test_failed_write_does_not_advance_cursor_or_acknowledge(self):
        with sqlite3.connect(self.worker) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON events
                          WHEN json_extract(NEW.payload,'$.index')=100
                          BEGIN SELECT RAISE(FAIL,'injected error'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.transfer(self.page)
        self.assertEqual(delivery.read_cursor(self.worker, 'phase'), (0, 0))
        with sqlite3.connect(self.worker) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0], 0)
            db.execute("DROP TRIGGER fail")
        self.assertEqual(self.transfer(self.page)['count'], 500)

    def test_corrupted_summary_hash_marks_delivery_incomplete(self):
        def corrupted(phase_id, *, after=None, acknowledge=None):
            result = self.page(phase_id, after=after, acknowledge=acknowledge)
            if result and result['result']:
                result['chain_hash'] = '0' * 64
            return result

        summary = self.transfer(corrupted)
        self.assertTrue(summary['observation_delivery_incomplete'])
        self.assertEqual(summary['stop_reason'], 'OBSERVATION_CHECKSUM_MISMATCH')
        with patch.object(delivery, 'request', side_effect=AssertionError('Invalid data must not be acknowledged')):
            delivery.retry_acknowledgements(self.worker)
        self.assertEqual(len(self.runner.read('phase', 0)['events']), 256)

    def test_terminal_run_can_recover_prefix_and_retry_lost_acknowledgement(self):
        acknowledged = []

        def disconnected(phase_id, *, after=None, acknowledge=None):
            if acknowledge is not None:
                acknowledged.append(acknowledge)
                if len(acknowledged) == 1:
                    raise TimeoutError('Lost acknowledgement before delivery')
            return self.page(phase_id, after=after, acknowledge=acknowledge)

        with sqlite3.connect(self.worker) as db:
            db.execute("UPDATE jobs SET status='COMPLETED'")
        self.assertEqual(self.transfer(disconnected, recovered=True)['count'], 500)
        self.assertEqual(len(self.runner.read('phase', 0)['events']), 256)
        with patch.object(delivery, 'request', disconnected):
            delivery.retry_acknowledgements(self.worker)
            delivery.retry_acknowledgements(self.worker)
        self.assertEqual(acknowledged, [500, 500])
        self.assertEqual(self.runner.read('phase', 0)['events'], [])
