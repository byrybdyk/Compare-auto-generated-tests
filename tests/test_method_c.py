import unittest

from app.method_c import run_search_pair


class SearchReplayTests(unittest.TestCase):
    def test_budget_edge_retains_counterexample_for_full_fixed_replay(self):
        events = []
        calls = []

        def execute(phase, code, digest, budget, arguments):
            calls.append((phase, budget, arguments))
            if phase == "search":
                return {"status": "TIMEOUT", "duration": budget, "candidates": [["x", {"x": False}]]}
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
            {"status": "FAIL", "candidates": [["x"]]},
            {"status": "PASS"}, {"status": "PASS"},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(outcomes), "source", "requirements", 8, events.append)
        self.assertEqual(events[-1]["reproduction"], "UNSTABLE")
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_fixed_timeout_leaves_candidate_unverified(self):
        events = []
        outcomes = iter([
            {"status": "FAIL", "candidates": [["x"]]},
            {"status": "FAIL"}, {"status": "TIMEOUT"},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(outcomes), "source", "requirements", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_replays_each_preserved_candidate_until_fixed_budget_ends(self):
        events = []
        calls = []

        def execute(phase, code, digest, budget, arguments):
            calls.append((phase, budget, arguments))
            if phase == "search":
                return {"status": "TIMEOUT", "duration": budget, "candidates": [[3], [2], [1]]}
            if arguments == [3]:
                return {"status": "PASS", "duration": 2}
            return {"status": "TIMEOUT", "duration": budget}

        run_search_pair(lambda context, budget: ("def oracle(): pass", 2),
                        execute, "source", "requirements", 8, events.append)
        self.assertEqual(calls, [("search", 6, None), ("replay", 6, [3]), ("replay", 4, [2])])
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": "UNKNOWN"})
        self.assertFalse(events[-1]["replay_completed"])
        self.assertEqual(events[-1]["replays"][2]["result"]["status"], "NOT_RUN")

    def test_candidates_preserved_during_delivery_error_do_not_confirm_detection(self):
        events = []
        results = iter([
            {"status": "INFRASTRUCTURE_ERROR", "duration": 8, "candidates": [[3]]},
            {"status": "PASS"},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(results), "source", "requirements", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_exploration_uses_remaining_fixed_budget_and_can_find_a_false_positive(self):
        events = []
        calls = []

        def execute(phase, code, digest, budget, arguments):
            calls.append((phase, budget, arguments))
            return {
                "search": {"status": "FAIL", "duration": 6, "candidates": [[1]]},
                "replay": {"status": "PASS", "duration": 2},
                "explore": {"status": "FAIL", "duration": 4, "completed_checks": 1, "candidates": [[2]]},
            }[phase]

        run_search_pair(lambda context, budget: ("def oracle(): pass", 2),
                        execute, "source", "requirements", 8, events.append, explore=True)
        self.assertEqual(calls, [("search", 6, None), ("replay", 6, [1]), ("explore", 4, None)])
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 1})
        self.assertTrue(events[-1]["exploration_completed"])

    def test_replay_exhaustion_skips_exploration(self):
        events = []
        results = iter([
            {"status": "TIMEOUT", "duration": 8, "candidates": [[1]]},
            {"status": "PASS", "duration": 8},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(results), "source", "requirements", 8,
                        events.append, explore=True)
        self.assertFalse(events[-1]["exploration_completed"])
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": "UNKNOWN"})

    def test_no_candidates_gives_exploration_full_fixed_budget(self):
        for checks, expected in [(0, "UNKNOWN"), (2, 0)]:
            with self.subTest(checks=checks):
                events = []
                calls = []

                def execute(phase, code, digest, budget, arguments):
                    calls.append((phase, budget))
                    if phase == "search":
                        return {"status": "PASS", "duration": 2}
                    return {"status": "TIMEOUT", "duration": 6, "completed_checks": checks}

                run_search_pair(lambda context, budget: ("def oracle(): pass", 2),
                                execute, "source", "requirements", 8, events.append, explore=True)
                self.assertEqual(calls, [("search", 6), ("explore", 6)])
                self.assertEqual(events[-1]["metrics"], {"D": 0, "F": expected})

    def test_confirmed_exploration_failure_survives_infrastructure_interruption(self):
        events = []
        results = iter([
            {"status": "PASS", "duration": 1},
            {"status": "INFRASTRUCTURE_ERROR", "duration": 2,
             "completed_checks": 1, "candidates": [[2]]},
            {"status": "FAIL", "duration": 1},
        ])
        run_search_pair(lambda context, budget: ("def oracle(): pass", 0),
                        lambda *args: next(results), "source", "requirements", 8,
                        events.append, explore=True)
        self.assertEqual(events[-1]["metrics"], {"D": 0, "F": 1})
        self.assertFalse(events[-1]["exploration_completed"])
