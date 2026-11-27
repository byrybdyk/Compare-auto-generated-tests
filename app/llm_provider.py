"""Shared generation boundary; transport failures never imply recoverable quota."""
from collections.abc import Callable
from typing import Protocol


class GenerationFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class LLMProvider(Protocol):
    def readiness(self): ...

    def generate(self, context: dict[str, str], budget: float, method: str,
                 publish: Callable[[dict], None]) -> tuple[str, float]: ...


class MockProvider:
    def __init__(self, scenario='success'):
        self.scenario = scenario

    def readiness(self):
        return {'status': 'ready', 'model': 'Mock'}

    def generate(self, context, budget, method, publish):
        from app.mock import generate_mock
        return generate_mock(context, budget, self.scenario, method)
