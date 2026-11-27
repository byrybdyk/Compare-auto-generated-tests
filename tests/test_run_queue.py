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
