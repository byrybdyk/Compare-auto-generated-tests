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

from app.ollama_provider import DIGEST, MODEL, OllamaConfiguration, OllamaProvider
from app.ollama_technical import COMPACT_PROMPT, OllamaTechnicalProvider
from app.protocol_v2 import ACCUMULATED_PROMPT, Target, build_artifact, read_artifact
from app.codex_provider import GenerationFailure

CONTEXT = {'buggy_code': 'def identity(value): return value', 'requirements': 'Return the supplied value.',
           'interface': {'module': 'fixture', 'name': 'identity', 'signature': '(value)'}}
A_RESULT = {'checks': [{'id': 'case', 'args': [2], 'kwargs': {}, 'preconditions': [], 'oracle': 'check'}],
            'source': 'from fixture import identity\ndef check(value): return identity(value) == value\n'}
C_RESULT = {'checks': [{'id': 'property', 'preconditions': [], 'oracle': 'check', 'strategy': 'strategy'}],
            'source': 'from fixture import identity\ndef check(value): return identity(value) == value\n'
                      'def strategy():\n'
                      '    from hypothesis import strategies as st\n'
                      '    return st.integers().map(lambda n: {"args": [n], "kwargs": {}})\n'}


class Response(io.BytesIO):
    status = 200


class Transport:
    def __init__(self, result=A_RESULT):
        self.calls = []
        self.result = result
        self.loaded = True

    def open(self, request, timeout):
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.full_url, body, timeout))
        route = request.full_url.rsplit('/', 1)[1]
        if route == 'version':
            return Response(b'{"version":"0.40.18"}')
        if route == 'tags':
            return Response(json.dumps({'models': [{'name': MODEL, 'digest': DIGEST}]}).encode())
        if route == 'generate':
            self.loaded = False
            return Response(b'{"done":true,"done_reason":"unload"}')
        if route == 'ps':
            if not self.loaded:
                return Response(b'{"models":[]}')
            return Response(json.dumps({'models': [{'name': MODEL, 'digest': DIGEST, 'context_length': 4096, 'size_vram': 2163568803}]}).encode())
        self.loaded = True
        text = json.dumps(self.result)
        events = [{'model': MODEL, 'message': {'content': part}, 'done': False}
                  for part in ([text[:13]] + [text[i:i + 8192] for i in range(13, len(text), 8192)])]
        events.append({'model': MODEL, 'message': {'content': ''}, 'done': True, 'done_reason': 'stop'})
        return Response(b'\n'.join(json.dumps(e).encode() for e in events) + b'\n')


