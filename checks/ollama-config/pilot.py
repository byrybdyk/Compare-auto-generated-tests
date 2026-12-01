"""Use the production provider, controller, budgets and Runner on reserved fixtures."""
import argparse
import inspect
import json
import re
import time
from dataclasses import asdict
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from app.codex_provider import CodexProvider, MODEL as CODEX_MODEL
from app.llm_provider import GenerationFailure
from app.ollama_provider import OllamaConfiguration, OllamaProvider, MODEL, DIGEST
from app.protocol_v2 import TYPED_PROTOCOL, Target, VERSION
from app.run_queue import plan_runs
from app.seed_plan import materialize
from app.versioned_run import run_versioned
from workloads import WORKLOADS


MODELS = {
    '3b': (MODEL, DIGEST),
    '7b': ('qwen2.5-coder:7b', 'dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364'),
    '4b': ('qwen3:4b-instruct-2507-q4_K_M', None),
}
BUDGET = 120


def matches_schema(value, schema):
    """Evaluate the JSON Schema subset used by the frozen response contract."""
    data_type = schema.get('type')
    if data_type == 'object':
        return (isinstance(value, dict) and set(schema.get('required', [])) <= value.keys()
                and all(matches_schema(item, schema.get('properties', {}).get(key, {}))
                        if key in schema.get('properties', {}) else schema.get('additionalProperties', True)
                        for key, item in value.items()))
    if data_type == 'array':
        return (isinstance(value, list) and schema.get('minItems', 0) <= len(value)
                <= schema.get('maxItems', float('inf'))
                and all(matches_schema(item, schema.get('items', {})) for item in value))
    if data_type == 'string':
        return (isinstance(value, str) and len(value) >= schema.get('minLength', 0)
                and ('pattern' not in schema or re.search(schema['pattern'], value) is not None))
    if data_type is not None:
        raise ValueError(f'Unsupported schema type {data_type}')
    return True


def execute(run_id, revision, code, digest, budget, phase, candidate, seeds, protocol=VERSION, defect='synthetic-admission'):
    stream = phase in ('search', 'explore')
    job = {'run_id': run_id, 'defect': defect, 'revision': revision,
           'environment': 'python-3.7', 'artifact_sha256': digest, 'code': code,
           'budget': budget, 'phase': phase, 'protocol': protocol, 'selection': candidate,
           'hypothesis_seed': seeds['hypothesis_search' if revision == 'buggy' else 'hypothesis_explore']}
    request = Request('http://runner:8000/jobs' + ('/search' if stream else ''),
                      data=json.dumps(job).encode(), headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=budget + 20) as response:
        if not stream:
            return json.load(response)
        candidates = []
        for line in response:
            event = json.loads(line)
            if 'result' in event:
                return {**event['result'], 'candidates': candidates}
            candidates.append(event['arguments'])
    raise RuntimeError('No terminal Runner result')


