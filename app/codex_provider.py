"""Worker client for the locally admitted WSL Generation Service."""

import json
import os
import ssl
from collections.abc import Callable, Iterable
from math import ceil
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import UUID

from app.llm_provider import GenerationFailure

MODEL = "gpt-6.2-sol"
ERRORS = {
    "AUTH_REQUIRED", "BUDGET_EXHAUSTED", "INCOMPLETE_RESPONSE", "INVALID_RESULT",
    "ISOLATION_VIOLATION", "MODEL_MISMATCH", "PROVIDER_ERROR", "PROVIDER_UNAVAILABLE",
    "RESULT_TOO_LARGE", "SERVICE_UNAVAILABLE", "WAITING_FOR_QUOTA",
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


def consume_events(lines: Iterable[bytes], publish: Callable[[dict], None]) -> str:
    started = False
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise GenerationFailure("INCOMPLETE_RESPONSE") from exc
        if not isinstance(event, dict):
            raise GenerationFailure("INCOMPLETE_RESPONSE")
        kind = event.get("type")
        if kind == "started":
            if started or event.get("model") != MODEL:
                raise GenerationFailure("MODEL_MISMATCH")
            started = True
        elif kind == "error":
            code = event.get("code")
            raise GenerationFailure(code if isinstance(code, str) and code in ERRORS else "PROVIDER_ERROR")
        elif kind == "interrupted":
            raise GenerationFailure("BUDGET_EXHAUSTED")
        elif kind == "completed":
            result = event.get("result")
            if not started or not isinstance(result, dict) or not isinstance(result.get("answer"), str):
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
            config = json.loads(Path(path or os.environ["CODEX_GATEWAY_CONFIG"]).read_text(encoding="utf-8"))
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
        self.opener = build_opener(ProxyHandler({}), HTTPSHandler(context=tls), RejectRedirects())

    def request(self, route, budget, data=None):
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
        except (URLError, OSError) as exc:
            raise GenerationFailure("SERVICE_UNAVAILABLE") from exc

    def readiness(self):
        with self.request("/readyz", 12) as response:
            data = json.load(response)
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
        while monotonic() < deadline:
            with self.request(f'/v1/generations/{identifier}/state', min(2, deadline - monotonic())) as response:
                state = json.load(response)
            if (not isinstance(state, dict) or state.get('id') != identifier
                    or not all(isinstance(state.get(key), bool) for key in ('started', 'terminal', 'finished'))):
                raise GenerationFailure('INCOMPLETE_RESPONSE')
            if state['finished']:
                return
            if state['started'] and not state['terminal']:
                try:
                    with self.request(f'/v1/generations/{identifier}/interrupt', min(2, deadline - monotonic()), {}):
                        pass
                except GenerationFailure:
                    pass
            sleep(0.05)
        raise GenerationFailure('PROVIDER_UNAVAILABLE')

    def generate(self, context, budget, method, publish):
        start = monotonic()
        deadline = start + budget
        identifier = None

        def remaining():
            left = deadline - monotonic()
            if left <= 0:
                raise GenerationFailure("BUDGET_EXHAUSTED")
            return left

        try:
            with self.request("/v1/generations", remaining(), {
                "context": context["buggy_code"],
                "requirements": PILOT_PROMPT + "\n\n" + METHOD_PROMPTS[method] + "\n\n" + context["requirements"],
                "budget_ms": max(100, ceil(remaining() * 1000)),
            }) as response:
                identifier = generation_id(response)
            publish({'type': 'generation_created', 'id': identifier})
            with self.request(f"/v1/generations/{identifier}/events", remaining()) as stream:
                def in_budget(event):
                    remaining()
                    publish(event)
                code = consume_events(stream, in_budget)
        except TimeoutError as exc:
            raise GenerationFailure("BUDGET_EXHAUSTED") from exc
        except GenerationFailure as exc:
            if exc.code == "BUDGET_EXHAUSTED" or monotonic() >= deadline:
                if identifier:
                    try:
                        with self.request(f"/v1/generations/{identifier}/interrupt", 1, {}):
                            pass
                    except GenerationFailure:
                        pass
                raise GenerationFailure("BUDGET_EXHAUSTED") from exc
            raise
        return code, monotonic() - start


def generation_id(response):
    try:
        identifier = json.load(response).get("id")
        if UUID(identifier).hex != identifier:
            raise ValueError("Invalid generation ID")
    except (ValueError, TypeError, AttributeError) as exc:
        raise GenerationFailure("INCOMPLETE_RESPONSE") from exc
    return identifier
