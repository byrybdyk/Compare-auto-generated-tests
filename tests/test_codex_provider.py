import unittest
import io
import json
import threading
from uuid import uuid4
from unittest.mock import patch

from app.codex_provider import MODEL, CodexProvider, GenerationFailure, consume_events
from app.protocol_v2 import ACCUMULATED_PROMPTS, ACCUMULATED_PROTOCOL, PROMPTS, read_artifact


class CodexProviderTests(unittest.TestCase):
    def generate_checks4(self, method, answer, events):
        context = {'buggy_code': 'def identity(value): return value',
                   'requirements': 'Return the supplied value.',
                   'interface': {'module': 'fixture', 'name': 'identity', 'signature': '(value)'}}
        provider = object.__new__(CodexProvider)

        def request(route, _budget, data=None):
            if route == '/v1/generations':
                return io.BytesIO(json.dumps({'id': data['generation_id']}).encode())
            stream = [{'type': 'started', 'model': MODEL},
                      {'type': 'completed', 'result': {'answer': answer}}]
            return io.BytesIO('\n'.join(map(json.dumps, stream)).encode())

        provider.request = request
        return provider.generate(context, 1, method, events.append, versioned=True, protocol=ACCUMULATED_PROTOCOL)[0]

    def test_checks4_distinguishes_the_two_archived_answer_parse_errors(self):
        # Minimal fragments matching the two C/Short failures, through the historical answer envelope.
        cases = [
            (r"""{"source":"re.fullmatch(r'height\s*', expression)"}""", 'Invalid \\escape', 32),
            (r"""{"source":"quote = draw(st.sampled_from(['\"', "'"]))"}""", "Expecting ',' delimiter", 48),
        ]
        for answer, message, position in cases:
            with self.subTest(message=message):
                events = []
                with self.assertRaises(GenerationFailure) as error:
                    self.generate_checks4('C', answer, events)
                self.assertEqual(error.exception.code, 'ARTIFACT_CONTRACT')
                self.assertEqual(error.exception.evidence, {
                    'stage': 'answer_json', 'code': 'INVALID_ANSWER_JSON', 'path': '$.answer',
                    'line': 1, 'column': position + 1, 'position': position,
                })
                self.assertEqual(events[-2]['result']['answer'].encode(), answer.encode())
                self.assertIn(message, events[-1]['detail'])
                self.assertEqual(events[-1]['stage'], 'answer_json')

    def test_checks4_round_trip_and_schema_rejection_for_both_methods(self):
        source = (
            'from fixture import identity\n'
            'import re\n\n'
            'def oracle(value):\n'
            '    pattern = r"\\w+\\s+\'word\'"\n'
            '    return identity(value) == value and bool(re.fullmatch(pattern, value))\n'
            'def strategy():\n'
            '    from hypothesis import strategies as st\n'
            '    return st.just({"args": ["text \'word\'"], "kwargs": {}})\n'
            '# Unicode: \u2603\n'
        ).replace('\n', '\r\n')
        for method in ('A', 'C'):
            check = {'id': 'case', 'oracle': 'oracle', 'preconditions': []}
            if method == 'A':
                check.update(args=["text 'word'"], kwargs={})
                invalid = {**check, 'args': {'type': 'invalid'}}
            else:
                check['strategy'] = 'strategy'
                invalid = {**check, 'strategy': 'missing'}
            for entry in (check, invalid):
                with self.subTest(method=method, valid=entry is check):
                    events = []
                    answer = '\n ' + json.dumps({'source': source, 'checks': [entry]}, ensure_ascii=False) + ' \t'
                    if entry is check:
                        code = self.generate_checks4(method, answer, events)
                        self.assertEqual(read_artifact(code)['checks'], [check])
                        self.assertEqual(code.split('\n', 2)[2].encode(), source.encode())
                    else:
                        with self.assertRaises(GenerationFailure) as error:
                            self.generate_checks4(method, answer, events)
                        self.assertEqual(error.exception.code, 'ARTIFACT_CONTRACT')
                        self.assertEqual(error.exception.evidence, {
                            'stage': 'checks-4', 'code': 'ARTIFACT_CONTRACT',
                        })
                        self.assertEqual(events[-1]['stage'], 'checks-4')
                    self.assertEqual(next(event['result']['answer'] for event in events
                                          if event['type'] == 'completed').encode(), answer.encode())

    def test_versioned_answer_uses_the_shared_contract(self):
        context = {'buggy_code': 'def inc(n, *, step=1): return n',
                   'requirements': 'Add step to n.',
                   'interface': {'module': 'example', 'name': 'inc', 'signature': '(n, *, step=1)'}}
        protocols = [(None, PROMPTS, 'universal-2', 'checks-2'),
                     (ACCUMULATED_PROTOCOL, ACCUMULATED_PROMPTS, 'universal-4', 'checks-4')]
        for protocol, prompts, prompt_version, artifact_version in protocols:
            for method in ('A', 'C'):
                with self.subTest(method=method, protocol=protocol):
                    provider = object.__new__(CodexProvider)
                    events = []
                    source = 'from example import inc\ndef oracle(n, *, step=1): return inc(n, step=step) == n + step\n'
                    check = {'id': 'increment', 'oracle': 'oracle', 'preconditions': []}
                    if method == 'A':
                        check.update(args=[1], kwargs={'step': 2})
                    else:
                        check['strategy'] = 'strategy'
                        source += ('def strategy():\n    from hypothesis import strategies as st\n'
                                   '    return st.just({"args": [1], "kwargs": {"step": 2}})\n')

                    def request(route, _budget, data=None):
                        if route == '/v1/generations':
                            self.assertEqual(data['context'], context['buggy_code'])
                            self.assertTrue(data['requirements'].startswith(prompts[method]))
                            return io.BytesIO(json.dumps({'id': data['generation_id']}).encode())
                        answer = json.dumps({'source': source, 'checks': [check]})
                        stream = [{'type': 'started', 'model': 'gpt-6.2-sol'},
                                  {'type': 'completed', 'result': {'answer': answer}}]
                        return io.BytesIO('\n'.join(map(json.dumps, stream)).encode())

                    provider.request = request
                    code, _used = provider.generate(context, 1, method, events.append, versioned=True, protocol=protocol)
                    self.assertEqual(read_artifact(code)['method'], method)
                    self.assertEqual(read_artifact(code)['version'], artifact_version)
                    self.assertEqual(events[1]['prompt_version'], prompt_version)

    def test_precancelled_generation_never_contacts_gateway(self):
        provider = object.__new__(CodexProvider)
        calls = []
        provider.request = lambda *args: calls.append(args)
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(GenerationFailure) as error:
            provider.generate({'buggy_code': 'synthetic', 'requirements': 'synthetic'}, 1, 'A', lambda _: None, cancel)
        self.assertEqual(error.exception.code, 'CANCELLED')
        self.assertEqual(calls, [])

    def test_reserved_nonce_is_saved_before_request_and_excluded_from_model_text(self):
        provider = object.__new__(CodexProvider)
        events = []
        def request(route, budget, data=None):
            if route == '/v1/generations':
                self.assertEqual(events[0]['type'], 'generation_reserved')
                identifier = events[0]['id']
                self.assertEqual(data['generation_id'], identifier)
                self.assertNotIn(identifier, data['context'] + data['requirements'])
                return io.BytesIO(json.dumps({'id': identifier}).encode())
            return io.BytesIO(b'{"type":"started","model":"gpt-6.2-sol"}\n{"type":"completed","result":{"answer":"sample"}}\n')
        provider.request = request
        self.assertEqual(provider.generate({'buggy_code': 'synthetic', 'requirements': 'synthetic'}, 1, 'A', events.append)[0], 'sample')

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

    def test_gateway_events_report_the_failed_layer(self):
        started = b'{"type":"started","model":"gpt-6.2-sol"}'
        cases = [
            (b'{"type":', 'INCOMPLETE_RESPONSE',
             {'stage': 'gateway_event_json', 'line': 1, 'column': 9, 'position': 8}),
            (b'{"type":"error","code":"INVALID_RESULT","stage":"assistant_json","raw":"{bad"}',
             'INVALID_RESULT', {'stage': 'assistant_json', 'gateway_terminal': True}),
            (b'{"type":"error","code":"INVALID_RESULT","stage":"answer_envelope","path":"$.answer","raw":"{}"}',
             'INVALID_RESULT', {'stage': 'answer_envelope', 'path': '$.answer', 'gateway_terminal': True}),
            (b'{"type":"completed","result":{"answer":{"checks":[],"source":""}}}', 'INVALID_RESULT',
             {'stage': 'gateway_event_contract'}),
        ]
        for line, code, evidence in cases:
            with self.subTest(stage=evidence['stage']):
                events = []
                with self.assertRaises(GenerationFailure) as error:
                    consume_events([started, line], events.append, retain_errors=True)
                self.assertEqual(error.exception.code, code)
                self.assertEqual(error.exception.evidence, evidence)
                self.assertEqual(events[-1]['stage'], evidence['stage'])
                if 'raw' in events[-1]:
                    try:
                        expected = json.loads(line).get('raw')
                    except json.JSONDecodeError:
                        expected = line.decode()
                    self.assertEqual(events[-1]['raw'], expected)

    def test_rejects_a_different_model_and_incomplete_stream(self):
        for lines, code in [
            ([b'{"type":"started","model":"some-other-model"}'], "MODEL_MISMATCH"),
            ([b'{"type":"started","model":"gpt-6.2-sol"}'], "INCOMPLETE_RESPONSE"),
            ([b'{"type":"error","code":"AUTH_REQUIRED"}'], "AUTH_REQUIRED"),
        ]:
            with self.subTest(code=code), self.assertRaises(GenerationFailure) as error:
                consume_events(lines, lambda _: None)
            self.assertEqual(error.exception.code, code)

    def test_late_request_failure_requires_finished_dispatch_state(self):
        for finished in (False, True):
            with self.subTest(finished=finished):
                provider = object.__new__(CodexProvider)
                elapsed = 0.0
                identifier = None

                def request(route, _budget, data=None):
                    nonlocal elapsed, identifier
                    if route == '/v1/generations':
                        identifier = data['generation_id']
                        elapsed = 2.0
                        raise GenerationFailure('SERVICE_UNAVAILABLE')
                    if route == f'/v1/generations/{identifier}/interrupt':
                        return io.BytesIO(b'{"accepted":true}')
                    self.assertEqual(route, f'/v1/generations/{identifier}/state')
                    return io.BytesIO(json.dumps({'id': identifier, 'started': True,
                                                  'terminal': finished, 'finished': finished,
                                                  'dispatch': 'possible'}).encode())

                provider.request = request
                with patch('app.codex_provider.monotonic', lambda: elapsed), self.assertRaises(GenerationFailure) as error:
                    provider.generate({'buggy_code': 'fixture', 'requirements': 'fixture'}, 1.0, 'A', lambda _: None)
                self.assertEqual(error.exception.code, 'BUDGET_EXHAUSTED' if finished else 'DISPATCH_UNCERTAIN')
                self.assertEqual(error.exception.evidence['state']['id'], identifier)
