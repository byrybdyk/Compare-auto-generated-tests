"""Runs inside the disposable Python 3.7 evaluation container."""
import importlib
import inspect
import json
import random
import sys
from contextlib import redirect_stdout


def emit(event_type, **data):
    print('BENCHMARK ' + json.dumps(dict(type=event_type, **data), allow_nan=False),
          file=OUTPUT, flush=True)


class InvalidExample(ValueError):
    pass


def normalize(example):
    if (not isinstance(example, dict) or set(example) != {'args', 'kwargs'}
            or not isinstance(example['args'], list) or not isinstance(example['kwargs'], dict)
            or not all(isinstance(key, str) for key in example['kwargs'])):
        raise InvalidExample('Expected args and kwargs')
    try:
        normalized = json.loads(json.dumps(example, allow_nan=False))
    except (ValueError, TypeError) as error:
        raise InvalidExample('Input is not JSON serializable') from error
    if normalized != example:
        raise InvalidExample('Input changes during JSON round-trip')
    return normalized


def evaluate(check, example, namespace, signature, searching, typed=False):
    identifier = check['id']
    if searching:
        emit('example', id=identifier)

    def finish(status, **extra):
        emit('result', id=identifier, status=status, **extra)
        return status

    try:
        if typed:
            example = encode_call(example) if searching else example
            working_input = decode_call(example)
        else:
            example = normalize(example)
            working_input = json.loads(json.dumps(example, allow_nan=False))
    except ValueError as error:
        return finish('ARTIFACT_CONTRACT', detail=str(error))
    args, kwargs = working_input['args'], working_input['kwargs']
    oracle = namespace[check['oracle']]
    predicates = [namespace[name] for name in check['preconditions']]
    try:
        signature.bind(*args, **kwargs)
    except TypeError as error:
        return finish('ARGUMENT_INCOMPATIBLE', input=example, detail=str(error))
    try:
        for function in [oracle] + predicates:
            inspect.signature(function).bind(*args, **kwargs)
    except (TypeError, ValueError) as error:
        return finish('ARTIFACT_CONTRACT', input=example, detail=str(error))
    try:
        for predicate in predicates:
            predicate_input = (decode_call(example) if typed else
                               json.loads(json.dumps(example, allow_nan=False)))
            verdict = predicate(*predicate_input['args'], **predicate_input['kwargs'])
            if not isinstance(verdict, bool):
                return finish('ARTIFACT_CONTRACT', input=example, detail='Precondition must return bool')
            if not verdict:
                return finish('PRECONDITION_SKIPPED', input=example)
    except (Exception, SystemExit) as error:
        return finish('EXECUTION_EXCEPTION', input=example, detail=type(error).__name__)
    emit('started', id=identifier, input=example)
    try:
        verdict = oracle(*args, **kwargs)
    except (Exception, SystemExit) as error:
        return finish('EXECUTION_EXCEPTION', input=example, detail=type(error).__name__, check_started=True)
    if not isinstance(verdict, bool):
        return finish('ARTIFACT_CONTRACT', input=example, detail='Oracle must return bool', check_started=True)
    return finish('PASS' if verdict else 'FAIL', input=example, check_started=True)


def search(check, namespace, signature, seed, typed=False):
    from hypothesis import Phase, find, settings
    from hypothesis.errors import NoSuchExample
    from hypothesis.strategies import SearchStrategy

    class StopSearch(Exception):
        pass

    def fails(example):
        status = evaluate(check, example, namespace, signature, searching=True, typed=typed)
        if status not in {'PASS', 'FAIL', 'PRECONDITION_SKIPPED'}:
            raise StopSearch()
        return status == 'FAIL'

    try:
        strategy = namespace[check['strategy']]()
        if not isinstance(strategy, SearchStrategy):
            raise TypeError('Expected a Hypothesis strategy')
    except (Exception, SystemExit) as error:
        emit('result', id=check['id'], status='ARTIFACT_CONTRACT', detail=str(error))
        return
    try:
        find(strategy, fails, settings=settings(database=None, deadline=None,
                                                 phases=(Phase.generate, Phase.shrink)),
             random=random.Random(seed))
    except (NoSuchExample, StopSearch):
        pass
    except Exception as error:
        emit('result', id=check['id'], status='EXECUTION_EXCEPTION', detail=type(error).__name__)


def run(code, configuration):
    namespace = {}
    manifest = configuration['manifest']
    typed = manifest['version'] == 'checks-3'
    target = manifest['target']
    try:
        signature = inspect.signature(getattr(importlib.import_module(target['module']), target['name']))
    except ImportError as error:
        status = 'TARGET_INTERFACE_MISSING' if getattr(error, 'name', None) == target['module'] else 'INFRASTRUCTURE_ERROR'
        emit('fault', status=status, detail=str(error))
        return
    except (AttributeError, ValueError, TypeError) as error:
        emit('fault', status='TARGET_INTERFACE_MISSING', detail=str(error))
        return
    try:
        exec(compile(code, 'checks.py', 'exec'), namespace)
    except (Exception, SystemExit) as error:
        emit('fault', status='EXECUTION_EXCEPTION', detail=type(error).__name__)
        return
    selection = configuration['selection']
    searching = configuration['phase'] in {'search', 'explore'}
    checks = manifest['checks']
    if selection is not None:
        checks = [check for check in checks if check['id'] == selection['id']]
        if not checks:
            emit('fault', status='ARTIFACT_CONTRACT', detail='Unknown check ID')
            return
    for check in checks:
        if searching:
            search(check, namespace, signature, configuration['seed'], typed=typed)
        else:
            example = selection['input'] if selection is not None else {
                'args': check['args'], 'kwargs': check['kwargs'],
            }
            evaluate(check, example, namespace, signature, searching=False, typed=typed)


if __name__ == '__main__':
    OUTPUT = sys.stdout
    with redirect_stdout(sys.stderr):
        configuration = json.loads(sys.argv[1] if len(sys.argv) > 1 else sys.stdin.readline())
        run(sys.stdin.read(), configuration)
