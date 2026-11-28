import io
import json
import unittest
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from http.client import IncompleteRead
from unittest.mock import patch

from app.ollama_provider import DIGEST, MODEL, OllamaProvider
from app.codex_provider import GenerationFailure

CODE = "from youtube_dl.utils import match_str\nCHECK = {'id': 'sample', 'arguments': [2], 'preconditions': []}\ndef oracle(value):\n    return value + 1 > value\n"


class Response(io.BytesIO):
    status = 200


class Transport:
    def __init__(self):
        self.calls = []

    def open(self, request, timeout):
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.full_url, body, timeout))
        route = request.full_url.rsplit('/', 1)[1]
        if route == 'version':
            return Response(b'{"version":"0.40.18"}')
        if route == 'tags':
            return Response(json.dumps({'models': [{'name': MODEL, 'digest': DIGEST}]}).encode())
        if route == 'ps':
            return Response(json.dumps({'models': [{'name': MODEL, 'digest': DIGEST, 'context_length': 4096, 'size_vram': 2163568803}]}).encode())
        text = json.dumps({'answer': CODE})
        events = [{'model': MODEL, 'message': {'content': text[:13]}, 'done': False},
                  {'model': MODEL, 'message': {'content': text[13:]}, 'done': False},
                  {'model': MODEL, 'message': {'content': ''}, 'done': True, 'done_reason': 'stop'}]
        return Response(b'\n'.join(json.dumps(e).encode() for e in events) + b'\n')


