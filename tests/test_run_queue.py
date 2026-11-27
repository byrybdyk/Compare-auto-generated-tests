import unittest

from app.run_queue import plan_runs


class RunPlanTests(unittest.TestCase):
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
