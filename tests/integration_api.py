import json
import os
import time
import unittest
from urllib.request import Request, urlopen

BASE = os.environ.get("BENCHMARK_URL", "http://127.0.0.1:8000")


class FixtureApiTests(unittest.TestCase):
    def run_fixture(self, scenario):
        request = Request(
            f"{BASE}/api/runs",
            data=json.dumps({"scenario": scenario, "budget": 0.2 if scenario == "timeout" else 5}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 202)
            run_id = json.load(response)["id"]
        for _ in range(60):
            with urlopen(f"{BASE}/api/runs/{run_id}", timeout=5) as response:
                events = json.load(response)["events"]
            if events[-1]["stage"] == "completed":
                return events
            time.sleep(0.25)
        self.fail("Run never finished")

    def test_success(self):
        events = self.run_fixture("success")
        self.assertEqual([event["stage"] for event in events],
                         ["queued", "generation", "buggy", "completed"])
        self.assertEqual(events[0]["provider"], "Mock")
        self.assertIn("assert score", events[2]["code"])
        self.assertEqual(events[-1]["buggy"]["status"], "PASS")
        self.assertIn("Fixture check passed.", events[-1]["buggy"]["logs"])

    def test_invalid_code(self):
        events = self.run_fixture("invalid")
        self.assertEqual(events[-1], {"stage": "completed", "reason": "GENERATION_FAILED"})

    def test_timed_out_generation(self):
        events = self.run_fixture("timeout")
        self.assertEqual(events[-1], {"stage": "completed", "reason": "BUDGET_EXHAUSTED"})

if __name__ == "__main__":
    unittest.main()
