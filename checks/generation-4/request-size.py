"""Measure the exact gateway request encoding without calling a provider."""
import ast
import json
from pathlib import Path

from app.codex_provider import MAX_GATEWAY_REQUEST_BYTES, versioned_requirements
from app.pilot_targets import TARGETS
from app.protocol_v2 import ACCUMULATED_ARTIFACT, ACCUMULATED_PROMPTS, response_schema


def utf8(text):
    return len(text.encode('utf-8'))


def measure(source, interface, variants):
    definitions = [node for node in ast.parse(source).body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    main = next(node for node in definitions if node.name == interface['name'])
    static = {
        'target_bytes': utf8(ast.get_source_segment(source, main)),
        'dependent_function_bytes': {
            node.name: utf8(ast.get_source_segment(source, node)) for node in definitions if node is not main},
        'buggy_context_bytes': utf8(source),
    }
    for method, prompt in ACCUMULATED_PROMPTS.items():
        schema = response_schema(method, ACCUMULATED_ARTIFACT)
        for variant, requirements in variants.items():
            payload = dict(generation_id='0' * 32, context=source,
                           requirements=versioned_requirements(prompt, interface, requirements, schema),
                           budget_ms=120000)
            body_bytes = utf8(json.dumps(payload))
            context_wire_bytes = utf8(json.dumps(source)) - 2
            print(json.dumps({**static, 'method': method, 'variant': variant,
                              'requirements_bytes': utf8(requirements), 'prompt_bytes': utf8(prompt),
                              'schema_bytes': utf8(json.dumps(schema)), 'request_bytes': body_bytes,
                              'context_wire_bytes': context_wire_bytes,
                              'headroom_bytes': MAX_GATEWAY_REQUEST_BYTES - body_bytes}))


if __name__ == '__main__':
    pilot = Path('pilots/youtube-dl-1')
    measure((pilot / 'buggy-context.txt').read_text(encoding='utf-8'), TARGETS['youtube-dl-1'],
            {name: (pilot / f'{name}.txt').read_text(encoding='utf-8') for name in ('full', 'short')})
