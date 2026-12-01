"""Real synthetic provider acceptance. Does not execute generated source."""
import json
import threading
from app.ollama_provider import OllamaProvider
from app.codex_provider import GenerationFailure

context = {'buggy_code': 'def score(value, *, bonus=0):\n    return value * 2 + bonus\n',
           'requirements': 'Return twice the integer value plus the bonus.',
           'interface': {'module': 'synthetic_fixture', 'name': 'score', 'signature': '(value, *, bonus=0)'}}
provider = OllamaProvider()
print(json.dumps(provider.readiness()), flush=True)
failures = []
for method in ['A', 'C']:
    events = []
    try:
        code, used = provider.generate(context, 120, method, events.append)
        print(json.dumps({'method': method, 'seconds': used, 'valid_artifact': True, 'code': code}), flush=True)
    except GenerationFailure as error:
        failures.append((method, error.code))
        print(json.dumps({'method': method, 'failure': error.code, 'events': events}), flush=True)

cancel = threading.Event()
fragments = 0
def publish(event):
    global fragments
    if event['type'] == 'delta':
        fragments += 1
        if fragments == 16:
            cancel.set()
try:
    provider.generate(context, 120, 'C', publish, cancel)
    raise AssertionError('Expected active cancellation')
except GenerationFailure as error:
    assert error.code == 'CANCELLED', error.code
    print(json.dumps({'cancelled': True, 'fragments': fragments}), flush=True)
print(json.dumps(provider.readiness()), flush=True)
assert not failures, failures
