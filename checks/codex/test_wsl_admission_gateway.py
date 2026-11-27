import sys
import unittest

from wsl_admission_gateway import Job, parse_request, readiness_result


class GatewayRequestTests(unittest.TestCase):
    def test_preserves_only_admitted_text_and_duration(self):
        raw = b'{"context":"synthetic input","requirements":"describe it","budget_ms":1000}'
        self.assertEqual(parse_request(raw), {
            "context": "synthetic input", "requirements": "describe it", "budget_ms": 1000,
        })

    def test_rejects_provider_model_paths_and_extra_inputs(self):
        for key in ("model", "provider", "cwd", "fixed", "patch"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_request(
                    b'{"context":"a","requirements":"b","budget_ms":1000,"'
                    + key.encode() + b'":"not allowed"}'
                )

    def test_rejects_invalid_budget_and_empty_context(self):
        for raw in (
            b'{"context":"a","requirements":"b","budget_ms":true}',
            b'{"context":"a","requirements":"b","budget_ms":2147483648}',
            b'{"context":"","requirements":"b","budget_ms":1000}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_request(raw)

    def test_supervisor_bounds_deadline_during_startup(self):
        job = Job({"budget_ms": 100}, [sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertEqual(list(job.stream()), [{"type": "error", "code": "BUDGET_EXHAUSTED"}])
        with job.lock:
            self.assertTrue(job.lock.wait_for(lambda: job.finished, timeout=3))

    def test_readiness_reports_auth_required_and_service_failure_separately(self):
        self.assertEqual(readiness_result(1, '{"type":"error","code":"AUTH_REQUIRED"}'),
                         (503, {"code": "AUTH_REQUIRED"}))
        self.assertEqual(readiness_result(1, "unable to start"),
                         (503, {"code": "SERVICE_UNAVAILABLE"}))
        self.assertEqual(readiness_result(0, '{"type":"ready","model":"gpt-6.2-sol"}'),
                         (200, {"status": "ready", "model": "gpt-6.2-sol"}))
