import unittest
import io
import json
from uuid import uuid4
from unittest.mock import patch

from app.codex_provider import CodexProvider, GenerationFailure, consume_events


class CodexProviderTests(unittest.TestCase):
    def test_interrupt_waits_for_process_finish_not_only_acceptance_or_terminal_event(self):
        provider = object.__new__(CodexProvider)
        identifier = uuid4().hex
        states = iter([
            {'id': identifier, 'started': True, 'terminal': False, 'finished': False},
            {'id': identifier, 'started': True, 'terminal': True, 'finished': False},
            {'id': identifier, 'started': True, 'terminal': True, 'finished': True},
        ])
        calls = []
        def request(route, _budget, data=None):
            calls.append(route)
            return io.BytesIO(json.dumps(next(states) if route.endswith('/state') else {'accepted': True}).encode())
        provider.request = request
        provider.interrupt_generation(identifier)
        self.assertEqual(sum(route.endswith('/state') for route in calls), 3)
        self.assertEqual(sum(route.endswith('/interrupt') for route in calls), 1)

    def test_keeps_streamed_events_and_returns_the_artifact(self):
        published = []
        result = consume_events([
            b'{"type":"started","model":"gpt-6.2-sol"}',
            b'{"type":"delta","text":"partial"}',
            b'{"type":"completed","result":{"answer":"check"}}',
        ], published.append)
        self.assertEqual(result, "check")
        self.assertEqual([event["type"] for event in published], ["started", "delta", "completed"])

    def test_rejects_a_different_model_and_incomplete_stream(self):
        for lines, code in [
            ([b'{"type":"started","model":"some-other-model"}'], "MODEL_MISMATCH"),
            ([b'{"type":"started","model":"gpt-6.2-sol"}'], "INCOMPLETE_RESPONSE"),
            ([b'{"type":"error","code":"AUTH_REQUIRED"}'], "AUTH_REQUIRED"),
        ]:
            with self.subTest(code=code), self.assertRaises(GenerationFailure) as error:
                consume_events(lines, lambda _: None)
            self.assertEqual(error.exception.code, code)

    def test_elapsed_budget_classifies_late_request_failure_as_timeout(self):
        provider = object.__new__(CodexProvider)
        elapsed = 0.0

        def request(*_args):
            nonlocal elapsed
            elapsed = 2.0
            raise GenerationFailure("SERVICE_UNAVAILABLE")

        provider.request = request
        with patch("app.codex_provider.monotonic", lambda: elapsed):
            with self.assertRaises(GenerationFailure) as error:
                provider.generate({"buggy_code": "fixture", "requirements": "fixture"}, 1.0, "A", lambda _: None)
        self.assertEqual(error.exception.code, "BUDGET_EXHAUSTED")
