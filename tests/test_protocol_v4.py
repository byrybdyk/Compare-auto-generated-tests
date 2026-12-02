import io
import json
import unittest

from app import protocol_v2 as protocol
from app.codex_provider import CodexProvider, GenerationFailure, MAX_GATEWAY_EVENT_BYTES, consume_events


def fixture(method, count):
    source = ['from example_tools import target']
    checks = []
    for index in range(count):
        oracle = f'oracle_{index}'
        source.append(f'def {oracle}(value): return target(value) == {index}')
        check = {'id': f'case-{index}', 'oracle': oracle, 'preconditions': []}
        if method == 'A':
            check.update(args=[{'$tuple': [index, {'$dict': [['nested', [index]]]}]}], kwargs={})
        else:
            strategy = f'strategy_{index}'
            source.append(f'def {strategy}(): return None')
            check['strategy'] = strategy
        checks.append(check)
    return {'checks': checks, 'source': '\n'.join(source) + '\n'}


class GenerationFourArtifactTests(unittest.TestCase):
    target = protocol.Target('example_tools', 'target', '(value)')

    def build(self, result, method):
        return protocol.build_artifact(result, method, self.target, artifact_version='checks-4')

    def test_large_a_preserves_concrete_checks_and_nested_arguments(self):
        result = fixture('A', 150)
        artifact = self.build(result, 'A')
        self.assertGreater(len(artifact.encode()), 16_384)
        self.assertEqual(protocol.read_artifact(artifact)['checks'], result['checks'])

    def test_c_accepts_one_or_several_independent_properties(self):
        for count in (1, 16):
            with self.subTest(count=count):
                result = fixture('C', count)
                self.assertEqual(protocol.read_artifact(self.build(result, 'C'))['checks'], result['checks'])
        self.assertNotIn('maxItems', protocol.response_schema('C', 'checks-4')['properties']['checks'])
        self.assertEqual(protocol.response_schema('C')['properties']['checks']['maxItems'], 1)

    def test_c_rejects_duplicate_ids_or_shared_strategy(self):
        for field in ('id', 'strategy'):
            with self.subTest(field=field):
                result = fixture('C', 2)
                result['checks'][1][field] = result['checks'][0][field]
                with self.assertRaisesRegex(ValueError, 'unique|own'):
                    self.build(result, 'C')

    def test_limit_counts_utf8_bytes_and_rejects_whole_artifact(self):
        result = fixture('A', 1)
        available = 65_536 - len(self.build(result, 'A').encode())
        result['source'] += '#' + 'é' * ((available - 1) // 2)
        artifact = self.build(result, 'A')
        result['source'] += 'x' * (65_536 - len(artifact.encode()))
        self.assertEqual(len(self.build(result, 'A').encode()), 65_536)
        result['source'] += 'x'
        with self.assertRaisesRegex(ValueError, 'byte limit'):
            self.build(result, 'A')

    def test_historical_limit_stays_at_16_kib(self):
        result = fixture('A', 1)
        build = lambda: protocol.build_artifact(result, 'A', self.target, artifact_version='checks-3')
        missing = 16384 - len(build().encode())
        result['source'] += '#' + 'x' * (missing - 1)
        self.assertEqual(len(build().encode()), 16384)
        result['source'] += 'x'
        with self.assertRaisesRegex(ValueError, 'byte limit'):
            build()

    def test_per_event_limit_checks_full_json_envelope(self):
        started = b'{"type":"started","model":"gpt-6.2-sol"}\n'
        prefix, suffix = b'{"type":"completed","result":{"answer":"', b'"}}\n'
        for offset in (-1, 0, 1):
            with self.subTest(offset=offset):
                length = MAX_GATEWAY_EVENT_BYTES - len(prefix) - len(suffix) + offset
                line = prefix + b'x' * length + suffix
                published = []
                if offset <= 0:
                    self.assertEqual(consume_events([started, line], published.append, retain_errors=True),
                                     'x' * length)
                else:
                    with self.assertRaises(GenerationFailure) as error:
                        consume_events([started, line], published.append, retain_errors=True)
                    self.assertEqual(error.exception.code, 'RESULT_TOO_LARGE')
                    self.assertEqual(published[-1]['bytes'], MAX_GATEWAY_EVENT_BYTES + 1)

    def test_codex_sends_one_request_and_retains_rejected_response(self):
        context = {'buggy_code': 'def target(value): return value', 'requirements': 'Technical fixture',
                   'interface': vars(self.target)}
        for incomplete in (False, True):
            provider = object.__new__(CodexProvider)
            calls, published = [], []

            def request(route, _budget, data=None):
                if route == '/v1/generations':
                    calls.append(data)
                    return io.BytesIO(json.dumps({'id': data['generation_id']}).encode())
                lines = [{'type': 'started', 'model': 'gpt-6.2-sol'}]
                if incomplete:
                    lines.extend([{'type': 'delta', 'text': '{"checks": ['},
                                  {'type': 'error', 'code': 'RESULT_TOO_LARGE'}])
                else:
                    answer = json.dumps(fixture('C', 16))
                    lines.append({'type': 'completed', 'result': {'answer': answer}})
                return io.BytesIO('\n'.join(map(json.dumps, lines)).encode())

            provider.request = request
            if incomplete:
                with self.assertRaises(GenerationFailure) as error:
                    provider.generate(context, 1, 'C', published.append, protocol='generation-4')
                self.assertEqual(error.exception.code, 'RESULT_TOO_LARGE')
                self.assertEqual([event['type'] for event in published[-2:]], ['delta', 'error'])
            else:
                code, _ = provider.generate(context, 1, 'C', published.append, protocol='generation-4')
                self.assertEqual(len(protocol.read_artifact(code)['checks']), 16)
            self.assertEqual(len(calls), 1)
            self.assertEqual(published[1]['prompt_version'], 'universal-4')
