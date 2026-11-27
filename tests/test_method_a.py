import unittest

from app.method_a import run_buggy


class BuggyRunTests(unittest.TestCase):
    def test_records_success_with_remaining_budget_and_allowed_context(self):
        events = []

        def generate(context, budget):
            self.assertEqual(context, {"buggy_code": "source", "requirements": "contract"})
            self.assertEqual(budget, 8)
            return "assert check(3)", 2

        def execute(code, budget):
            self.assertEqual(code, "assert check(3)")
            self.assertEqual(budget, 6)
            return {"status": "PASS", "logs": "ok"}

        run_buggy(generate, execute, "source", "contract", 8, events.append)
        self.assertEqual(events, [
            {"stage": "generation", "budget": 8},
            {"stage": "buggy", "budget": 6, "code": "assert check(3)", "generation_seconds": 2},
            {"stage": "completed", "buggy": {"status": "PASS", "logs": "ok"}},
        ])

    def test_generation_timeout_skips_buggy(self):
        events = []

        def unexpected_execute(code, budget):
            self.fail("Buggy must not start once the generation budget is exhausted")

        run_buggy(lambda context, budget: ("assert False", budget),
                  unexpected_execute, "source", "contract", 8, events.append)
        self.assertEqual(events[-1], {"stage": "completed", "reason": "BUDGET_EXHAUSTED"})

    def test_invalid_python_skips_buggy(self):
        events = []

        def unexpected_execute(code, budget):
            self.fail("Invalid Python must not reach the runner")

        run_buggy(lambda context, budget: ("assert (", 1),
                  unexpected_execute, "source", "contract", 8, events.append)
        self.assertEqual(events[-1], {"stage": "completed", "reason": "GENERATION_FAILED"})
