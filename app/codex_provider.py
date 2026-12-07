"""Worker client for the locally admitted WSL Generation Service."""

import json
import os
import ssl
import socket
import threading
from http.client import HTTPSConnection, HTTPException
from collections.abc import Callable, Iterable
from math import ceil
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import UUID, uuid4

from app.llm_provider import GenerationFailure
from app.protocol_v2 import (ACCUMULATED_ARTIFACT, ACCUMULATED_PROMPT, ACCUMULATED_PROMPTS,
                             ACCUMULATED_PROTOCOL, ARTIFACT_VERSION, PROMPTS, PROMPT_VERSION, TYPED_ARTIFACT,
                             TYPED_PROMPT, TYPED_PROMPTS, TYPED_PROTOCOL, Target,
                             build_artifact, content_hash, response_schema)

MODEL = "gpt-6.2-sol"
MAX_GATEWAY_REQUEST_BYTES = 32_768
MAX_GATEWAY_EVENT_BYTES = 262_144


def versioned_requirements(prompt, interface, requirements, schema):
    return (prompt + "\n\nPublic interface: " + json.dumps(interface) + "\n\n" + requirements
            + "\n\nPut the JSON result in the answer string. Result schema: " + json.dumps(schema))


ERRORS = {
    "AUTH_REQUIRED", "BUDGET_EXHAUSTED", "INCOMPLETE_RESPONSE", "INVALID_RESULT",
    "ISOLATION_VIOLATION", "MODEL_MISMATCH", "PROVIDER_ERROR", "PROVIDER_UNAVAILABLE",
    "RESULT_TOO_LARGE", "SERVICE_UNAVAILABLE", "WAITING_FOR_QUOTA",
    'CANCELLED', 'READINESS_BUSY',
}
METHOD_PROMPTS = {
    "A": (
        "Return Python source only in answer. Define CHECK with keys id, arguments and preconditions. "
        "Choose concrete JSON-compatible arguments. Define oracle(*arguments) returning a bool. "
        "If there are preconditions, define precondition(*arguments) returning a bool."
    ),
    "C": (
        "Return Python source only in answer. Define CHECK with keys id, arguments and preconditions. "
        "Use empty arguments and define strategy() returning a Hypothesis strategy of JSON-compatible "
        "argument lists. Define oracle(*arguments) returning a bool independently of the strategy. "
        "If there are preconditions, define precondition(*arguments) returning a bool."
    ),
}
PILOT_PROMPT = (
    "The public entry point is imported as from youtube_dl.utils import match_str. "
    "Use the supplied functional requirements as the oracle contract. "
    "Do not call tools or access external resources. Do not use Markdown fences."
)


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class InterruptibleHTTPS(HTTPSHandler):
    def __init__(self, owner, context):
        super().__init__(context=context)
        self.owner = owner

    def https_open(self, request):
        def connect(*args, **kwargs):
            connection = HTTPSConnection(*args, **kwargs)
            self.owner.connection = connection
            return connection
        response = self.do_open(connect, request, context=self._context)
        self.owner.stream_socket = response.fp.raw._sock
        return response


def consume_events(lines: Iterable[bytes], publish: Callable[[dict], None], *, retain_errors=False) -> str:
    started = False
    for line in lines:
        if retain_errors and len(line) > MAX_GATEWAY_EVENT_BYTES:
            publish({'type': 'response_rejected', 'code': 'RESULT_TOO_LARGE', 'bytes': len(line)})
            raise GenerationFailure('RESULT_TOO_LARGE')
        try:
            event = json.loads(line)
        except ValueError as exc:
            if retain_errors:
                publish({'type': 'response_rejected', 'code': 'INCOMPLETE_RESPONSE',
                         'raw': line.decode('utf-8', errors='replace')})
            raise GenerationFailure("INCOMPLETE_RESPONSE") from exc
        if not isinstance(event, dict):
            raise GenerationFailure("INCOMPLETE_RESPONSE")
        kind = event.get("type")
        if kind == "started":
            if started or event.get("model") != MODEL:
                raise GenerationFailure("MODEL_MISMATCH")
            started = True
        elif kind == "error":
            if retain_errors:
                publish(event)
            code = event.get("code")
            raise GenerationFailure(code if isinstance(code, str) and code in ERRORS else "PROVIDER_ERROR")
        elif kind == "interrupted":
            raise GenerationFailure("BUDGET_EXHAUSTED")
        elif kind == "completed":
            result = event.get("result")
            if not started or not isinstance(result, dict) or not isinstance(result.get("answer"), str):
                if retain_errors:
                    publish({'type': 'response_rejected', 'code': 'INVALID_RESULT', 'event': event})
                raise GenerationFailure("INVALID_RESULT")
            publish(event)
            return result["answer"]
        elif kind != "delta" or not started or not isinstance(event.get("text"), str):
            raise GenerationFailure("INCOMPLETE_RESPONSE")
        publish(event)
    raise GenerationFailure("INCOMPLETE_RESPONSE")


