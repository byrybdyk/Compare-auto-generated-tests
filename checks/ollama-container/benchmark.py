"""Run unchanged #17 fixtures for selected 3b on the container endpoint."""
import importlib.util
import json
import os
from pathlib import Path

os.environ.setdefault('PILOT_OLLAMA_URL', 'http://ollama:11434')
os.environ.setdefault('PILOT_OUTPUT', '/tmp/ollama-container-pilot')
spec = importlib.util.spec_from_file_location('frozen_pilot', '/tmp/frozen-pilot.py')
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)
if any(pilot.OUT.iterdir()):
    raise SystemExit('Fresh output directory required')
(pilot.OUT / 'metadata.json').write_text(json.dumps({'version': pilot.read('/api/version'),
    'tags': pilot.read('/api/tags'), 'options': pilot.OPTIONS,
    'show': pilot.read('/api/show', {'model': 'qwen2.5-coder:3b'}),
    'fixture_source': 'checks/ollama/pilot.py, unchanged from Windows #17'}, indent=2))
for method in ['A', 'C']:
    pilot.read('/api/generate', {'model': 'qwen2.5-coder:3b', 'keep_alive': 0})
    for index in range(4):
        pilot.run('qwen2.5-coder:3b', method, index)
for index in range(3):
    pilot.run('qwen2.5-coder:3b', 'C', index, cancel=True)
pilot.read('/api/generate', {'model': 'qwen2.5-coder:3b', 'keep_alive': 0})
