"""Public readiness contract for the Ollama UI integration."""
import json
from urllib.request import urlopen

with urlopen('http://127.0.0.1:8000/api/providers/ollama', timeout=15) as response:
    status = json.load(response)
assert status['ready'], status
assert status['model'] == 'qwen2.5-coder:3b'
assert len(status['digest']) == 64
assert status['parameters']['num_ctx'] == 4096
print('Ollama UI readiness contract passed')