def run_cell(configuration, case, run, protocol=VERSION, defect='synthetic-admission'):
    begin = time.time()
    run_id = uuid4().hex
    function, full, short = case
    target = Target(function.__module__, function.__name__, str(inspect.signature(function)))
    context = {'buggy_code': inspect.getsource(inspect.getmodule(function)),
               'requirements': full if run['requirements'] == 'Full' else short,
               'interface': asdict(target)}
    codex = configuration is None
    provider = CodexProvider() if codex else OllamaProvider(configuration)
    provider_events, events, phases = [], [], []
    artifact = None
    generation_seconds = None

    def generate(inputs, budget):
        nonlocal artifact, generation_seconds
        start = time.monotonic()
        try:
            options = {'versioned': True, 'protocol': protocol} if codex else {'seed': run['seeds']['llm'], 'temperature': 0.2}
            artifact, generation_seconds = provider.generate(
                inputs, budget, run['method'], provider_events.append, **options)
            return artifact, generation_seconds
        finally:
            if generation_seconds is None:
                generation_seconds = time.monotonic() - start

    def evaluate(revision, code, digest, budget, phase, candidate):
        try:
            result = execute(run_id, revision, code, digest, budget, phase, candidate, run['seeds'], protocol, defect)
        except (URLError, TimeoutError, ValueError, RuntimeError) as error:
            result = {'status': 'INFRASTRUCTURE_ERROR', 'detail': str(error), 'completed_checks': 0}
        phases.append({'revision': revision, 'phase': phase, 'result': result, 'budget': budget,
                       'artifact_sha256': digest, 'selection': candidate})
        return result

    error = None
    try:
        run_versioned(run['method'], context, BUDGET, generate, evaluate, events.append, protocol=protocol)
    except GenerationFailure as failure:
        error = failure.code
    request = next((e for e in provider_events if e['type'] == 'request'), None)
    terminal = next((e for e in provider_events if e['type'] == 'response_terminal'), {})
    runtime = next((e.get('runtime') for e in provider_events if e['type'] == 'completed'), None)
    raw = ''.join(e['text'] for e in provider_events if e['type'] == 'delta')
    if codex:
        raw = next((e['result']['answer'] for e in provider_events if e['type'] == 'completed'), raw)
    try:
        schema = request.get('schema') if codex and request else request['body']['format'] if request else None
        schema_valid = bool(schema and matches_schema(json.loads(raw), schema))
    except ValueError:
        schema_valid = False
    return {'id': run_id, 'fixture': function.__name__, 'method': run['method'], 'requirements': run['requirements'],
            'configuration': {'provider': 'Codex', 'model': CODEX_MODEL} if codex else asdict(configuration),
            **({} if codex else {'temperature': 0.2}), 'seed_plan': run,
            'protocol_version': protocol, 'started_epoch': begin, 'finished_epoch': time.time(), 'budget': BUDGET,
            'source_bytes': len(context['buggy_code'].encode()), 'requirements_bytes': len(context['requirements'].encode()),
            'generation_seconds': generation_seconds, 'remaining_seconds': max(0, BUDGET - generation_seconds),
            'terminal': terminal, 'schema_valid': schema_valid, 'contract_valid': artifact is not None,
            'artifact_bytes': len(artifact.encode()) if artifact else None, 'artifact': artifact,
            'response_bytes': len(raw.encode()), 'runtime': runtime, 'error': error,
            'phases': phases, 'provider_events': provider_events, 'events': events}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('split', choices=WORKLOADS)
    parser.add_argument('model', choices=[*MODELS, 'codex'])
    parser.add_argument('num_ctx', type=int, nargs='?')
    parser.add_argument('num_predict', type=int, nargs='?')
    parser.add_argument('--digest')
    parser.add_argument('--typed', action='store_true')
    args = parser.parse_args()
    if args.typed and args.model != 'codex':
        parser.error('Typed admission is reserved for Codex')
    if args.model == 'codex':
        if any(value is not None for value in (args.num_ctx, args.num_predict, args.digest)):
            parser.error('Ollama settings are unsupported for Codex')
        CodexProvider().readiness()
        configuration = None
    else:
        if args.num_ctx is None or args.num_predict is None:
            parser.error('Supply num_ctx and num_predict for Ollama')
        model, pinned = MODELS[args.model]
        if pinned is not None and args.digest and args.digest != pinned:
            parser.error('Installed model differs from its pinned digest')
        if not (pinned or args.digest):
            parser.error('Supply the confirmed digest of the installed fallback')
        configuration = OllamaConfiguration(model, pinned or args.digest, args.num_ctx, args.num_predict)
    modes, seed = (['Full'], 43031) if args.split == 'tuning' else (['Full', 'Short'], 52163)
    cases, protocol, defect = WORKLOADS[args.split], VERSION, 'synthetic-admission'
    if args.typed:
        protocol = TYPED_PROTOCOL
        if args.split == 'tuning':
            from typed_workloads import WORKLOADS as typed_cases
            cases, seed, defect = typed_cases, 63017, 'synthetic-typed'
    for case in cases:
        for run in materialize(plan_runs(modes, 1, BUDGET, ['A', 'C'])['runs'], case[0].__name__, seed, 'sequential'):
            print(json.dumps(run_cell(configuration, case, run, protocol, defect), ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
