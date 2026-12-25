"""Pinned Ollama client for the private Compose GPU service."""
import json
import socket
import threading
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from time import monotonic, sleep
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPHandler, ProxyHandler, Request, build_opener

from app.codex_provider import RejectRedirects
from app.llm_provider import GenerationFailure
from app.protocol_v2 import ARTIFACT_VERSION, PROMPTS, PROMPT_VERSION, Target, build_artifact, content_hash, response_schema

MODEL = 'qwen2.5-coder:3b'
DIGEST = 'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225'
VERSION = '0.40.18'
ORIGIN = 'http://ollama:11434'
IMAGE = 'ollama/ollama:0.40.18@sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b'
OPTIONS = {'seed': 42, 'temperature': 0, 'num_ctx': 4096, 'num_predict': 1024}


@dataclass(frozen=True)
class OllamaConfiguration:
    model: str = MODEL
    digest: str = DIGEST
    num_ctx: int = OPTIONS['num_ctx']
    num_predict: int = OPTIONS['num_predict']

    def __post_init__(self):
        if not self.model or len(self.digest) != 64 or any(c not in '0123456789abcdef' for c in self.digest):
            raise ValueError('Expected an exact model tag and digest')
        if not 0 < self.num_predict < self.num_ctx:
            raise ValueError('Output budget must be smaller than the context window')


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
    origin = None
    version = VERSION
    prompts = PROMPTS
    prompt_version = PROMPT_VERSION
    artifact_version = ARTIFACT_VERSION
    response_limit = 131072
    cold = True
    capture_stream = False

    def __init__(self, configuration=None):
        self.configuration = configuration or OllamaConfiguration()
        self.connection = None
        self.stream_socket = None
        self.opener = build_opener(ProxyHandler({}), LocalHTTP(self), RejectRedirects())

    def request(self, route, budget, data=None):
        if route not in {'/api/version', '/api/tags', '/api/chat', '/api/ps'} and not (
                route == '/api/generate' and data == {'model': self.configuration.model, 'keep_alive': 0}):
            raise GenerationFailure('PROVIDER_ERROR')
        request = Request((self.origin or ORIGIN) + route, data=None if data is None else json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json'})
        self.stream_socket = None
        self.connection = None
        try:
            return self.opener.open(request, timeout=budget)
        except HTTPError as exc:
            with exc:
                detail = exc.read(4096).decode(errors='replace').lower()
            if exc.code in {400, 413} and any(word in detail for word in ('context length', 'context window', 'input length', 'too long')):
                raise GenerationFailure('CONTEXT_LIMIT_EXCEEDED') from exc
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
            if json.loads(response.read(65537)) != {'version': self.version}:
                raise GenerationFailure('VERSION_MISMATCH')
        with self.request('/api/tags', max(0.001, budget - (monotonic() - started))) as response:
            tags = json.loads(response.read(262145))
        if (not isinstance(tags, dict) or not isinstance(tags.get('models'), list)
                or not all(isinstance(m, dict) for m in tags['models'])):
            raise GenerationFailure('INVALID_READINESS')
        matches = [m for m in tags.get('models', []) if m.get('name') == self.configuration.model]
        if not matches:
            raise GenerationFailure('MODEL_MISSING')
        if len(matches) != 1 or matches[0].get('digest') != self.configuration.digest:
            raise GenerationFailure('MODEL_MISMATCH')
        return {'status': 'ready', 'model': self.configuration.model, 'digest': self.configuration.digest, 'version': self.version}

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
                if (evidence.get('schema') != 1 or evidence.get('platform') != 'docker' or evidence.get('version') != self.version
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
                    return {'purpose': 'technical_cleanup_only', 'model': self.configuration.model, 'digest': self.configuration.digest,
                            'seconds': monotonic() - started, 'slot_released': True,
                            'verification': 'container_restarted_after_request_stopped', 'container_evidence': evidence}
                if (cancelled_after is None or not evidence.get('load_aborted_at')
                        or datetime.fromisoformat(evidence['load_aborted_at']) < datetime.fromisoformat(cancelled_after)
                        or expired or monotonic() >= deadline):
                    raise GenerationFailure('CANCELLATION_UNCONFIRMED')
                return {'purpose': 'technical_cleanup_only', 'model': self.configuration.model, 'digest': self.configuration.digest,
                        'seconds': monotonic() - started, 'slot_released': True,
                        'verification': 'container_load_abort_and_process_tree', 'container_evidence': evidence}
            with self.request('/api/chat', max(0.001, deadline - monotonic()), {
                'model': self.configuration.model, 'messages': [{'role': 'user', 'content': 'Reply OK.'}],
                'stream': False, 'options': {**OPTIONS, 'num_ctx': self.configuration.num_ctx, 'num_predict': 1},
            }) as response:
                result = json.loads(response.read(65537))
            if expired or monotonic() >= deadline or result.get('model') != self.configuration.model or result.get('done') is not True:
                raise GenerationFailure('CANCELLATION_UNCONFIRMED')
            return {'purpose': 'technical_cleanup_only', 'model': self.configuration.model, 'digest': self.configuration.digest,
                    'num_predict': 1, 'seconds': monotonic() - started, 'slot_released': True}
        except (GenerationFailure, OSError, ValueError, TypeError, KeyError, HTTPException) as error:
            raise GenerationFailure('CANCELLATION_UNCONFIRMED') from error
        finally:
            finished.set()
            self.interrupt()
            watcher.join(timeout=0.1)

    def generate(self, context, budget, method, publish, cancel=None, *, seed=42, temperature=0):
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
            if method not in {'A', 'C'} or set(context) != {'buggy_code', 'requirements', 'interface'}:
                raise GenerationFailure('INVALID_CONTEXT')
            try:
                target = Target(**context['interface'])
                if not all(isinstance(context[key], str) and context[key] for key in ('buggy_code', 'requirements')):
                    raise ValueError('Empty Buggy or requirements')
            except (TypeError, ValueError, AttributeError) as error:
                raise GenerationFailure('INVALID_CONTEXT') from error
            self.readiness(remaining())
            reset_started = monotonic()
            if self.cold:
                with self.request('/api/generate', remaining(), {'model': self.configuration.model, 'keep_alive': 0}) as response:
                    unloaded = json.loads(response.read(65537))
                if not isinstance(unloaded, dict) or unloaded.get('done') is not True or unloaded.get('done_reason') != 'unload':
                    raise GenerationFailure('CACHE_RESET_UNCONFIRMED')
            while True:
                with self.request('/api/ps', remaining()) as response:
                    loaded = json.loads(response.read(65537)).get('models')
                if not isinstance(loaded, list):
                    raise GenerationFailure('CACHE_RESET_UNCONFIRMED')
                matches = any(item.get('digest') == self.configuration.digest or
                              item.get('name') == self.configuration.model or
                              item.get('model') == self.configuration.model for item in loaded)
                if not self.cold:
                    if not matches:
                        raise GenerationFailure('MODEL_NOT_WARM')
                    break
                if not matches:
                    break
                sleep(min(0.1, remaining()))
            reset_seconds = monotonic() - reset_started
            instruction = self.prompts[method]
            options = {**OPTIONS, 'seed': seed, 'temperature': temperature,
                       'num_ctx': self.configuration.num_ctx, 'num_predict': self.configuration.num_predict}
            body = {'model': self.configuration.model, 'stream': True, 'format': response_schema(method, self.artifact_version),
                    'options': options, 'truncate': False, 'shift': False,
                    'messages': [{'role': 'system', 'content': instruction},
                                 {'role': 'user', 'content': json.dumps(context)}]}
            if self.capture_stream:
                body['think'] = False
            service_instance = None
            try:
                observation = json.loads(Path('/ollama-state/status.json').read_text())
                if isinstance(observation, dict) and isinstance(observation.get('instance'), str):
                    service_instance = observation['instance']
            except (OSError, ValueError):
                pass  # Missing evidence never authorizes the restarted-instance cleanup path.
            publish({'type': 'started', 'model': self.configuration.model, 'digest': self.configuration.digest, 'service_instance': service_instance,
                     'prompt_sha256': sha256(instruction.encode()).hexdigest(),
                     'prompt': instruction, 'schema': body['format'], 'parameters': options,
                     'cache_reset': {'model_unloaded': self.cold, 'seconds': reset_seconds}})
            publish({'type': 'request', 'body': body, 'prompt_version': self.prompt_version,
                     'request_sha256': sha256(json.dumps(body).encode()).hexdigest(),
                     'context_sha256': content_hash(context)})
            terminal = None
            with self.request('/api/chat', remaining(), body) as response:
                while True:
                    remaining()
                    line = response.readline(65537)
                    if line and self.capture_stream:
                        publish({'type': 'response_line', 'hex': line.hex()})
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
                        detail = str(event['error'])
                        publish({'type': 'provider_error', 'detail': detail})
                        normalized = detail.lower()
                        if any(word in normalized for word in ('context length', 'context window', 'input length', 'too long')):
                            raise GenerationFailure('CONTEXT_LIMIT_EXCEEDED')
                        raise GenerationFailure('RESOURCE_EXHAUSTED' if 'memory' in normalized else 'PROVIDER_ERROR')
                    if event.get('model') != self.configuration.model:
                        raise GenerationFailure('MODEL_MISMATCH')
                    chunk = event.get('message', {}).get('content', '')
                    if not isinstance(chunk, str):
                        raise GenerationFailure('INCOMPLETE_RESPONSE')
                    text += chunk
                    if len(text) > self.response_limit:
                        raise GenerationFailure('RESULT_TOO_LARGE')
                    if chunk:
                        publish({'type': 'delta', 'text': chunk})
                    if event.get('done') is True:
                        terminal = event
                        break
            if terminal:
                publish({'type': 'response_terminal', 'done_reason': terminal.get('done_reason'),
                         'prompt_eval_count': terminal.get('prompt_eval_count'),
                         'prompt_eval_cached_count': terminal.get('prompt_eval_cached_count'),
                         'eval_count': terminal.get('eval_count'), 'response_bytes': len(text.encode()),
                         'load_duration_ns': terminal.get('load_duration'),
                         'prompt_eval_duration_ns': terminal.get('prompt_eval_duration'),
                         'eval_duration_ns': terminal.get('eval_duration'),
                         'total_duration_ns': terminal.get('total_duration')})
            if terminal and terminal.get('done_reason') == 'length':
                raise GenerationFailure('OUTPUT_LIMIT_EXCEEDED')
            if not terminal or terminal.get('done_reason') != 'stop':
                raise GenerationFailure('INCOMPLETE_RESPONSE')
            try:
                result = json.loads(text)
                code = build_artifact(result, method, target, artifact_version=self.artifact_version)
            except (TypeError, ValueError) as error:
                publish({'type': 'artifact_rejected', 'detail': str(error)})
                raise GenerationFailure('ARTIFACT_CONTRACT') from error
            remaining()
            with self.request('/api/ps', remaining()) as response:
                loaded = json.loads(response.read(65537))
            models = [item for item in loaded.get('models', []) if item.get('name') == self.configuration.model]
            if len(models) != 1 or models[0].get('digest') != self.configuration.digest:
                raise GenerationFailure('MODEL_MISMATCH')
            if models[0].get('context_length') != self.configuration.num_ctx or not models[0].get('size_vram'):
                raise GenerationFailure('RUNTIME_MISMATCH')
            remaining()
            publish({'type': 'completed', 'result': result, 'model': self.configuration.model, 'digest': self.configuration.digest,
                     'runtime': models[0], 'generation_seconds': monotonic() - start,
                     'prompt_eval_cached_count': terminal.get('prompt_eval_cached_count'),
                     'prompt_eval_count': terminal.get('prompt_eval_count'), 'eval_count': terminal.get('eval_count')})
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
