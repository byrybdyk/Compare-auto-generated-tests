"""Synthetic-only technical pilot. Run in the existing Worker; never exec output."""
import ast
import hashlib
import json
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

BASE = os.environ.get('PILOT_OLLAMA_URL', 'http://host.docker.internal:11434')
OUT = Path(os.environ.get('PILOT_OUTPUT', '/tmp/ollama-pilot'))
OUT.mkdir(exist_ok=True)
SCHEMA = {'type': 'object', 'properties': {'answer': {'type': 'string'}},
          'required': ['answer'], 'additionalProperties': False}
OPTIONS = {'temperature': 0, 'seed': 42, 'num_ctx': 4096, 'num_predict': 1024}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(route, data=None, timeout=120):
    return OPENER.open(urllib.request.Request(BASE + route,
        data=None if data is None else json.dumps(data).encode(),
        headers={'Content-Type': 'application/json'}), timeout=timeout)


def read(route, data=None):
    with request(route, data) as response:
        return json.load(response)


def run(model, method, index, cancel=False):
    context = ''.join(f'def helper_{i}(value):\n    """Identity helper {i}."""\n    return value\n' for i in range(90))
    instruction = ('Use concrete integer arguments [2].' if method == 'A' else
                   'Use empty arguments; define strategy() returning Hypothesis lists of one integer (min_size=1, max_size=1).')
    prompt = (f'Technical synthetic task {index}. Return JSON with answer containing Python source only. '
              'Define CHECK with id, arguments, preconditions. Define oracle(value) checking '
              'that value + 1 exceeds value. ' + instruction + '\n' + context +
              '\nRequirements: score adds one to an integer. ' + 'All helpers preserve their integer argument. ' * 25)
    body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}],
            'format': SCHEMA, 'stream': True, 'keep_alive': '10m', 'options': OPTIONS}
    start = time.monotonic()
    record = {'model': model, 'method': method, 'index': index, 'cancel': cancel,
              'input_chars': len(prompt), 'input_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
              'options': OPTIONS, 'schema': SCHEMA, 'started': time.time()}
    text, fragments, terminal = '', 0, None
    cancelled_active = False
    try:
        with request('/api/chat', body) as response:
            deadline_socket = response.fp.raw._sock
            def expire():
                try:
                    deadline_socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            timer = threading.Timer(max(0.001, 120 - (time.monotonic() - start)), expire)
            timer.start()
            for line in response:
                if time.monotonic() - start >= 120:
                    raise TimeoutError('absolute deadline')
                event = json.loads(line)
                if event.get('error'):
                    raise ValueError(event['error'])
                chunk = event.get('message', {}).get('content', '')
                if chunk:
                    record.setdefault('ttft', time.monotonic() - start)
                    text += chunk
                    fragments += 1
                if cancel and fragments >= 16:
                    cancelled_active = not event.get('done', False)
                    deadline_socket.shutdown(socket.SHUT_RDWR)
                    break
                if event.get('done'):
                    terminal = event
                    break
            timer.cancel()
        record['seconds'] = time.monotonic() - start
        if cancel:
            record['cancelled_active'] = cancelled_active
            record['fragments'] = fragments
            recovery = time.monotonic()
            record['probe'] = read('/api/generate', {'model': model, 'prompt': 'Say OK.',
                'stream': False, 'options': {**OPTIONS, 'num_predict': 1}})
            record['slot_recovery_seconds'] = time.monotonic() - recovery
            record['slot_recovered'] = cancelled_active and record['slot_recovery_seconds'] <= 5
        else:
            record['terminal'] = terminal
            result = json.loads(text)
            record['schema_valid'] = (isinstance(result, dict) and set(result) == {'answer'}
                                      and isinstance(result['answer'], str))
            if record['schema_valid']:
                ast.parse(result['answer'])
                compile(result['answer'], '<generated>', 'exec')
                record['python_valid'] = True
            record['admitted'] = bool(terminal and terminal.get('done_reason') == 'stop'
                and record['schema_valid'] and record.get('python_valid') and record['seconds'] <= 90)
    except (ValueError, OSError, SyntaxError) as exc:
        record['error'] = str(exc)
        record['seconds'] = time.monotonic() - start
    finally:
        if 'timer' in locals():
            timer.cancel()
    record['response'] = text
    try:
        record['loaded'] = read('/api/ps')
    except (ValueError, OSError) as exc:
        record['diagnostic_error'] = str(exc)
    with (OUT / 'results.jsonl').open('a') as output:
        output.write(json.dumps(record) + '\n')
    print(json.dumps({k: v for k, v in record.items() if k not in {'response', 'probe', 'schema', 'loaded'}}), flush=True)


if __name__ == '__main__':
    if any(OUT.iterdir()):
        raise SystemExit('Output directory must be empty; set PILOT_OUTPUT for a new session')
    (OUT / 'metadata.json').write_text(json.dumps({'version': read('/api/version'),
        'tags': read('/api/tags'), 'options': OPTIONS}, indent=2))
    for model in ['qwen2.5-coder:7b', 'qwen2.5-coder:3b']:
        (OUT / (model.split(':')[1] + '-show.json')).write_text(json.dumps(read('/api/show', {'model': model}), indent=2))
        for method in ['A', 'C']:
            read('/api/generate', {'model': model, 'keep_alive': 0})
            for index in range(4):
                run(model, method, index)
        for index in range(3):
            run(model, 'C', index, cancel=True)
        read('/api/generate', {'model': model, 'keep_alive': 0})
