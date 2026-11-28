"""Pinned Ollama client for the private Compose GPU service."""
import ast
import json
import re
import socket
import threading
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from time import monotonic, sleep
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPHandler, ProxyHandler, Request, build_opener

from app.check_artifact import read_check
from app.codex_provider import RejectRedirects
from app.llm_provider import GenerationFailure

MODEL = 'qwen2.5-coder:3b'
DIGEST = 'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225'
VERSION = '0.40.18'
ORIGIN = 'http://ollama:11434'
IMAGE = 'ollama/ollama:0.40.18@sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b'
OPTIONS = {'seed': 42, 'temperature': 0, 'num_ctx': 4096, 'num_predict': 1024}
SCHEMA = {'type': 'object', 'properties': {'answer': {'type': 'string'}},
          'required': ['answer'], 'additionalProperties': False}


class LocalHTTP(HTTPHandler):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def http_open(self, request):
        def connect(*args, **kwargs):
            connection = HTTPConnection(*args, **kwargs)
            self.owner.connection = connection
            return connection
        response = self.do_open(connect, request)
        self.owner.stream_socket = response.fp.raw._sock
        return response


class OllamaProvider:
    def __init__(self):
        self.connection = None
        self.stream_socket = None
        self.opener = build_opener(ProxyHandler({}), LocalHTTP(self), RejectRedirects())

    def request(self, route, budget, data=None):
        if route not in {'/api/version', '/api/tags', '/api/chat', '/api/ps'}:
            raise GenerationFailure('PROVIDER_ERROR')
        request = Request(ORIGIN + route, data=None if data is None else json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json'})
        self.stream_socket = None
        self.connection = None
        try:
            return self.opener.open(request, timeout=budget)
        except HTTPError as exc:
            with exc:
                detail = exc.read(4096).decode(errors='replace').lower()
            code = ('MODEL_MISSING' if exc.code == 404 else
                    'RESOURCE_EXHAUSTED' if exc.code in {429, 503} or 'out of memory' in detail else
                    'PROVIDER_HTTP_ERROR')
            raise GenerationFailure(code) from exc
        except (URLError, OSError, HTTPException) as exc:
            raise GenerationFailure('SERVICE_UNAVAILABLE') from exc

    def readiness(self, budget=12):
        deadline = monotonic() + budget
        finished = threading.Event()
        expired = []
        watcher = threading.Thread(target=self.watch, args=(finished, deadline, None, expired), daemon=True)
        watcher.start()
        try:
            result = self._readiness(budget)
            if expired or monotonic() >= deadline:
                raise GenerationFailure('BUDGET_EXHAUSTED')
            return result
        except (ValueError, TypeError, AttributeError, OSError, HTTPException) as exc:
            raise GenerationFailure('BUDGET_EXHAUSTED' if expired or monotonic() >= deadline else 'INVALID_READINESS') from exc
        except GenerationFailure as exc:
            if expired or monotonic() >= deadline:
                raise GenerationFailure('BUDGET_EXHAUSTED') from exc
            raise
        finally:
            finished.set()
            watcher.join(timeout=0.1)

    def _readiness(self, budget):
        started = monotonic()
        with self.request('/api/version', budget) as response:
            if json.loads(response.read(65537)) != {'version': VERSION}:
                raise GenerationFailure('VERSION_MISMATCH')
        with self.request('/api/tags', max(0.001, budget - (monotonic() - started))) as response:
            tags = json.loads(response.read(262145))
        if (not isinstance(tags, dict) or not isinstance(tags.get('models'), list)
                or not all(isinstance(m, dict) for m in tags['models'])):
            raise GenerationFailure('INVALID_READINESS')
        matches = [m for m in tags.get('models', []) if m.get('name') == MODEL]
        if not matches:
            raise GenerationFailure('MODEL_MISSING')
        if len(matches) != 1 or matches[0].get('digest') != DIGEST:
            raise GenerationFailure('MODEL_MISMATCH')
        return {'status': 'ready', 'model': MODEL, 'digest': DIGEST, 'version': VERSION}

    def interrupt(self):
        connection = self.connection
        active_socket = self.stream_socket or (connection.sock if connection else None)
        if active_socket:
            try:
                active_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if connection:
            connection.close()

    def watch(self, finished, deadline, cancel, failure):
        while not finished.wait(0.02):
            if (cancel is not None and cancel.is_set()) or monotonic() >= deadline:
                if not failure:
                    failure.append('CANCELLED' if cancel is not None and cancel.is_set() else 'BUDGET_EXHAUSTED')
                self.interrupt()

    def confirm_idle(self, budget=5, cancelled_after=None, previous_instance=None, request_stopped_at=None):
        """Verify cleanup without starting a cold loader; excluded from attempts/G."""
        budget = min(5, budget)
        started = monotonic()
        started_at = datetime.now(timezone.utc)
        finished = threading.Event()
        expired = []
        deadline = started + budget
        watcher = threading.Thread(target=self.watch, args=(finished, deadline, None, expired), daemon=True)
        watcher.start()
        try:
            self.readiness(max(0.001, deadline - monotonic()))
            with self.request('/api/ps', max(0.001, deadline - monotonic())) as response:
                loaded = json.loads(response.read(65537))
            if loaded == {'models': []}:
                # /api/ps omits activeLoading. Only a fresh container observation
                # can confirm an empty process tree; API absence alone is insufficient.
                while True:
                    try:
                        evidence = json.loads(Path('/ollama-state/status.json').read_text(encoding='utf-8'))
                    except (OSError, ValueError):
                        # A missing/in-flight initial snapshot is retried within
                        # the same absolute cleanup deadline, never a new budget.
                        if expired or monotonic() >= deadline:
                            raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                        sleep(0.05)
                        continue
                    observed_at = datetime.fromisoformat(evidence['observed_at'])
                    if observed_at >= started_at and evidence.get('idle_seconds', 0) >= 0.75:
                        break
                    if monotonic() >= deadline:
                        raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                    sleep(0.05)
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(evidence['observed_at'])).total_seconds()
                observed_at = datetime.fromisoformat(evidence['observed_at'])
                if (evidence.get('schema') != 1 or evidence.get('platform') != 'docker' or evidence.get('version') != VERSION
                        or evidence.get('observation_valid') is not True
                        or evidence.get('server_alive') is not True or evidence.get('runner_pids') != []
                        or not 0 <= age <= 2 or observed_at < started_at or evidence.get('idle_seconds', 0) < 0.75):
                    raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                if expired or monotonic() >= deadline:
                    raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                restarted = (previous_instance and evidence.get('instance')
                             and evidence['instance'] != previous_instance and request_stopped_at
                             and evidence.get('started_at')
                             and datetime.fromisoformat(evidence['started_at']) >= datetime.fromisoformat(request_stopped_at))
                if restarted:
                    return {'purpose': 'technical_cleanup_only', 'model': MODEL, 'digest': DIGEST,
                            'seconds': monotonic() - started, 'slot_released': True,
                            'verification': 'container_restarted_after_request_stopped', 'container_evidence': evidence}
                if (cancelled_after is None or not evidence.get('load_aborted_at')
                        or datetime.fromisoformat(evidence['load_aborted_at']) < datetime.fromisoformat(cancelled_after)
                        or expired or monotonic() >= deadline):
                    raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                return {'purpose': 'technical_cleanup_only', 'model': MODEL, 'digest': DIGEST,
                        'seconds': monotonic() - started, 'slot_released': True,
                        'verification': 'container_load_abort_and_process_tree', 'container_evidence': evidence}
            with self.request('/api/chat', max(0.001, deadline - monotonic()), {
                'model': MODEL, 'messages': [{'role': 'user', 'content': 'Reply OK.'}],
                'stream': False, 'options': {**OPTIONS, 'num_predict': 1},
            }) as response:
                result = json.loads(response.read(65537))
            if expired or monotonic() >= deadline or result.get('model') != MODEL or result.get('done') is not True:
                raise GenerationFailure('CANCELLATION_UNCONFIRMED')
            return {'purpose': 'technical_cleanup_only', 'model': MODEL, 'digest': DIGEST,
                    'num_predict': 1, 'seconds': monotonic() - started, 'slot_released': True}
        except (GenerationFailure, OSError, ValueError, TypeError, KeyError, HTTPException) as error:
            raise GenerationFailure('CANCELLATION_UNCONFIRMED') from error
        finally:
            finished.set()
            self.interrupt()
            watcher.join(timeout=0.1)

    def generate(self, context, budget, method, publish, cancel=None):
        start = monotonic()
        deadline = start + budget
        finished = threading.Event()
        failure = []

        def remaining():
            if cancel is not None and cancel.is_set():
                raise GenerationFailure('CANCELLED')
            if failure or monotonic() >= deadline:
                raise GenerationFailure(failure[0] if failure else 'BUDGET_EXHAUSTED')
            return deadline - monotonic()

        watcher = threading.Thread(target=self.watch, args=(finished, deadline, cancel, failure), daemon=True)
        watcher.start()
        text = ''
        try:
            if method not in {'A', 'C'} or set(context) != {'buggy_code', 'requirements'}:
                raise GenerationFailure('INVALID_CONTEXT')
            self.readiness(remaining())
            instruction = (
                'Return a JSON object whose answer field contains complete Python source. Generate a test artifact '
                'for the supplied function and requirements. No Markdown or tools. '
                'Do not implement the target. Python 3.7 syntax. '
                'The answer MUST include every definition in this template, replacing '
                'comments with real code and adapting arguments to the function:\n'
                'from youtube_dl.utils import match_str\n'
                "CHECK = {'id': 'generated', 'arguments': [], 'preconditions': []}\n"
                'def oracle(*arguments):\n'
                '    # call match_str with arguments and compare with requirements; return bool\n'
            )
            instruction += (
                'def strategy():\n'
                '    from hypothesis import strategies as st\n'
                '    # return a strategy producing JSON-compatible argument LISTS for oracle\n'
                'CHECK arguments must remain []. Include both def oracle and def strategy. '
                if method == 'C' else
                'Replace CHECK arguments [] with one concrete JSON-compatible argument list '
                'for oracle. Include CHECK and def oracle. '
            )
            if method == 'A':
                instruction = (
                    'Generate Python tests for match_str from youtube_dl.utils using the supplied '
                    'requirements. Return JSON with answer containing complete Python source. '
                    'No Markdown or tools. Define a literal CHECK dict with id, arguments, '
                    'preconditions and define oracle returning bool. Use one concrete input. '
                    'Follow this complete syntax example for an unrelated function, adapting it '
                    'to match_str:\n'
                    'from example_module import score\n'
                    "CHECK = {'id': 'score', 'arguments': [2], 'preconditions': []}\n"
                    'def oracle(value):\n    return score(value) == value + 1\n'
                    'Your answer must import match_str, set CHECK arguments to actual concrete '
                    'values matching its signature, and define oracle. Do not implement match_str. '
                    'Only output the import, CHECK, and oracle function. No unittest, pytest, classes, '
                    'mocks, patching, extra tests or main block. Keep Python source below 30 lines.'
                )
            instruction += (
                '\nPublic signature: match_str(filter_str, dct). filter_str is a string and dct '
                'is a dictionary. oracle must accept these TWO arguments. Use simple single-quoted '
                'Python strings and dict literals. CHECK arguments is a list of actual values, '
                'never a string containing source code. '
            )
            if method == 'C':
                instruction += (
                    'strategy must produce exactly TWO arguments with these types. '
                    'Use st.tuples(a_string_strategy, a_dictionary_strategy).map(list), '
                    'not a variable-length list. Include the match_str import.'
                )
            instruction += (
                ' Keep Python source below 30 lines. No unittest, pytest, mocks, patching, '
                'classes or extra tests. Use exactly: from youtube_dl.utils import match_str. '
                'Return only the import, CHECK, oracle and (for C) strategy definitions.'
            )
            body = {'model': MODEL, 'stream': True, 'format': SCHEMA, 'options': OPTIONS,
                    'messages': [{'role': 'system', 'content': instruction},
                                 {'role': 'user', 'content': json.dumps(context)}]}
            pattern = r'^from youtube_dl\.utils import match_str\nCHECK = [\s\S]+\ndef oracle\([\s\S]+'
            if method == 'C':
                pattern += r'\ndef strategy\(\):[\s\S]+'
            pattern += '$'
            body['format'] = {**SCHEMA, 'properties': {'answer': {'type': 'string', 'pattern': pattern}}}
            service_instance = None
            try:
                observation = json.loads(Path('/ollama-state/status.json').read_text())
                if isinstance(observation, dict) and isinstance(observation.get('instance'), str):
                    service_instance = observation['instance']
            except (OSError, ValueError):
                pass  # Missing evidence never authorizes the restarted-instance cleanup path.
            publish({'type': 'started', 'model': MODEL, 'digest': DIGEST, 'service_instance': service_instance,
                     'prompt_sha256': sha256(instruction.encode()).hexdigest(),
                     'prompt': instruction, 'schema': body['format'], 'parameters': dict(OPTIONS)})
            terminal = None
            with self.request('/api/chat', remaining(), body) as response:
                while True:
                    remaining()
                    line = response.readline(65537)
                    remaining()
                    if not line:
                        break
                    if len(line) > 65536:
                        raise GenerationFailure('RESULT_TOO_LARGE')
                    try:
                        event = json.loads(line)
                    except ValueError as exc:
                        raise GenerationFailure('INCOMPLETE_RESPONSE') from exc
                    if event.get('error'):
                        raise GenerationFailure('RESOURCE_EXHAUSTED' if 'memory' in str(event['error']).lower() else 'PROVIDER_ERROR')
                    if event.get('model') != MODEL:
                        raise GenerationFailure('MODEL_MISMATCH')
                    chunk = event.get('message', {}).get('content', '')
                    if not isinstance(chunk, str):
                        raise GenerationFailure('INCOMPLETE_RESPONSE')
                    text += chunk
                    if len(text) > 131072:
                        raise GenerationFailure('RESULT_TOO_LARGE')
                    if chunk:
                        publish({'type': 'delta', 'text': chunk})
                    if event.get('done') is True:
                        terminal = event
                        break
            if not terminal or terminal.get('done_reason') != 'stop':
                raise GenerationFailure('INCOMPLETE_RESPONSE')
            result = json.loads(text)
            if not isinstance(result, dict) or set(result) != {'answer'} or not isinstance(result['answer'], str):
                raise GenerationFailure('INVALID_RESULT')
            code = result['answer']
            if not re.fullmatch(pattern, code):
                raise GenerationFailure('INVALID_RESULT')
            check = read_check(code)
            if method == 'C' and check['arguments']:
                raise GenerationFailure('INVALID_RESULT')
            if method == 'C' and 'strategy' not in {n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef)}:
                raise GenerationFailure('INVALID_RESULT')
            remaining()
            with self.request('/api/ps', remaining()) as response:
                loaded = json.loads(response.read(65537))
            models = [item for item in loaded.get('models', []) if item.get('name') == MODEL]
            if len(models) != 1 or models[0].get('digest') != DIGEST:
                raise GenerationFailure('MODEL_MISMATCH')
            if models[0].get('context_length') != OPTIONS['num_ctx'] or not models[0].get('size_vram'):
                raise GenerationFailure('RUNTIME_MISMATCH')
            remaining()
            publish({'type': 'completed', 'result': result, 'model': MODEL, 'digest': DIGEST,
                     'runtime': models[0], 'generation_seconds': monotonic() - start})
            return code, monotonic() - start
        except GenerationFailure:
            remaining()
            raise
        except (ValueError, TypeError, AttributeError, OSError, HTTPException) as exc:
            remaining()
            raise GenerationFailure('INVALID_RESULT' if isinstance(exc, (ValueError, TypeError)) else 'INCOMPLETE_RESPONSE') from exc
        finally:
            finished.set()
            self.interrupt()
            watcher.join(timeout=0.1)
