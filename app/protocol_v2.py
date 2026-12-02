"""Versioned provider contract shared with the isolated Runner."""
import ast
import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from app.argument_wire import decode_call

VERSION = 'generation-2'
PROMPT_VERSION = 'universal-2'
ARTIFACT_VERSION = 'checks-2'
CLASSIFICATION_VERSION = 'execution-2'
TYPED_PROTOCOL = 'generation-3'
TYPED_PROMPT = 'universal-3'
TYPED_ARTIFACT = 'checks-3'
TYPED_EXECUTION = 'execution-3'
MAX_ARTIFACT_BYTES = 16_384
ACCUMULATED_PROTOCOL = 'generation-4'
ACCUMULATED_PROMPT = 'universal-4'
ACCUMULATED_ARTIFACT = 'checks-4'
ACCUMULATED_EXECUTION = 'execution-4'
ACCUMULATED_MAX_ARTIFACT_BYTES = 65_536
PROTOCOL_ARTIFACTS = {VERSION: ARTIFACT_VERSION, TYPED_PROTOCOL: TYPED_ARTIFACT,
                      ACCUMULATED_PROTOCOL: ACCUMULATED_ARTIFACT}
SUPPORTED_PROTOCOLS = tuple(PROTOCOL_ARTIFACTS)


@dataclass(frozen=True)
class Target:
    module: str
    name: str
    signature: str

    def __post_init__(self):
        if (not all(part.isidentifier() for part in self.module.split('.'))
                or not self.name.isidentifier() or not self.signature.startswith('(')):
            raise ValueError('Invalid public interface')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def content_hash(value):
    return sha256(canonical(value).encode()).hexdigest()


def argument_pair(value):
    if (not isinstance(value, dict) or set(value) != {'args', 'kwargs'}
            or not isinstance(value['args'], list) or not isinstance(value['kwargs'], dict)
            or not all(isinstance(key, str) for key in value['kwargs'])):
        raise ValueError('Expected an args list and a kwargs object')
    normalized = json.loads(canonical(value))
    if normalized != value:
        raise ValueError('Input changes during JSON round-trip')
    return normalized


def response_schema(method, artifact_version=ARTIFACT_VERSION):
    function_name = {'type': 'string', 'pattern': '^[A-Za-z_][A-Za-z0-9_]*$'}
    properties = {'id': {'type': 'string', 'minLength': 1},
                  'preconditions': {'type': 'array', 'items': function_name},
                  'oracle': function_name}
    if method == 'A':
        properties.update(args={'type': 'array', 'items': {}}, kwargs={'type': 'object'})
    else:
        properties.update(strategy=function_name)
    checks = {'type': 'array', 'minItems': 1,
              'items': {'type': 'object', 'properties': properties,
                        'required': list(properties), 'additionalProperties': False}}
    if method == 'C' and artifact_version != ACCUMULATED_ARTIFACT:
        checks['maxItems'] = 1
    return {'type': 'object', 'properties': {'checks': checks, 'source': {'type': 'string'}},
            'required': ['checks', 'source'], 'additionalProperties': False}


SHARED_PROMPT = (
    'Generate Python 3.7 tests using the supplied Buggy code, requirements and public interface. '
    'Return compact JSON. Source must import the target using the supplied module and name. '
    'Never copy or redefine the target. In checks, oracle, strategy and preconditions are function names '
    'defined in source, never expressions. Each oracle receives the target arguments and returns a bool '
    'comparing actual behavior with an independent expectation. For expected exceptions use try/except '
    'inside the oracle. No Markdown or tools. '
)
_EXAMPLE_ORACLE = ('from example_tools import increment\n'
                   'def oracle(value, *, step=1):\n'
                   '    return increment(value, step=step) == value + step\n')