class OllamaProviderTests(unittest.TestCase):
    def test_compact_examples_follow_checks4_without_changing_the_default(self):
        baseline = OllamaTechnicalProvider(OllamaConfiguration())
        compact = OllamaTechnicalProvider(OllamaConfiguration(), compact=True)
        self.assertEqual(baseline.prompt_version, ACCUMULATED_PROMPT)
        self.assertEqual(compact.prompt_version, COMPACT_PROMPT)
        for method in ('A', 'C'):
            with self.subTest(method=method):
                example = json.loads(compact.prompts[method].split('Example: ')[-1])
                code = build_artifact(example, method, Target('sample_target', 'offset', '(value)'),
                                      artifact_version=compact.artifact_version)
                self.assertEqual(read_artifact(code)['version'], 'checks-4')

    def test_technical_profile_builds_large_checks4_artifacts_with_unchanged_prompts(self):
        source = C_RESULT['source'] + 'def another(value): return identity(value) == value\n'
        properties = [C_RESULT['checks'][0], {**C_RESULT['checks'][0], 'id': 'another', 'oracle': 'another',
                                             'strategy': 'another_strategy'}]
        source += 'def another_strategy(): return strategy()\n' + '# ' + 'x' * 17000 + '\n'
        for method, result in (
            ('C', {'checks': properties, 'source': source}),
            ('A', {'checks': [{**A_RESULT['checks'][0], 'args': [{'$tuple': [1, {'$dict': [['x', 2]]}]}]}],
                   'source': A_RESULT['source']}),
        ):
            with self.subTest(method=method):
                provider = OllamaTechnicalProvider(OllamaConfiguration(), warm=True)
                transport = Transport(result)
                original = transport.open
                transport.open = lambda request, timeout: (
                    Response(b'{"version":"0.40.21"}') if request.full_url.endswith('/version')
                    else original(request, timeout))
                provider.opener = transport
                events = []
                artifact, _ = provider.generate(CONTEXT, 2, method, events.append)
                request = next(event for event in events if event['type'] == 'request')
                self.assertEqual(request['prompt_version'], 'universal-4')
                self.assertEqual(request['body']['messages'][0]['content'], provider.prompts[method])
                self.assertNotIn('maxItems', request['body']['format']['properties']['checks'])
                self.assertFalse(request['body']['think'])
                self.assertFalse(request['body']['truncate'])
                self.assertFalse(request['body']['shift'])
                self.assertIn('checks-4', artifact)
                self.assertTrue(artifact.endswith(result['source']))
                self.assertEqual(sum(event['type'] == 'response_line' for event in events),
                                 sum(event['type'] == 'delta' for event in events) + 1)
                self.assertFalse(any(url.endswith('/generate') for url, _, _ in transport.calls))

    def test_explicit_context_and_output_limits_reach_chat_and_validate_runtime(self):
        context = 8192
        provider = OllamaProvider(OllamaConfiguration(MODEL, DIGEST, context, 2048))
        transport = Transport()
        original = transport.open

        def runtime(request, timeout):
            response = original(request, timeout)
            if request.full_url.endswith('/ps') and transport.loaded:
                body = json.loads(response.read())
                body['models'][0]['context_length'] = context
                return Response(json.dumps(body).encode())
            return response

        transport.open = runtime
        provider.opener = transport
        events = []
        provider.generate(CONTEXT, 3, 'A', events.append)
        request = next(event['body'] for event in events if event['type'] == 'request')
        self.assertEqual((request['options']['num_ctx'], request['options']['num_predict']), (8192, 2048))
        self.assertEqual(events[-1]['runtime']['context_length'], 8192)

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
            provider.generate(CONTEXT, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'INCOMPLETE_RESPONSE')

    def test_resource_pressure_is_not_a_recoverable_quota(self):
        provider = OllamaProvider()
        class Busy:
            def open(self, request, timeout):
                raise HTTPError(request.full_url, 429, 'busy', {}, io.BytesIO(b'{"error":"busy"}'))
        provider.opener = Busy()
        with self.assertRaises(GenerationFailure) as error:
            provider.generate(CONTEXT, 1, 'A', lambda _: None)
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
                provider.generate(CONTEXT, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'BUDGET_EXHAUSTED')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_cancelling_a_stalled_real_stream_closes_socket_promptly(self):
        connected = threading.Event()
        disconnected = threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                body = {'version': '0.40.18'} if self.path.endswith('version') else {
                    'models': [] if self.path.endswith('/ps') else [{'name': MODEL, 'digest': DIGEST}]
                }
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200)
                self.end_headers()
                if self.path.endswith('/generate'):
                    self.wfile.write(b'{"done":true,"done_reason":"unload"}')
                    return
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
                    OllamaProvider().generate(CONTEXT, 3, 'A', lambda _: None, cancel)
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
            provider.generate(CONTEXT, 1, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'MODEL_MISMATCH')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_rejects_incomplete_stream_and_invalid_artifact(self):
        for stream, reason in [
            (b'{"model":"qwen2.5-coder:3b","message":{"content":"{}"},"done":false}\n', 'INCOMPLETE_RESPONSE'),
            (json.dumps({'model': MODEL, 'message': {'content': '{"answer":"pass"}'}, 'done': True, 'done_reason': 'stop'}).encode(), 'ARTIFACT_CONTRACT'),
            (json.dumps({'model': MODEL, 'message': {'content': json.dumps(A_RESULT)}, 'done': True,
                         'done_reason': 'length'}).encode(), 'OUTPUT_LIMIT_EXCEEDED'),
        ]:
            with self.subTest(reason=reason):
                provider = OllamaProvider()
                transport = Transport()
                original = transport.open
                transport.open = lambda request, timeout: Response(stream) if request.full_url.endswith('/chat') else original(request, timeout)
                provider.opener = transport
                with self.assertRaises(GenerationFailure) as error:
                    provider.generate(CONTEXT, 1, 'A', lambda _: None)
                self.assertEqual(error.exception.code, reason)

    def test_precancelled_request_never_contacts_service(self):
        import threading
        cancel = threading.Event()
        cancel.set()
        provider = OllamaProvider()
        provider.opener = Transport()
        with self.assertRaises(GenerationFailure) as error:
            provider.generate(CONTEXT, 1, 'A', lambda _: None, cancel)
        self.assertEqual(error.exception.code, 'CANCELLED')
        self.assertEqual(provider.opener.calls, [])

    def test_worker_receives_validated_artifact_and_stream_without_history_or_tools(self):
        transport = Transport()
        provider = OllamaProvider()
        provider.opener = transport
        events = []
        code, used = provider.generate(CONTEXT, 2, 'A', events.append)
        self.assertTrue(code.endswith(A_RESULT['source']))
        self.assertGreaterEqual(used, 0)
        self.assertEqual([e['type'] for e in events], ['started', 'request', 'delta', 'delta', 'response_terminal', 'completed'])
        body = next(body for url, body, _ in transport.calls if url.endswith('/chat'))
        self.assertEqual([url.rsplit('/', 1)[-1] for url, _, _ in transport.calls],
                         ['version', 'tags', 'generate', 'ps', 'chat', 'ps'])
        self.assertEqual(transport.calls[2][1], {'model': MODEL, 'keep_alive': 0})
        self.assertTrue(events[0]['cache_reset']['model_unloaded'])
        self.assertEqual(body['model'], MODEL)
        self.assertNotIn('tools', body)
        self.assertEqual(body['format']['required'], ['checks', 'source'])
        self.assertEqual(len(body['messages']), 2)
        self.assertEqual(json.loads(body['messages'][1]['content']), CONTEXT)
        self.assertEqual(events[0]['prompt'], body['messages'][0]['content'])
        self.assertEqual(events[-1]['result'], A_RESULT)

    def test_generation_waits_for_the_model_to_unload(self):
        provider = OllamaProvider()
        transport = Transport()
        original = transport.open
        def loaded_once(request, timeout):
            if request.full_url.endswith('/ps') and not transport.loaded:
                transport.loaded = True
                try:
                    return original(request, timeout)
                finally:
                    transport.loaded = False
            return original(request, timeout)
        transport.open = loaded_once
        provider.opener = transport
        with self.assertRaises(GenerationFailure) as error:
            provider.generate(CONTEXT, 0.3, 'A', lambda _: None)
        self.assertEqual(error.exception.code, 'BUDGET_EXHAUSTED')
        self.assertFalse(any(url.endswith('/chat') for url, _, _ in transport.calls))

    def test_a_rejects_statements_and_an_oracle_using_the_target_as_its_own_reference(self):
        for oracle in ('def check(value):\n    if', 'def check(value): return identity(value)'):
            with self.subTest(oracle=oracle):
                provider = OllamaProvider()
                provider.opener = Transport({**A_RESULT, 'source': 'from fixture import identity\n' + oracle})
                with self.assertRaises(GenerationFailure) as error:
                    provider.generate(CONTEXT, 2, 'A', lambda _: None)
                self.assertEqual(error.exception.code, 'ARTIFACT_CONTRACT')

    def test_c_keeps_python_source_and_explains_hypothesis_dictionary_arguments(self):
        provider = OllamaProvider()
        provider.opener = Transport(C_RESULT)
        events = []
        code, _ = provider.generate(CONTEXT, 2, 'C', events.append)
        self.assertTrue(code.endswith(C_RESULT['source']))
        self.assertIn('def strategy()', events[0]['prompt'])


if __name__ == '__main__':
    unittest.main()
