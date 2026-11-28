"""Actual provider deadline/cold cancellation on synthetic context only."""
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from app.ollama_provider import OllamaProvider, MODEL
from app.llm_provider import GenerationFailure

context = {'buggy_code': ''.join(f'def helper_{i}(x):\n    return x\n' for i in range(90)),
           'requirements': 'Synthetic identity helpers; technical cancellation only.'}
results = []

for index in range(3):
    with OllamaProvider().request('/api/chat', 15, {'model': MODEL, 'messages': [], 'keep_alive': 0}) as response:
        assert json.load(response)['done']
    time.sleep(0.3)
    provider, cancel = OllamaProvider(), threading.Event()
    events, failure = [], []
    def generate():
        try:
            provider.generate(context, 60, 'C', events.append, cancel)
        except GenerationFailure as error:
            failure.append(error.code)
    started = datetime.now(timezone.utc)
    thread = threading.Thread(target=generate)
    thread.start()
    deadline = time.monotonic() + 15
    active = None
    while time.monotonic() < deadline and thread.is_alive():
        try:
            sample = json.loads(Path('/ollama-state/status.json').read_text())
            if sample.get('runner_pids') and datetime.fromisoformat(sample['observed_at']) >= started:
                active = sample
                break
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    cancelled_at = datetime.now(timezone.utc).isoformat()
    stop = time.monotonic()
    cancel.set()
    thread.join(10)
    assert active and not thread.is_alive() and failure == ['CANCELLED'], (active, failure)
    evidence = OllamaProvider().confirm_idle(cancelled_after=cancelled_at)
    assert evidence['verification'] == 'container_load_abort_and_process_tree'
    results.append({'kind': 'cold', 'index': index, 'active': active, 'failure': failure,
                    'seconds': time.monotonic()-stop, 'evidence': evidence})
    Path('/tmp/container-cancellation.json').write_text(json.dumps(results, indent=2))
    print('Cold cancellation and container compute disappearance verified', index, flush=True)

provider = OllamaProvider()
budget_started_at = datetime.now(timezone.utc).isoformat()
started = time.monotonic()
try:
    provider.generate(context, 1, 'C', lambda _: None)
    raise AssertionError('Expected absolute deadline')
except GenerationFailure as error:
    assert error.code == 'BUDGET_EXHAUSTED', error.code
    elapsed = time.monotonic() - started
    assert elapsed < 2, elapsed
    results.append({'kind': 'absolute_budget', 'budget': 1, 'elapsed': elapsed, 'code': error.code})
# A deadline cancels the same loading path; require a correlated stop as well.
evidence = OllamaProvider().confirm_idle(cancelled_after=budget_started_at)
results[-1]['cleanup'] = evidence
Path('/tmp/container-cancellation.json').write_text(json.dumps(results, indent=2))
print('Absolute generation deadline and cleanup verified', elapsed, flush=True)