PROMPTS = {
    'A': SHARED_PROMPT + (
        'Generate independent cases in one response. Choose how many distinct cases fit. '
        'Use distinct IDs and a separately named oracle for each check. Format example for an unrelated function: '
    ) + json.dumps({
        'checks': [{'id': 'offset', 'args': [2], 'kwargs': {'step': 3}, 'preconditions': [], 'oracle': 'oracle'}],
        'source': _EXAMPLE_ORACLE,
    }, separators=(',', ':')) + ' Use the supplied interface and requirements instead of the example.',
    'C': SHARED_PROMPT + (
        'Generate one property. Its strategy must produce {"args": [...], "kwargs": {...}} for the public signature. '
        'Format example for an unrelated function: '
    ) + json.dumps({
        'checks': [{'id': 'offset', 'preconditions': [], 'oracle': 'oracle', 'strategy': 'strategy'}],
        'source': _EXAMPLE_ORACLE + 'def strategy():\n'
                  '    from hypothesis import strategies as st\n'
                  '    return st.integers().map(lambda n: {"args": [n], "kwargs": {"step": 3}})\n',
    }, separators=(',', ':')) + ' Use the supplied interface and requirements instead of the example.',
}

TYPED_PROMPTS = {
    'A': PROMPTS['A'] + (
        ' In args and kwargs values, encode lists as JSON arrays, tuples as {"$tuple":[items]}, '
        'and dictionaries as {"$dict":[[key,value],...]}. Apply recursively to entries. '
        'The outer args array and kwargs object are ordinary JSON containers. '
        'Strings, finite numbers, booleans and null are direct JSON values.'
    ),
    'C': PROMPTS['C'] + (
        ' Strategy results are native Python values, not JSON tags. The outer args may be a list '
        'or tuple. Preserve list and tuple types inside args and kwargs. '
        'Use only lists, tuples, dictionaries, strings, finite numbers, booleans and None.'
    ),
}

ACCUMULATED_SHARED_PROMPT = (
    'Treat the supplied requirements as the specification of expected behavior. The Buggy implementation '
    'may contain defects. Derive independent expectations from the requirements instead of copying the '
    'implementation. Cover distinct behavior, boundaries, special values, optional values and combinations. '
    'Include invalid inputs only when the contract supports their expected behavior. Do not invent requirements. '
    'Handle target exceptions explicitly in the oracle, including unexpected exceptions and an expected exception '
    'that does not occur. Keep checks independent, deterministic and executable in Python 3.7. Prioritize '
    'meaningful diversity over repetition. Import the supplied public entry point and preserve argument types. '
    'Return one complete compact JSON object with checks and source, without Markdown. '
    'References to strategies, preconditions and oracles are names of functions defined in source. '
    'Each oracle receives the target arguments and returns a bool comparing behavior with an independent '
    'expectation. Supply a unique ID, a separately named oracle and an explicit list of preconditions for each '
    'check. Do not use tools, control budgets or configure Hypothesis. '
)

ACCUMULATED_PROMPTS = {
    'A': ACCUMULATED_SHARED_PROMPT + (
        'Generate a diverse suite of concrete tests in one response. Aim for 50–100 or more meaningful '
        'cases if the contract, complexity and response capacity support them. Choose a smaller complete '
        'suite when appropriate. Include explicit args and kwargs per case and avoid repetitive cases. '
        'Encode nested lists as arrays, tuples as {"$tuple":[items]} and dictionaries as '
        '{"$dict":[[key,value],...]}. Keep the outer args array and kwargs object untagged. '
        'Strings, finite numbers, booleans and null are direct JSON values.'
    ),
    'C': ACCUMULATED_SHARED_PROMPT + (
        'Generate a suite of independent properties with Hypothesis. Aim for 10–20 meaningful properties '
        'if the contract, complexity and response capacity support them. Choose a smaller complete suite '
        'when appropriate. Give each property its own strategy function with no arguments, returning '
        'a Hypothesis strategy. Draw diverse native Python inputs for distinct behaviors. Each draw must '
        'produce {"args": [...], "kwargs": {...}}, preserving lists, tuples and nested dictionaries. '
        'Use finite numbers, strings, bool and None for scalars. Keep the entire response executable.'
    ),
}


def _is_direct_return(function, tree, target):
    names = {target.name}
    modules = {target.module}
    for node in (*tree.body, *ast.walk(function)):
        if isinstance(node, ast.ImportFrom) and node.module == target.module:
            names.update(item.asname or item.name for item in node.names if item.name == target.name)
        if isinstance(node, ast.Import):
            modules.update(item.asname or item.name for item in node.names if item.name == target.module)
    callees = names | {f'{module}.{target.name}' for module in modules}
    return any(isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
               and ast.unparse(node.value.func) in callees for node in ast.walk(function))


