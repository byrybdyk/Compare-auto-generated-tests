import io
import json
import unittest

from app.ollama_provider import DIGEST, MODEL, OllamaProvider


class Reply(io.BytesIO):
    status = 200


class WireContractTests(unittest.TestCase):
    def test_context_with_undeclared_data_is_rejected_before_provider_access(self):
        provider = OllamaProvider()
        context = {'buggy_code': 'def identity(x): return x', 'requirements': 'Return x.',
                   'interface': {'module': 'fixture', 'name': 'identity', 'signature': '(x)'},
                   'fixed_code': ' disallowed'}

        class NoTraffic:
            def open(self, request, timeout):
                raise AssertionError('The provider must not receive the context')

        provider.opener = NoTraffic()
        from app.llm_provider import GenerationFailure
        with self.assertRaises(GenerationFailure) as error:
            provider.generate(context, 5, 'C', lambda event: None)
        self.assertEqual(error.exception.code, 'INVALID_CONTEXT')

    def test_request_records_exact_body_and_disables_context_truncation(self):
        requests = []
        events = []
        context = {'buggy_code': 'def identity(x): return x', 'requirements': 'Return the argument.',
                   'interface': {'module': 'fixture', 'name': 'identity', 'signature': '(x)'}}

        class Capture:
            def open(self, request, timeout):
                route = request.full_url.rsplit('/', 1)[-1]
                if route == 'chat':
                    requests.append(request.data)
                response = {
                    'version': {'version': '0.40.18'},
                    'tags': {'models': [{'name': MODEL, 'digest': DIGEST}]},
                    'generate': {'done': True, 'done_reason': 'unload'},
                    'ps': {'models': [{'name': MODEL, 'digest': DIGEST, 'size_vram': 1,
                                       'context_length': 4096}]} if requests else {'models': []},
                    'chat': {'model': MODEL, 'done': True, 'done_reason': 'stop', 'message': {'content': json.dumps({
                        'checks': [{'id': 'case', 'args': [1], 'kwargs': {}, 'preconditions': [], 'oracle': 'check'}],
                        'source': 'from fixture import identity\ndef check(x): return identity(x) == x',
                    })}},
                }[route]
                return Reply(json.dumps(response).encode() + b'\n')

        provider = OllamaProvider()
        provider.opener = Capture()
        provider.generate(context, 5, 'A', events.append, seed=13, temperature=0.2)
        body = json.loads(requests[0])
        self.assertEqual(next(event['body'] for event in events if event['type'] == 'request'), body)
        self.assertEqual(set(body), {'model', 'stream', 'format', 'options', 'messages', 'truncate', 'shift'})
        self.assertEqual(json.loads(body['messages'][1]['content']), context)
        self.assertNotIn('identity', body['messages'][0]['content'])
        self.assertFalse(body['truncate'] or body['shift'])
        self.assertEqual((body['options']['seed'], body['options']['temperature']), (13, 0.2))
