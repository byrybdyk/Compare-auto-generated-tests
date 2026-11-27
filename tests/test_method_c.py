import unittest

from app.method_c import run_search_pair


class SearchReplayTests(unittest.TestCase):
    def test_budget_edge_retains_counterexample_for_full_fixed_replay(self):
        events = []
        calls = []

        def execute(phase, code, digest, budget, arguments):
            calls.append((phase, budget, arguments))
            if phase == "search":
                return {"status": "TIMEOUT", "duration": budget, "candidate": ["x", {"x": False}]}
            self.assertTrue(any(event["stage"] == "counterexample" for event in events))
            return {"status": "PASS"}

        run_search_pair(lambda context, budget: ("def oracle(): pass", 2),
                        execute, "source", "requirements", 8, events.append)
        self.assertEqual(calls, [("search", 6, None), ("replay", 6, ["x", {"x": False}])])
        self.assertEqual(events[-1]["reproduction"], "NOT_RECHECKED")
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": "UNKNOWN"})

    def test_unstable_buggy_candidate_is_not_confirmed(self):
        events = []
        outcomes = iter([
            {"status": "FAIL", "candidate": ["x"]},
            {"status": "PASS"}, {"status": "PASS"},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(outcomes), "source", "requirements", 8, events.append)
        self.assertEqual(events[-1]["reproduction"], "UNSTABLE")
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_fixed_timeout_leaves_candidate_unverified(self):
        events = []
        outcomes = iter([
            {"status": "FAIL", "candidate": ["x"]},
            {"status": "FAIL"}, {"status": "TIMEOUT"},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(outcomes), "source", "requirements", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})
