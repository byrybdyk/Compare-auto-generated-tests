"""Opt-in Ollama generation-4 transport for local technical admission."""
from app.ollama_provider import OllamaProvider
from app.protocol_v2 import (
    ACCUMULATED_ARTIFACT, ACCUMULATED_EXECUTION, ACCUMULATED_PROMPT,
    ACCUMULATED_PROMPTS, ACCUMULATED_PROTOCOL, ACCUMULATED_MAX_ARTIFACT_BYTES,
)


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

    def __init__(self, configuration, *, warm=False):
        super().__init__(configuration)
        self.cold = not warm