class OllamaProviderTests(unittest.TestCase):
    def test_container_restarted_after_client_stopped_is_cleanup_proof_without_reload(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Response(b'{"models":[]}') if request.full_url.endswith('/ps') else original(request, timeout)
        provider.opener = transport
        def evidence(instance, started):
            return json.dumps({'schema': 1, 'platform': 'docker', 'observation_valid': True,
                'version': '0.40.18', 'server_alive': True, 'runner_pids': [], 'idle_seconds': 1,
                'observed_at': datetime.now(timezone.utc).isoformat(), 'load_aborted_at': '',
                'instance': instance, 'started_at': started})
        with patch('app.ollama_provider.Path.read_text', side_effect=lambda **_: evidence('new', '2026-11-28T00:00:02+00:00')):
            result = provider.confirm_idle(previous_instance='old', request_stopped_at='2026-11-28T00:00:01+00:00')
        self.assertEqual(result['verification'], 'container_restarted_after_request_stopped')
        for instance, started in [('old', '2026-11-28T00:00:02+00:00'), ('new', '2026-11-28T00:00:00+00:00')]:
            with patch('app.ollama_provider.Path.read_text', side_effect=lambda **_: evidence(instance, started)):
                with self.assertRaises(GenerationFailure):
                    provider.confirm_idle(previous_instance='old', request_stopped_at='2026-11-28T00:00:01+00:00')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_readiness_uses_only_internal_compose_address(self):
        provider = OllamaProvider()
        provider.opener = transport = Transport()
        provider.readiness()
        self.assertTrue(all(url.startswith('http://ollama:11434/') for url, _, _ in transport.calls))

    def test_failed_process_observation_never_confirms_cold_cleanup(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Response(b'{"models":[]}') if request.full_url.endswith('/ps') else original(request, timeout)
        provider.opener = transport
        def evidence(**_):
            return json.dumps({'schema': 1, 'platform': 'docker', 'observation_valid': False,
                'version': '0.40.18', 'server_alive': True, 'runner_pids': [], 'idle_seconds': 1,
                'observed_at': datetime.now(timezone.utc).isoformat(), 'load_aborted_at': '2026-11-28T00:00:01+00:00'})
        with patch('app.ollama_provider.Path.read_text', side_effect=evidence):
            with self.assertRaises(GenerationFailure):
                provider.confirm_idle(cancelled_after='2026-11-28T00:00:00+00:00')

    def test_cold_cleanup_correlates_abort_to_the_cancelled_attempt(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Response(b'{"models":[]}') if request.full_url.endswith('/ps') else original(request, timeout)
        provider.opener = transport
        def evidence(aborted):
            return json.dumps({'schema': 1, 'platform': 'docker', 'observation_valid': True, 'version': '0.40.18', 'server_alive': True,
                'runner_pids': [], 'idle_seconds': 1,
                'observed_at': datetime.now(timezone.utc).isoformat(), 'load_aborted_at': aborted})
        with patch('app.ollama_provider.Path.read_text', side_effect=lambda **_: evidence('2026-11-28T00:00:01+00:00')):
            result = provider.confirm_idle(cancelled_after='2026-11-28T00:00:00+00:00')
        self.assertEqual(result['verification'], 'container_load_abort_and_process_tree')
        with patch('app.ollama_provider.Path.read_text', side_effect=lambda **_: evidence('2026-11-27T00:00:00+00:00')):
            with self.assertRaises(GenerationFailure):
                provider.confirm_idle(cancelled_after='2026-11-28T00:00:00+00:00')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_cold_cleanup_never_loads_model_and_requires_fresh_host_evidence(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Response(b'{"models":[]}') if request.full_url.endswith('/ps') else original(request, timeout)
        provider.opener = transport
        with patch('app.ollama_provider.Path.read_text', side_effect=FileNotFoundError):
            with self.assertRaises(GenerationFailure):
                provider.confirm_idle()
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_cleanup_does_not_accept_slot_recovery_beyond_admitted_five_seconds(self):
        clock = [0.0]
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        def slow_probe(request, timeout):
            if request.full_url.endswith('/chat'):
                clock[0] = 6.0
                return Response(json.dumps({'model': MODEL, 'done': True}).encode())
            return original(request, timeout)
        transport.open = slow_probe
        provider.opener = transport
        with patch('app.ollama_provider.monotonic', lambda: clock[0]):
            with self.assertRaises(GenerationFailure) as error:
                provider.confirm_idle()
        self.assertEqual(error.exception.code, 'CANCELLATION_UNCONFIRMED')

    def test_truncated_http_framing_is_a_typed_incomplete_response(self):
        class Truncated(Response):
            def readline(self, *_args):
                raise IncompleteRead(b'partial chunk', 10)
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Truncated() if request.full_url.endswith('/chat') else original(request, timeout)
        provider.opener = transport
        with self.assertRaises(GenerationFailure) as error:
            provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'INCOMPLETE_RESPONSE')

    def test_resource_pressure_is_not_a_recoverable_quota(self):
        provider = OllamaProvider()
        class Busy:
            def open(self, request, timeout):
                raise HTTPError(request.full_url, 429, 'busy', {}, io.BytesIO(b'{"error":"busy"}'))
        provider.opener = Busy()
        with self.assertRaises(GenerationFailure) as error:
            provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'RESOURCE_EXHAUSTED')

    def test_malformed_readiness_is_a_typed_failure(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        transport.open = lambda request, timeout: Response(b'[]') if request.full_url.endswith('/tags') else original(request, timeout)
        provider.opener = transport
        with self.assertRaises(GenerationFailure) as error:
            provider.readiness()
        self.assertEqual(error.exception.code, 'INVALID_READINESS')

    def test_readiness_consumes_the_same_absolute_generation_budget(self):
        clock = [0.0]
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        def delayed(request, timeout):
            result = original(request, timeout)
            clock[0] += 0.6
            return result
        transport.open = delayed
        provider.opener = transport
        with patch('app.ollama_provider.monotonic', lambda: clock[0]):
            with self.assertRaises(GenerationFailure) as error:
                provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'BUDGET_EXHAUSTED')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_cancelling_a_stalled_real_stream_closes_socket_promptly(self):
        connected = threading.Event()
        disconnected = threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                body = {'version': '0.40.18'} if self.path.endswith('version') else {'models': [{'name': MODEL, 'digest': DIGEST}]}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200)
                self.end_headers()
                self.wfile.flush()
                connected.set()
                self.connection.settimeout(2)
                if self.rfile.read(1) == b'':
                    disconnected.set()
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cancel = threading.Event()
        def trigger():
            connected.wait(2)
            time.sleep(0.05)
            cancel.set()
        threading.Thread(target=trigger, daemon=True).start()
        try:
            with patch('app.ollama_provider.ORIGIN', f'http://127.0.0.1:{server.server_port}'):
                start = time.monotonic()
                with self.assertRaises(GenerationFailure) as error:
                    OllamaProvider().generate({'buggy_code': 'x', 'requirements': 'y'}, 3, 'A', lambda _: None, cancel)
                self.assertEqual(error.exception.code, 'CANCELLED')
                self.assertLess(time.monotonic() - start, 0.5)
                self.assertTrue(disconnected.wait(0.5))
        finally:
            server.shutdown()
            server.server_close()

    def test_changed_digest_is_rejected_before_generation(self):
        transport = Transport()
        original = transport.open
        def changed(request, timeout):
            if request.full_url.endswith('/tags'):
                return Response(json.dumps({'models': [{'name': MODEL, 'digest': 'changed'}]}).encode())
            return original(request, timeout)
        transport.open = changed
        provider = OllamaProvider()
        provider.opener = transport
        with self.assertRaises(GenerationFailure) as error:
            provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'MODEL_MISMATCH')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_rejects_incomplete_stream_and_invalid_artifact(self):
        for stream, reason in [
            (b'{"model":"qwen2.5-coder:3b","message":{"content":"{}"},"done":false}\n', 'INCOMPLETE_RESPONSE'),
            (json.dumps({'model': MODEL, 'message': {'content': '{"answer":"pass"}'}, 'done': True, 'done_reason': 'stop'}).encode(), 'INVALID_RESULT'),
        ]:
            with self.subTest(reason=reason):
                provider = OllamaProvider()
                transport = Transport()
                original = transport.open
                transport.open = lambda request, timeout: Response(stream) if request.full_url.endswith('/chat') else original(request, timeout)
                provider.opener = transport
                with self.assertRaises(GenerationFailure) as error:
                    provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None)
                self.assertEqual(error.exception.code, reason)

    def test_precancelled_request_never_contacts_service(self):
        import threading
        cancel = threading.Event()
        cancel.set()
        provider = OllamaProvider()
        provider.opener = Transport()
        with self.assertRaises(GenerationFailure) as error:
            provider.generate({'buggy_code': 'x', 'requirements': 'y'}, 1, 'A', lambda _: None, cancel)
        self.assertEqual(error.exception.code, 'CANCELLED')
        self.assertEqual(provider.opener.calls, [])

    def test_worker_receives_validated_artifact_and_stream_without_history_or_tools(self):
        transport = Transport()
        provider = OllamaProvider()
        provider.opener = transport
        events = []
        code, used = provider.generate({'buggy_code': 'synthetic', 'requirements': 'adds one'}, 2, 'A', events.append)
        self.assertEqual(code, CODE)
        self.assertGreaterEqual(used, 0)
        self.assertEqual([e['type'] for e in events], ['started', 'delta', 'delta', 'completed'])
        body = next(body for url, body, _ in transport.calls if url.endswith('/chat'))
        self.assertEqual(body['model'], MODEL)
        self.assertNotIn('tools', body)
        self.assertIn('pattern', body['format']['properties']['answer'])
        self.assertEqual(len(body['messages']), 2)
        self.assertIn('synthetic', body['messages'][1]['content'])
        self.assertEqual(events[0]['prompt'], body['messages'][0]['content'])


if __name__ == '__main__':
    unittest.main()
