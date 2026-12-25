"""Runs inside a dedicated Compose Web container without real providers."""
import json
import sys
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def api(path, body=None):
    request = Request(
        'http://127.0.0.1:8000' + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type': 'application/json'},
    )
    with urlopen(request, timeout=15) as response:
        return json.load(response)


class ProviderAvailabilityTests(unittest.TestCase):
    def test_unavailable_providers_are_rejected_before_enqueue(self):
        sessions = {session['id'] for session in api('/api/sessions')['sessions']}
        for provider in ('Codex', 'Ollama'):
            with self.subTest(provider=provider):
                readiness = api('/api/providers/' + provider.lower())
                self.assertFalse(readiness['ready'])
                with self.assertRaises(HTTPError) as response:
                    api('/api/runs', {'provider': provider, 'defect': 'youtube-dl-1'})
                with response.exception as error:
                    self.assertEqual(error.code, 503)
                    self.assertEqual(json.load(error), {'detail': readiness['reason']})
        self.assertEqual({session['id'] for session in api('/api/sessions')['sessions']}, sessions)

    def test_mock_runs_when_both_other_providers_are_absent(self):
        self.assertFalse(api('/api/providers/codex')['ready'])
        self.assertFalse(api('/api/providers/ollama')['ready'])
        created = api('/api/runs', {'provider': 'Mock', 'budget': 5})
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            events = api('/api/runs/' + created['id'])['events']
            if events[-1]['stage'] == 'completed':
                self.assertEqual(events[0]['provider'], 'Mock')
                self.assertEqual(events[-1]['buggy']['status'], 'PASS')
                return
            time.sleep(0.1)
        self.fail('Mock run did not complete')


def check_readiness(expected):
    deadline = time.monotonic() + 25
    while True:
        statuses = {provider: api('/api/providers/' + provider) for provider in expected}
        actual = {provider: 'ready' if status['ready'] else status['reason']
                  for provider, status in statuses.items()}
        if actual == expected:
            break
        if time.monotonic() >= deadline:
            raise AssertionError(f'Expected {expected}, got {actual}')
        time.sleep(0.2)

    sessions = api('/api/sessions')['sessions']
    for provider, reason in expected.items():
        if reason == 'ready':
            continue
        with unittest.TestCase().assertRaises(HTTPError) as response:
            api('/api/runs', {'provider': provider.title(), 'defect': 'youtube-dl-1'})
        with response.exception as error:
            assert error.code == 503
            assert json.load(error) == {'detail': reason}
    assert api('/api/sessions')['sessions'] == sessions
    print(actual)


if __name__ == '__main__':
    if len(sys.argv) == 1:
        unittest.main()
    else:
        check_readiness(dict(argument.split('=', 1) for argument in sys.argv[1:]))
