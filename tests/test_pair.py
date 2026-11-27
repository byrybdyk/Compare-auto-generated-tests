import unittest
from hashlib import sha256

from app.method_a import run_pair


class PairTests(unittest.TestCase):
    def test_records_findings_before_repetition_and_transfers_unchanged(self):
        events = []
        calls = []

        def execute(revision, code, digest, budget):
            self.assertEqual(code, "assert check(3)")
            self.assertEqual(digest, sha256(b"assert check(3)").hexdigest())
            if revision == "buggy" and calls:
                self.assertEqual(events[-1]["stage"], "finding")
            calls.append(revision)
            return {"status": "FAIL" if revision == "buggy" else "PASS"}

        run_pair(lambda context, budget: ("assert check(3)", 2),
                 execute, "source", "contract", 8, events.append)
        self.assertEqual(calls, ["buggy", "buggy", "fixed"])
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 0})
        self.assertEqual(events[-1]["reproduction"], "REPRODUCED")

    def test_unstable_buggy_failure_is_unknown(self):
        events = []
        outcomes = iter(["FAIL", "PASS", "PASS"])
        run_pair(lambda context, budget: ("assert check(3)", 2),
                 lambda *args: {"status": next(outcomes)},
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["reproduction"], "UNSTABLE")
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": 0})

    def test_fixed_infrastructure_failure_leaves_candidate_unknown(self):
        events = []
        outcomes = iter(["FAIL", "FAIL", "INFRASTRUCTURE_ERROR"])
        run_pair(lambda context, budget: ("assert check(3)", 2),
                 lambda *args: {"status": next(outcomes)},
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_generation_timeout_records_d_zero_and_f_unknown(self):
        events = []
        run_pair(lambda context, budget: ("", budget),
                 lambda *args: self.fail("Runner called"),
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": 0, "F": "UNKNOWN"})

    def test_repeat_respects_remaining_buggy_budget_and_fixed_has_full_share(self):
        events = []
        calls = []

        def execute(revision, code, digest, budget):
            calls.append((revision, budget))
            if revision == "buggy":
                return {"status": "FAIL", "duration": 6}
            return {"status": "PASS", "duration": 1}

        run_pair(lambda context, budget: ("assert check(3)", 2), execute,
                 "source", "contract", 8, events.append)
        self.assertEqual(calls, [("buggy", 6), ("fixed", 6)])
        self.assertEqual(events[-1]["reproduction"], "NOT_RECHECKED")
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 0})

    def test_incompatible_transfer_is_unknown(self):
        events = []
        outcomes = iter(["FAIL", "FAIL", "INCOMPATIBLE"])
        run_pair(lambda context, budget: ("assert check(3)", 2),
                 lambda *args: {"status": next(outcomes)},
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})

    def test_reproduced_fixed_failure_counts_towards_f(self):
        events = []
        outcomes = iter(["PASS", "FAIL", "FAIL"])
        run_pair(lambda context, budget: ("assert check(3)", 2),
                 lambda *args: {"status": next(outcomes)},
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": 0, "F": 1})

    def test_unstable_fixed_candidate_leaves_both_metrics_unknown(self):
        events = []
        outcomes = iter(["FAIL", "FAIL", "FAIL", "PASS"])
        run_pair(lambda context, budget: ("assert check(3)", 2),
                 lambda *args: {"status": next(outcomes)},
                 "source", "contract", 8, events.append)
        self.assertEqual(events[-1]["metrics"], {"D": "UNKNOWN", "F": "UNKNOWN"})