class CodexProvider:
    def __init__(self, path: str | None = None):
        try:
            self.config_path = path or os.environ['CODEX_GATEWAY_CONFIG']
            config = json.loads(Path(self.config_path).read_text(encoding="utf-8"))
            base = urlsplit(config["url"])
            if base.scheme != "https" or not base.hostname or base.username or base.password or any(
                (base.path not in {"", "/"}, base.query, base.fragment)
            ):
                raise ValueError("Expected a private HTTPS origin")
            self.base = config["url"].rstrip("/")
            self.token = config["token"]
            if not isinstance(self.token, str) or len(self.token) < 32 or not self.token.isprintable():
                raise ValueError("Invalid gateway token")
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            tls.load_verify_locations(cadata=config["certificate"])
        except (KeyError, TypeError, ValueError, OSError) as exc:
            raise GenerationFailure("SERVICE_UNAVAILABLE") from exc
        self.connection = None
        self.stream_socket = None
        self.opener = build_opener(ProxyHandler({}), InterruptibleHTTPS(self, tls), RejectRedirects())

    def request(self, route, budget, data=None):
        self.connection = None
        self.stream_socket = None
        request = Request(
            self.base + route, data=None if data is None else json.dumps(data).encode(),
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
        )
        try:
            return self.opener.open(request, timeout=budget)
        except HTTPError as exc:
            with exc:
                try:
                    response = json.load(exc)
                    code = response.get("code") if isinstance(response, dict) else None
                except ValueError:
                    code = None
            raise GenerationFailure(code if isinstance(code, str) and code in ERRORS else "SERVICE_UNAVAILABLE") from exc
        except (URLError, OSError, HTTPException) as exc:
            raise GenerationFailure("SERVICE_UNAVAILABLE") from exc

    def readiness(self):
        try:
            with self.request("/readyz", 12) as response:
                data = json.load(response)
        except ValueError as exc:
            raise GenerationFailure("INVALID_READINESS") from exc
        except (OSError, HTTPException) as exc:
            raise GenerationFailure("SERVICE_UNAVAILABLE") from exc
        if data != {"status": "ready", "model": MODEL}:
            raise GenerationFailure("MODEL_MISMATCH")

    def begin_login(self):
        with self.request("/v1/login", 12, {}) as response:
            identifier = generation_id(response)
        with self.request(f"/v1/generations/{identifier}/events", 25) as response:
            try:
                event = json.loads(response.readline(2048))
                if (event.get("type") == "device_code"
                        and event.get("url") == "https://auth.openai.com/codex/device"
                        and isinstance(event.get("user_code"), str)):
                    return {"url": event["url"], "user_code": event["user_code"]}
            except (ValueError, AttributeError, OSError) as exc:
                raise GenerationFailure("AUTH_REQUIRED") from exc
        raise GenerationFailure("AUTH_REQUIRED")

    def interrupt_generation(self, identifier):
        if UUID(identifier).hex != identifier:
            raise GenerationFailure('INCOMPLETE_RESPONSE')
        deadline = monotonic() + 10
        cancellation_requested = False
        try:
            with self.request(f'/v1/generations/{identifier}/interrupt', 2, {}) as response:
                cancellation_requested = json.load(response).get('accepted') is True
        except GenerationFailure:
            pass
        while monotonic() < deadline:
            with self.request(f'/v1/generations/{identifier}/state', min(2, deadline - monotonic())) as response:
                state = json.load(response)
            if (not isinstance(state, dict) or state.get('id') != identifier
                    or not all(isinstance(state.get(key), bool) for key in ('started', 'terminal', 'finished'))):
                raise GenerationFailure('INCOMPLETE_RESPONSE')
            if state['finished']:
                return
            if state['started'] and not state['terminal'] and not cancellation_requested:
                try:
                    with self.request(f'/v1/generations/{identifier}/interrupt', max(0.001, min(2, deadline - monotonic())), {}) as response:
                        cancellation_requested = json.load(response).get('accepted') is True
                except GenerationFailure:
                    pass
            sleep(0.05)
        raise GenerationFailure('PROVIDER_UNAVAILABLE')

    def close_stream(self):
        connection = getattr(self, 'connection', None)
        active_socket = getattr(self, 'stream_socket', None) or (connection.sock if connection else None)
        if active_socket:
            try:
                active_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if connection:
            connection.close()

    def generate(self, context, budget, method, publish, cancel=None, *, versioned=False, protocol=None):
        typed = protocol == TYPED_PROTOCOL
        accumulated = protocol == ACCUMULATED_PROTOCOL
        versioned = versioned or typed or accumulated
        prompts, prompt_version, artifact_version = (
            (ACCUMULATED_PROMPTS, ACCUMULATED_PROMPT, ACCUMULATED_ARTIFACT) if accumulated else
            (TYPED_PROMPTS, TYPED_PROMPT, TYPED_ARTIFACT) if typed else
            (PROMPTS, PROMPT_VERSION, ARTIFACT_VERSION)
        )
        start = monotonic()
        deadline = start + budget
        identifier = uuid4().hex
        sent = False
        finished = threading.Event()

        def remaining():
            if cancel is not None and cancel.is_set():
                raise GenerationFailure('CANCELLED')
            left = deadline - monotonic()
            if left <= 0:
                raise GenerationFailure("BUDGET_EXHAUSTED")
            return left

        def guard():
            while not finished.wait(0.02):
                if (cancel is not None and cancel.is_set()) or monotonic() >= deadline:
                    self.close_stream()
        watcher = threading.Thread(target=guard, daemon=True)
        watcher.start()

        try:
            remaining()
            if versioned:
                if method not in prompts or set(context) != {"buggy_code", "requirements", "interface"}:
                    raise GenerationFailure("INVALID_CONTEXT")
                try:
                    target = Target(**context["interface"])
                    if not all(isinstance(context[key], str) and context[key] for key in ("buggy_code", "requirements")):
                        raise ValueError("Empty Buggy or requirements")
                except (TypeError, ValueError) as error:
                    raise GenerationFailure("INVALID_CONTEXT") from error
                schema = response_schema(method, artifact_version)
                requirements = versioned_requirements(prompts[method], context["interface"], context["requirements"], schema)
            else:
                requirements = PILOT_PROMPT + "\n\n" + METHOD_PROMPTS[method] + "\n\n" + context["requirements"]
            publish({'type': 'generation_reserved', 'id': identifier})
            payload = {
                'generation_id': identifier,
                "context": context["buggy_code"],
                "requirements": requirements,
                "budget_ms": max(100, ceil(remaining() * 1000)),
            }
            if accumulated:
                size = len(json.dumps(payload).encode())
                if size > MAX_GATEWAY_REQUEST_BYTES:
                    publish({'type': 'request_rejected', 'code': 'INPUT_TOO_LARGE', 'bytes': size})
                    raise GenerationFailure('INPUT_TOO_LARGE')
            publish({'type': 'request', 'model': MODEL, 'payload': payload,
                     **({'prompt_version': prompt_version, 'context_sha256': content_hash(context),
                         'schema': schema, 'request_sha256': content_hash(payload)} if versioned else {})})
            sent = True
            with self.request("/v1/generations", remaining(), payload) as response:
                if generation_id(response) != identifier:
                    raise GenerationFailure('INCOMPLETE_RESPONSE')
            with self.request(f"/v1/generations/{identifier}/events", remaining()) as stream:
                def in_budget(event):
                    remaining()
                    publish(event)
                code = consume_events(stream, in_budget, retain_errors=accumulated)
        except (GenerationFailure, TimeoutError, OSError, HTTPException) as exc:
            if cancel is not None and cancel.is_set():
                raise GenerationFailure('CANCELLED') from exc
            if isinstance(exc, TimeoutError) or getattr(exc, 'code', None) == "BUDGET_EXHAUSTED" or monotonic() >= deadline:
                if identifier:
                    try:
                        with self.request(f"/v1/generations/{identifier}/interrupt", 1, {}):
                            pass
                    except GenerationFailure:
                        pass
                raise GenerationFailure("BUDGET_EXHAUSTED") from exc
            if isinstance(exc, GenerationFailure):
                raise
            raise GenerationFailure('INCOMPLETE_RESPONSE') from exc
        finally:
            finished.set()
            self.close_stream()
            watcher.join(timeout=0.1)
            if sent and cancel is not None and cancel.is_set():
                try:
                    CodexProvider(self.config_path).interrupt_generation(identifier)
                except (GenerationFailure, OSError) as exc:
                    raise GenerationFailure('CANCELLATION_UNCONFIRMED') from exc
        remaining()
        if versioned:
            try:
                code = build_artifact(json.loads(code), method, target, artifact_version=artifact_version)
            except (TypeError, ValueError) as error:
                publish({'type': 'artifact_rejected', 'detail': str(error)})
                raise GenerationFailure('ARTIFACT_CONTRACT') from error
        remaining()
        return code, monotonic() - start


def generation_id(response):
    try:
        identifier = json.load(response).get("id")
        if UUID(identifier).hex != identifier:
            raise ValueError("Invalid generation ID")
    except (ValueError, TypeError, AttributeError) as exc:
        raise GenerationFailure("INCOMPLETE_RESPONSE") from exc
    return identifier
