"""Opt-in live #9 acceptance. Each method starts one real Codex generation."""

import json
import time
import unittest
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def request(path, body=None):
    operation = Request(
        BASE + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(operation, timeout=15) as response:
        return json.load(response)


class LiveCodexTests(unittest.TestCase):
    def test_runs_each_method_with_a_fresh_pinned_codex_session(self):
        self.assertEqual(request("/api/providers/codex"), {"ready": True, "model": "gpt-6.2-sol"})
        sessions = []
        for method in ("A", "C"):
            submitted = request("/api/runs", {
                "defect": "youtube-dl-1", "provider": "Codex", "methods": [method], "budget": 120,
            })
            deadline = time.monotonic() + 260
            while time.monotonic() < deadline:
                events = request(f"/api/runs/{submitted['id']}")["events"]
                if events[-1]["stage"] == "completed":
                    break
                time.sleep(0.5)
            else:
                self.fail(f"Method {method} did not finish within the acceptance bound")
            self.assertEqual(events[0]["provider"], "Codex")
            generation = [event["event"] for event in events if event["stage"] == "generation_event"]
            self.assertEqual(generation[0], {"type": "started", "model": "gpt-6.2-sol"})
            self.assertTrue(any(event["type"] == "delta" for event in generation))
            self.assertEqual(generation[-1]["type"], "completed")
            self.assertEqual(sum(event["stage"] == "generation_session" for event in events), 1)
            sessions.append(next(event["session_id"] for event in events
                                 if event["stage"] == "generation_session"))
            result = events[-1]
            self.assertIn(result.get("buggy", {}).get("status"), {"PASS", "FAIL", "TIMEOUT"})
            self.assertIn("metrics", result)
            if method == "A":
                self.assertIn(result.get("fixed", {}).get("status"), {"PASS", "FAIL", "TIMEOUT"})
            else:
                self.assertTrue(result.get("replay_completed"))
                exploration = result.get("exploration", {})
                self.assertIn(exploration.get("status"), {"PASS", "FAIL", "TIMEOUT"})
                self.assertGreater(exploration.get("completed_checks", 0), 0)
        self.assertEqual(len(set(sessions)), 2)


if __name__ == "__main__":
    unittest.main()
