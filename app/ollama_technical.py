"""Opt-in Ollama generation-4 transport for local technical admission."""
import json

from app.ollama_provider import OllamaProvider
from app.protocol_v2 import (
    ACCUMULATED_ARTIFACT, ACCUMULATED_EXECUTION, ACCUMULATED_PROMPT,
    ACCUMULATED_PROMPTS, ACCUMULATED_PROTOCOL, ACCUMULATED_MAX_ARTIFACT_BYTES,
)

COMPACT_PROMPT = 'universal-4-compact-1'
COMPACT_SHARED = (
    'Write a small, diverse suite of executable Python 3.7 tests from the requirements. '
    'Buggy is context only. Import the real target with from <interface.module> import <interface.name>. '
    'Never define or copy the target. Each oracle accepts the target arguments and returns a bool '
    'by calling the imported target and comparing with an independent expectation. Use try/except '
    'for specified exceptions. Cover distinct behavior and boundaries before adding cases. '
    'Return exactly one JSON object with checks and source, without Markdown. '
    'Give every check a unique ID and separately defined oracle. Use [] for no preconditions. '
    'The example is for an unrelated function. Replace the module, function and cases with the supplied interface and requirements. '
)
EXAMPLE_SOURCE = (
    'from sample_target import offset\n'
    'def positive(value):\n'
    '    return offset(value) == value + 1\n'
)
COMPACT_PROMPTS = {
    'A': COMPACT_SHARED + (
        'Use explicit args and kwargs per case. Encode nested tuples as {"$tuple":[items]} and '
        'dictionaries as {"$dict":[[key,value],...]}. Lists are arrays. Example: '
    ) + json.dumps({
        'checks': [{'id': 'positive', 'args': [2], 'kwargs': {}, 'preconditions': [], 'oracle': 'positive'}],
        'source': EXAMPLE_SOURCE,
    }, separators=(',', ':')),
    'C': COMPACT_SHARED + (
        'Define a separate zero-argument Hypothesis strategy for each property. '
        'Each draw returns {"args":[...],"kwargs":{...}} with native Python values preserving container types. Example: '
    ) + json.dumps({
        'checks': [{'id': 'positive', 'preconditions': [], 'oracle': 'positive', 'strategy': 'positive_inputs'}],
        'source': EXAMPLE_SOURCE + 'from hypothesis import strategies as st\n'
                  'def positive_inputs():\n'
                  '    return st.integers(min_value=1).map(lambda n: {"args": [n], "kwargs": {}})\n',
    }, separators=(',', ':')),
}


class OllamaTechnicalProvider(OllamaProvider):
    profile = 'ollama-technical-4'
    origin = 'http://127.0.0.1:18153'
    version = '0.40.21'
    protocol = ACCUMULATED_PROTOCOL
    prompts = ACCUMULATED_PROMPTS
    prompt_version = ACCUMULATED_PROMPT
    artifact_version = ACCUMULATED_ARTIFACT
    execution_version = ACCUMULATED_EXECUTION
    response_limit = ACCUMULATED_MAX_ARTIFACT_BYTES * 6
    capture_stream = True

    def __init__(self, configuration, *, warm=False, compact=False):
        super().__init__(configuration)
        self.cold = not warm
        if compact:
            self.prompt_version = COMPACT_PROMPT
            self.prompts = COMPACT_PROMPTS
