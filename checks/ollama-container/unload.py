import json
from app.ollama_provider import OllamaProvider, MODEL

with OllamaProvider().request('/api/chat', 15, {'model': MODEL, 'messages': [], 'keep_alive': 0}) as response:
    result = json.load(response)
assert result.get('done') is True and result.get('done_reason') == 'unload', result
print('Container model unloaded')
