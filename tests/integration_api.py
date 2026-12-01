import io
import json
import os
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

BASE = os.environ.get("BENCHMARK_URL", "http://127.0.0.1:8000")


class FixtureApiTests(unittest.TestCase):
    def test_removed_codex_cannot_be_submitted_or_authorized(self):
        requests = [
            (Request(f"{BASE}/api/runs", data=b'{"provider":"Codex","defect":"youtube-dl-1"}',
                     headers={"Content-Type": "application/json"}), 422),
            (Request(f"{BASE}/api/providers/codex"), 404),
            (Request(f"{BASE}/api/providers/codex/login", method="POST"), 405),
        ]
        for request, status in requests:
            with self.subTest(path=request.full_url), self.assertRaises(HTTPError) as response:
                urlopen(request, timeout=5)
            self.assertEqual(response.exception.code, status)

    def run_fixture(self, scenario, defect="score-fixture", method="A"):
        request = Request(
            f"{BASE}/api/runs",
            data=json.dumps({"scenario": scenario, "defect": defect, "methods": [method], "budget": 0.2 if scenario == "timeout" else 15 if method == "C" else 5}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 202)
            run_id = json.load(response)["id"]
            self.run_id = run_id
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
                         ["queued", "generation", "artifact_saved", "buggy", "phase_result", "completed"])
        self.assertEqual(events[0]["provider"], "Mock")
        self.assertIn("assert score", events[2]["code"])
        self.assertEqual(events[-1]["buggy"]["status"], "PASS")
        self.assertIn("Fixture check passed.", events[-1]["buggy"]["logs"])

    def test_pilot_and_mock_zip(self):
        events = self.run_fixture("success", "youtube-dl-1")
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 0})
        self.assertEqual(events[-1]["reproduction"], "REPRODUCED")
        finding = next(event for event in events if event["stage"] == "finding")
        self.assertEqual(finding["check"]["id"], "match-1")
        self.assertEqual(finding["check"]["arguments"], ["enabled", {"enabled": False}])
        self.assertLess(events.index(finding), next(
            index for index, event in enumerate(events) if event["stage"] == "recheck"
        ))
        self.assertEqual(events[-1]["buggy"]["status"], "FAIL")
        self.assertEqual(events[-1]["fixed"]["status"], "PASS")
        with urlopen(f"{BASE}/api/runs/{self.run_id}/export", timeout=5) as response:
            archive = io.BytesIO(response.read())
        with ZipFile(archive) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
            self.assertFalse(manifest["scientific"])
            self.assertEqual(manifest["provider"], "Mock")
            self.assertEqual(json.loads(bundle.read("metrics.json")), {"D": 1, "F": 0})
            self.assertIn(b"def oracle", bundle.read("checks.py"))
            self.assertEqual(json.loads(bundle.read("events.json")), events)

    def test_queued_full_and_short_runs_are_independent_and_ordered(self):
        request = Request(f"{BASE}/api/runs", data=json.dumps({
            "defect": "youtube-dl-1", "budget": 5, "requirements": ["Full", "Short"], "repeats": 2,
        }).encode(), headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            submitted = json.load(response)
        session_url = f"{BASE}/api/sessions/{submitted['session_id']}"
        for _ in range(160):
            with urlopen(session_url, timeout=5) as response:
                runs = json.load(response)["runs"]
            running = [run for run in runs if run["status"] == "RUNNING"]
            self.assertLessEqual(len(running), 1)
            if running:
                self.assertTrue(all(run["status"] == "COMPLETED"
                                    for run in runs[:running[0]["number"] - 1]))
            if all(run["status"] == "COMPLETED" for run in runs):
                break
            time.sleep(0.25)
        else:
            self.fail("Queue did not drain")
        self.assertEqual([run["id"] for run in runs], submitted["run_ids"])
        self.assertEqual([run["number"] for run in runs], [1, 2, 3, 4])
        self.assertEqual([run["settings"]["requirements"][0] for run in runs],
                         ["Full", "Full", "Short", "Short"])
        contexts, generation_sessions, containers = [], [], []
        for run in runs:
            with urlopen(f"{BASE}/api/runs/{run['id']}", timeout=5) as response:
                events = json.load(response)["events"]
            contexts.append(next(event["requirements"] for event in events if event["stage"] == "context"))
            generation_sessions.append(next(event["session_id"] for event in events
                                            if event["stage"] == "generation_session"))
            self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 0})
            containers.extend(events[-1][revision]["container"] for revision in ("buggy", "fixed"))
            with urlopen(f"{BASE}/api/runs/{run['id']}/export", timeout=5) as response:
                archive = io.BytesIO(response.read())
            with ZipFile(archive) as bundle:
                self.assertEqual(json.loads(bundle.read("manifest.json"))["run_id"], run["id"])
                self.assertEqual(json.loads(bundle.read("events.json")), events)
        self.assertEqual(len(set(containers)), 8)
        self.assertEqual(len(set(generation_sessions)), 4)
        self.assertEqual(contexts[0], contexts[1])
        self.assertEqual(contexts[2], contexts[3])
        self.assertNotEqual(contexts[0], contexts[2])

    def test_method_c_replays_same_artifact_without_second_generation(self):
        events = self.run_fixture("success", "youtube-dl-1", "C")
        candidates = [event for event in events if event["stage"] == "counterexample"]
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        replay = next(event for event in events if event["stage"] == "replay")
        self.assertEqual(candidate["check"]["id"], "match-search")
        self.assertEqual(candidate["check"]["preconditions"], [])
        self.assertEqual(candidate["arguments"], ["enabled", {"enabled": False}])
        self.assertEqual(candidate["arguments"], replay["arguments"])
        self.assertEqual(candidate["artifact_sha256"], replay["artifact_sha256"])
        self.assertEqual(sum(event["stage"] == "generation_session" for event in events), 1)
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 0})
        self.assertTrue(events[-1]["replay_completed"])
        self.assertTrue(events[-1]["exploration_completed"])

    def test_method_c_exploration_can_find_fixed_only_failure(self):
        events = self.run_fixture("fixed_false_positive", "youtube-dl-1", "C")
        self.assertEqual(events[-1]["metrics"], {"D": 1, "F": 1})
        self.assertEqual(next(event for event in events if event["stage"] == "replay")["arguments"],
                         ["enabled", {"enabled": False}])
        self.assertEqual(next(event for event in events if event["stage"] == "exploration_finding")["arguments"],
                         ["enabled", {"enabled": True}])
        self.assertEqual(events[-1]["exploration_rechecks"][0]["reproduction"], "REPRODUCED")

    def test_invalid_code(self):
        events = self.run_fixture("invalid")
        self.assertEqual(events[-1], {"stage": "completed", "reason": "GENERATION_FAILED"})

    def test_timed_out_generation(self):
        events = self.run_fixture("timeout")
        self.assertEqual(events[-1], {"stage": "completed", "reason": "BUDGET_EXHAUSTED"})

if __name__ == "__main__":
    unittest.main()
