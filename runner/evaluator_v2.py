"""Runs inside the disposable Python 3.7 evaluation container."""
import importlib
import inspect
import json
import random
import sys
from contextlib import redirect_stdout
from hashlib import sha256


PROPERTY_EXAMPLES = 10_000
PROPERTY_CHUNK = 32
PROPERTY_SCHEDULE = 'round-robin-sha256-1'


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


def evaluate(check, example, namespace, signature, searching, typed=False, *, target=None, scientific=False):
    identifier = check['id']
    if searching:
        emit('example', id=identifier)

    def finish(status, **extra):
        emit('result', id=identifier, status=status, **extra)
        return status

    def unverified_exception(error, precondition=None):
        target_code = getattr(target, '__code__', None)
        trace = error.__traceback__
        target_entered = False
        while trace.tb_next is not None:
            target_entered |= trace.tb_frame.f_code is target_code
            trace = trace.tb_next
        frame = trace.tb_frame
        target_frame = frame.f_code is target_code
        in_artifact = frame.f_globals is namespace
        origin_module = frame.f_globals.get('__name__')
        # A terminal frame is an observation about the traceback. It cannot
        # attest to the input contract, expected behavior, or causal attribution.
        return finish('UNEXPECTED_EXCEPTION_UNVERIFIED', input=example, detail=type(error).__name__,
                      exception_type=type(error).__name__,
                      exception_origin='TARGET_FRAME' if target_frame else
                      'ARTIFACT_FRAME' if in_artifact else 'EXTERNAL_FRAME',
                      origin_module=origin_module if type(origin_module) is str else None,
                      origin_function=frame.f_code.co_name,
                      target_entered=target_entered or target_frame,
                      precondition=precondition, preconditions_passed=precondition is None,
                      missing_evidence=['contract_validity', 'normal_result_expected', 'target_attribution'],
                      check_started=precondition is None)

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
        for name, predicate in zip(check['preconditions'], predicates):
            predicate_input = (decode_call(example) if typed else
                               json.loads(json.dumps(example, allow_nan=False)))
            verdict = predicate(*predicate_input['args'], **predicate_input['kwargs'])
            if not isinstance(verdict, bool):
                return finish('ARTIFACT_CONTRACT', input=example, detail='Precondition must return bool')
            if not verdict:
                return finish('PRECONDITION_SKIPPED', input=example)
    except (Exception, SystemExit) as error:
        if scientific:
            return unverified_exception(error, precondition=name)
        status = 'PRECONDITION_EXCEPTION' if target is not None else 'EXECUTION_EXCEPTION'
        return finish(status, input=example, detail=type(error).__name__)
    emit('started', id=identifier, input=example)
    try:
        verdict = oracle(*args, **kwargs)
    except (Exception, SystemExit) as error:
        if scientific:
            return unverified_exception(error)
        status = 'EXECUTION_EXCEPTION'
        if target is not None:
            target_code = getattr(target, '__code__', None)
            trace = error.__traceback__
            target_frame = False
            artifact_frames = 0
            last_frame = None
            while trace is not None:
                target_frame |= trace.tb_frame.f_code is target_code
                artifact_frames += trace.tb_frame.f_globals is namespace
                last_frame = trace.tb_frame
                trace = trace.tb_next
            # An explicit re-raise can prepend an oracle frame while retaining
            # the original target frame. Treat multiple transitions out of the
            # artifact as ambiguous rather than inferring an oracle verdict.
            status = ('TARGET_EXCEPTION' if target_frame and artifact_frames == 1
                      and last_frame.f_globals is not namespace else 'ORACLE_EXCEPTION_UNATTRIBUTED')
        return finish(status, input=example, detail=type(error).__name__, check_started=True)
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


def property_seed(*scope):
    payload = json.dumps([PROPERTY_SCHEDULE, *scope], separators=(',', ':')).encode()
    return int.from_bytes(sha256(payload).digest()[:16], 'big')


