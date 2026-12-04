import tempfile
import unittest
from pathlib import Path

from runner.observation_journal import ObservationJournal


class ObservationJournalTests(unittest.TestCase):
    def test_slow_consumer_can_resume_without_repeating_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runner.sqlite"
            journal = ObservationJournal(path)
            self.assertTrue(journal.start("phase", "run", "request-hash"))
            for first in range(0, 100_000, 64):
                journal.append("phase", [{"sample": index}
                                          for index in range(first, min(first + 64, 100_000))])
            journal.finish("phase", {"status": "TIMEOUT"})

            reopened = ObservationJournal(path)
            self.assertFalse(reopened.start("phase", "run", "request-hash"))
            cursor = 0
            while True:
                page = reopened.read("phase", cursor)
                self.assertEqual(page, reopened.read("phase", cursor))
                for entry in page["events"]:
                    self.assertEqual(entry, {"sequence": cursor + 1, "event": {"sample": cursor}})
                    cursor += 1
                if page["result"]:
                    break
            self.assertEqual(cursor, 100_000)
            self.assertEqual(page["result"], {"status": "TIMEOUT"})
            self.assertFalse(reopened.acknowledge("phase", cursor - 1))
            self.assertTrue(reopened.acknowledge("phase", cursor))
            self.assertFalse(reopened.start("phase", "run", "request-hash"))
            self.assertEqual(reopened.read("phase", cursor)["result"], {"status": "TIMEOUT"})

    def test_runner_restart_preserves_prefix_and_records_incomplete_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runner.sqlite"
            journal = ObservationJournal(path)
            journal.start("phase", "run", "request-hash")
            journal.append("phase", [{"finding": 1}])
            reopened = ObservationJournal(path)
            reopened.interrupt_abandoned()
            page = reopened.read("phase", 0)
            self.assertEqual(page["events"], [{"sequence": 1, "event": {"finding": 1}}])
            self.assertTrue(page["result"]["observation_delivery_incomplete"])
            self.assertEqual(page["result"]["stop_reason"], "RUNNER_INTERRUPTED")
            with self.assertRaises(ValueError):
                reopened.start("phase", "run", "different-request")
