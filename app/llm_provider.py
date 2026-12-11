"""Shared generation boundary; transport failures never imply recoverable quota."""
from collections.abc import Callable
from typing import Protocol


class GenerationFailure(Exception):
    def __init__(self, code: str, generation_seconds=0.0, *, evidence=None):
        super().__init__(code)
        self.code = code
        self.generation_seconds = generation_seconds
        self.evidence = evidence or {}


class LLMProvider(Protocol):
    def readiness(self): ...

    def generate(self, context: dict[str, str], budget: float, method: str,
                 publish: Callable[[dict], None], cancel=None) -> tuple[str, float]: ...


class MockProvider:
    def __init__(self, scenario='success', attempt=1):
        self.scenario = scenario
        self.attempt = attempt

    def readiness(self):
        return {'status': 'ready', 'model': 'Mock'}

    def generate(self, context, budget, method, publish, cancel=None):
        from app.mock import generate_mock
        if cancel is not None and cancel.is_set():
            raise GenerationFailure('CANCELLED')
        if self.scenario == 'quota_recover' and self.attempt <= 2:
            publish({'type': 'delta', 'text': 'discarded synthetic partial response'})
            raise GenerationFailure('WAITING_FOR_QUOTA')
        failures = {'network_error': 'NETWORK_ERROR', 'authorization_error': 'AUTH_REQUIRED',
                    'unknown_error': 'UNKNOWN_PROVIDER_ERROR', 'incomplete': 'INCOMPLETE_RESPONSE',
                    'local_unavailable': 'SERVICE_UNAVAILABLE'}
        if self.scenario in failures and self.attempt == 1:
            raise GenerationFailure(failures[self.scenario])
        return generate_mock(context, budget, 'success' if self.scenario == 'quota_recover' or self.scenario in failures else self.scenario, method, cancel)