def _validate(checks, source, method, target, artifact_version=ARTIFACT_VERSION):
    schema = response_schema(method, artifact_version)['properties']['checks']
    expected = set(schema['items']['required'])
    if not isinstance(checks, list) or not checks or ('maxItems' in schema and len(checks) > schema['maxItems']):
        raise ValueError('Invalid check collection')
    tree = ast.parse(source, feature_version=(3, 7))
    compile(tree, 'checks.py', 'exec')
    functions = {item.name: item for item in tree.body if isinstance(item, ast.FunctionDef)}
    if target.name in functions:
        raise ValueError('Generated source redefines the target')
    if target.module != 'builtins' and not any(
            (isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == target.module
             and any(item.name == target.name for item in node.names))
            or (isinstance(node, ast.Import) and any(item.name == target.module for item in node.names))
            for node in ast.walk(tree)):
        raise ValueError('Generated source does not import the target')
    seen = set()
    seen_oracles = set()
    seen_strategies = set()
    for check in checks:
        if not isinstance(check, dict) or set(check) != expected:
            raise ValueError('Invalid check fields')
        identifier = check['id']
        if not isinstance(identifier, str) or not identifier.strip() or identifier in seen:
            raise ValueError('Expected a unique check ID')
        seen.add(identifier)
        predicates = check['preconditions']
        if not isinstance(predicates, list):
            raise ValueError('Expected a list of preconditions')
        references = [check['oracle'], *predicates]
        if method == 'A':
            validate = decode_call if artifact_version in (TYPED_ARTIFACT, ACCUMULATED_ARTIFACT) else argument_pair
            validate({key: check[key] for key in ('args', 'kwargs')})
        else:
            references.append(check['strategy'])
        if not all(isinstance(name, str) and name in functions for name in references):
            raise ValueError('Referenced functions must be declared in source')
        if method == 'C' and artifact_version == ACCUMULATED_ARTIFACT:
            if check['strategy'] in seen_strategies:
                raise ValueError('Each property needs its own strategy function')
            seen_strategies.add(check['strategy'])
        if check['oracle'] in seen_oracles:
            raise ValueError('Each check needs its own oracle function')
        seen_oracles.add(check['oracle'])
        if _is_direct_return(functions[check['oracle']], tree, target):
            raise ValueError('Oracle directly returns the target result')


def build_artifact(result, method, target, *, artifact_version=ARTIFACT_VERSION):
    if method not in ('A', 'C') or not isinstance(result, dict) or set(result) != {'checks', 'source'}:
        raise ValueError('Invalid response envelope')
    source = result['source']
    if not isinstance(source, str):
        raise ValueError('Expected Python source')
    manifest = {'version': artifact_version, 'target': asdict(target),
                'method': method, 'checks': result['checks']}
    code = f'# {artifact_version}\n__benchmark_manifest__ = {manifest!r}\n{source}'
    read_artifact(code)
    return code


def read_artifact(code):
    header, separator, remainder = code.partition('\n')
    metadata, _, source = remainder.partition('\n')
    version = header[2:] if header.startswith('# ') else None
    if (version not in (ARTIFACT_VERSION, TYPED_ARTIFACT, ACCUMULATED_ARTIFACT) or not separator
            or not metadata.startswith('__benchmark_manifest__ = ')):
        raise ValueError('Invalid artifact header')
    limit = ACCUMULATED_MAX_ARTIFACT_BYTES if version == ACCUMULATED_ARTIFACT else MAX_ARTIFACT_BYTES
    if len(code.encode()) > limit:
        raise ValueError('Artifact exceeds the byte limit')
    try:
        manifest = ast.literal_eval(metadata.removeprefix('__benchmark_manifest__ = '))
        if set(manifest) != {'version', 'target', 'method', 'checks'} or manifest['version'] != version:
            raise ValueError('Invalid manifest')
        target = Target(**manifest['target'])
        if manifest['method'] not in ('A', 'C'):
            raise ValueError('Invalid method')
        _validate(manifest['checks'], source, manifest['method'], target, version)
        compile(code, 'checks.py', 'exec')
    except (SyntaxError, TypeError, KeyError) as error:
        raise ValueError('Invalid generated Python artifact') from error
    return manifest