def accumulated_search(checks, namespace, signature, target, configuration, *, chunk_sizes=None):
    await_recheck = configuration.get('early_recheck', False)
    per_property = configuration.get('recheck_per_property', False)
    confirmed_properties = set()
    from collections import deque
    from hypothesis import Phase, given, seed, settings
    from hypothesis.strategies import SearchStrategy

    chunk_sizes = chunk_sizes or (PROPERTY_CHUNK,)
    pending = deque((check, property_seed(configuration['seed'], configuration['phase'], check['id']),
                     0, 0, set()) for check in checks)
    while pending:
        check, base_seed, turn, total, seen = pending.popleft()
        identifier = check['id']
        chunk_seed = property_seed(base_seed, turn)
        quota = min(chunk_sizes[min(turn, len(chunk_sizes) - 1)], PROPERTY_EXAMPLES - total)
        drawn = 0
        invalid = False

        class InvalidCheck(Exception):
            pass

        def observe(example):
            nonlocal await_recheck, drawn, invalid
            if invalid:
                raise InvalidCheck()
            drawn += 1
            emit('example', id=identifier)
            try:
                wire = encode_call(example)
                key = json.dumps(wire, separators=(',', ':'), allow_nan=False)
            except (TypeError, ValueError, RecursionError) as error:
                emit('result', id=identifier, status='ARTIFACT_CONTRACT', detail=type(error).__name__)
                invalid = True
                raise InvalidCheck() from error
            seen.add(sha256(key.encode()).digest())
            status = evaluate(check, wire, namespace, signature, searching=False, typed=True, target=target,
                              scientific=configuration.get('scientific', False))
            if status == 'FAIL' and await_recheck and identifier not in confirmed_properties:
                if sys.stdin.readline() == '1\n':
                    if per_property:
                        confirmed_properties.add(identifier)
                    else:
                        await_recheck = False
            if status not in {'PASS', 'FAIL', 'PRECONDITION_SKIPPED'}:
                invalid = True
                raise InvalidCheck()

        if not turn:
            emit('property_started', id=identifier, seed=base_seed,
                 schedule=PROPERTY_SCHEDULE, max_examples=PROPERTY_EXAMPLES, chunk_examples=chunk_sizes[0])
        reason = None
        try:
            strategy = namespace[check['strategy']]()
            if not isinstance(strategy, SearchStrategy):
                raise TypeError('Expected a Hypothesis strategy')
            exercise = given(strategy)(observe)
            exercise = settings(max_examples=quota, database=None, deadline=None,
                                phases=(Phase.generate,), report_multiple_bugs=False)(exercise)
            seed(chunk_seed)(exercise)()
        except InvalidCheck:
            reason = 'CHECK_ERROR'
        except (Exception, SystemExit) as error:
            reason = 'STRATEGY_ERROR'
            emit('result', id=identifier, status='STRATEGY_ERROR', detail=type(error).__name__)
        total += drawn
        if reason is None:
            if total >= PROPERTY_EXAMPLES:
                reason = 'EXAMPLE_LIMIT'
            elif drawn < quota:
                reason = 'STRATEGY_EXHAUSTED'
        if reason is None:
            if (turn + 1) % 8 == 0:
                emit('property_progress', id=identifier, examples=total, unique_inputs=len(seen))
            pending.append((check, base_seed, turn + 1, total, seen))
        else:
            emit('property_finished', id=identifier, seed=base_seed,
                 examples=total, unique_inputs=len(seen), reason=reason)


def run(code, configuration):
    namespace = {}
    manifest = configuration['manifest']
    accumulated = manifest['version'] == 'checks-4'
    typed = manifest['version'] in {'checks-3', 'checks-4'}
    target = manifest['target']
    try:
        function = getattr(importlib.import_module(target['module']), target['name'])
        signature = inspect.signature(function)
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
    if accumulated and searching:
        accumulated_search(checks, namespace, signature, function, configuration)
        return
    if selection is not None:
        checks = [check for check in checks if check['id'] == selection['id']]
        if not checks:
            emit('fault', status='ARTIFACT_CONTRACT', detail='Unknown check ID')
            return
    await_recheck = configuration.get('early_recheck', False)
    for check in checks:
        if searching:
            search(check, namespace, signature, configuration['seed'], typed=typed)
        else:
            example = selection['input'] if selection is not None else {
                'args': check['args'], 'kwargs': check['kwargs'],
            }
            status = evaluate(check, example, namespace, signature, searching=False, typed=typed,
                              target=function if accumulated else None,
                              scientific=configuration.get('scientific', False))
            if status == 'FAIL' and await_recheck:
                await_recheck = sys.stdin.readline() != '1\n'


if __name__ == '__main__':
    OUTPUT = sys.stdout
    with redirect_stdout(sys.stderr):
        configuration = json.loads(sys.argv[1] if len(sys.argv) > 1 else sys.stdin.readline())
        code = json.loads(sys.stdin.readline()) if configuration.get('early_recheck') else sys.stdin.read()
        run(code, configuration)
