import unittest
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import run_queue
from app.run_queue import plan_runs


class RunPlanTests(unittest.TestCase):
    def test_existing_database_allows_queue_writes_during_report_snapshot(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / 'runs.sqlite'
            with closing(sqlite3.connect(database)) as db, db:
                db.execute('CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
                db.execute("INSERT INTO events VALUES (1, 'saved', '{}')")
            run_queue.initialize(database)
            settings = {'budget': 120, 'repeats': 1, 'methods': ['C'], 'requirements': ['Full']}
            with closing(sqlite3.connect(database)) as reader:
                reader.execute('BEGIN')
                self.assertEqual(reader.execute('SELECT COUNT(*) FROM jobs').fetchone(), (0,))
                _, [run_id] = run_queue.enqueue(database, settings)
                self.assertEqual(run_queue.claim(database)[0], run_id)
                self.assertEqual(reader.execute('SELECT COUNT(*) FROM jobs').fetchone(), (0,))
                self.assertEqual(reader.execute('SELECT run_id FROM events').fetchone(), ('saved',))
            self.assertEqual(run_queue.attempt_count(database, run_id), 1)

    def test_retiring_codex_preserves_history_and_unblocks_mock(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "runs.sqlite"
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)")
            run_queue.initialize(database)
            settings = {"defect": "youtube-dl-1", "budget": 120, "repeats": 2,
                        "methods": ["A"], "requirements": ["Full"]}
            codex, codex_runs = run_queue.enqueue(database, {**settings, "provider": "Codex"})
            _, mock_runs = run_queue.enqueue(database, {**settings, "provider": "Mock"})
            self.assertEqual(run_queue.claim(database)[0], codex_runs[0])
            run_queue.pause(database, codex_runs[0], "AUTH_REQUIRED", 3)
            self.assertIsNone(run_queue.claim(database))
            self.assertEqual(run_queue.unfinished_codex_sessions(database), [codex])
            active = run_queue.request_cancel(database, codex, "PROVIDER_OUT_OF_SCOPE")
            self.assertEqual(active, [codex_runs[0]])
            run_queue.finalize_cancel(database, active[0])
            self.assertEqual(run_queue.unfinished_codex_sessions(database), [])
            summary = run_queue.session_summary(database, codex)
            self.assertEqual(summary["cancel_reason"], "PROVIDER_OUT_OF_SCOPE")
            self.assertEqual(summary["started"], 1)
            self.assertEqual(summary["cancelled_before_start"], 1)
            self.assertEqual(summary["cancelled_during_execution"], 1)
            self.assertEqual(run_queue.claim(database)[0], mock_runs[0])

    def test_plan_keeps_requirements_and_repetitions_in_order(self):
        self.assertEqual(plan_runs(["Full", "Short"], 2, 120), {
            "runs": [
                {"method": "A", "number": 1, "requirements": "Full", "repeat": 1},
                {"method": "A", "number": 2, "requirements": "Full", "repeat": 2},
                {"method": "A", "number": 3, "requirements": "Short", "repeat": 1},
                {"method": "A", "number": 4, "requirements": "Short", "repeat": 2},
            ],
            "measured_seconds_upper_bound": 960,
        })

    def test_history_reconstructs_saved_selection_and_order(self):
        import sqlite3
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from app.run_queue import enqueue, history, initialize

        with TemporaryDirectory() as directory:
            database = Path(directory) / "history.sqlite"
            with sqlite3.connect(database) as db:
                db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)")
            initialize(database)
            settings = {"defect": "youtube-dl-1", "scenario": "fixed_false_positive",
                        "budget": 60, "repeats": 2, "methods": ["C", "A"],
                        "requirements": ["Short", "Full"]}
            session, runs = enqueue(database, settings)
            saved, = history(database)
            self.assertEqual(saved["id"], session)
            self.assertEqual(saved["run_id"], runs[0])
            self.assertEqual(saved["settings"], settings)
            self.assertEqual(saved["status"], "Queued")
            self.assertEqual(saved["planned"], 8)
