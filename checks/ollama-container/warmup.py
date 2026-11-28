"""Explicit one-time synthetic CUDA setup, never an experimental generation."""
import json
import time
import threading
from datetime import datetime, timezone
from app.ollama_provider import OllamaProvider

payload = {'model': 'qwen2.5-coder:3b', 'stream': False,
           'messages': [{'role': 'user', 'content': 'Reply OK.\n' + ''.join(
               f'def helper_{i}(value):\n    """Identity helper {i}."""\n    return value\n' for i in range(90))}],
           'options': {'seed': 42, 'temperature': 0, 'num_ctx': 4096, 'num_predict': 1}}
started = time.monotonic()
started_at = datetime.now(timezone.utc).isoformat()
provider = OllamaProvider()
finished, expired = threading.Event(), []
watcher = threading.Thread(target=provider.watch, args=(finished, started + 240, None, expired), daemon=True)
watcher.start()
try:
    with provider.request('/api/chat', 240, payload) as response:
        result = json.load(response)
    assert not expired and time.monotonic() < started + 240
except Exception:
    finished.set()
    provider.interrupt()
    watcher.join(timeout=0.1)
    OllamaProvider().confirm_idle(cancelled_after=started_at)
    raise
finally:
    finished.set()
    provider.interrupt()
    watcher.join(timeout=0.1)
print(json.dumps({'purpose': 'one_time_synthetic_cuda_setup', 'seconds': time.monotonic() - started,
                  'model': result.get('model'), 'done': result.get('done'),
                  'total_duration': result.get('total_duration')}))
assert result.get('done') is True
