import unittest
from unittest.mock import patch

from app.argument_wire import decode_call
from runner import evaluator_v2


def dependency():
    raise LookupError('nested')


def target(value):
    if value == -2:
        return dependency()
    if value < 0:
        raise ValueError('negative')
    return value * 2


class AccumulatedExceptionsTests(unittest.TestCase):
    def test_distinguishes_target_precondition_and_oracle_exceptions_and_continues(self):
        source = f'''
from {__name__} import target

def throws_in_target(value):
    return target(value) == 4

def throws_in_oracle(value):
    target(value)
    raise ValueError("oracle")

def before_target(value):
    raise LookupError("oracle")

def bare_reraise(value):
    try:
        target(value)
    except ValueError:
        raise

def explicit_reraise(value):
    try:
        target(value)
    except ValueError as error:
        raise error

def chained(value):
    try:
        target(value)
    except ValueError as error:
        raise TypeError("oracle wrapper") from error

def multiple(value):
    try:
        target(-1)
    except ValueError:
        pass
    return target(value) == 4

def throws_in_precondition(value):
    raise ValueError("precondition")

def expected(value):
    try:
        target(value)
    except ValueError:
        return True
    except LookupError:
        return False
    return False
'''
        checks = [
            dict(id='target', oracle='throws_in_target', preconditions=[], args=[-1], kwargs={}),
            dict(id='oracle', oracle='throws_in_oracle', preconditions=[], args=[1], kwargs={}),
            dict(id='precondition', oracle='expected', preconditions=['throws_in_precondition'], args=[-1], kwargs={}),
            dict(id='expected', oracle='expected', preconditions=[], args=[-1], kwargs={}),
            dict(id='missing-exception', oracle='expected', preconditions=[], args=[1], kwargs={}),
            dict(id='nested', oracle='throws_in_target', preconditions=[], args=[-2], kwargs={}),
            dict(id='wrong-exception', oracle='expected', preconditions=[], args=[-2], kwargs={}),
            dict(id='before', oracle='before_target', preconditions=[], args=[1], kwargs={}),
            dict(id='bare', oracle='bare_reraise', preconditions=[], args=[-1], kwargs={}),
            dict(id='explicit', oracle='explicit_reraise', preconditions=[], args=[-1], kwargs={}),
            dict(id='chain', oracle='chained', preconditions=[], args=[-1], kwargs={}),
            dict(id='multiple', oracle='multiple', preconditions=[], args=[2], kwargs={}),
        ]
        manifest = dict(version='checks-4', checks=checks, target=dict(module=__name__, name='target'))
        events = []
        with patch.object(evaluator_v2, 'decode_call', decode_call, create=True), patch.object(
                evaluator_v2, 'emit', lambda kind, **data: events.append({'type': kind, **data})):
            evaluator_v2.run(source, {'manifest': manifest, 'selection': None, 'phase': 'evaluate'})
        self.assertEqual([event['status'] for event in events if event['type'] == 'result'],
                         ['TARGET_EXCEPTION', 'ORACLE_EXCEPTION_UNATTRIBUTED', 'PRECONDITION_EXCEPTION',
                          'PASS', 'FAIL', 'TARGET_EXCEPTION', 'FAIL', 'ORACLE_EXCEPTION_UNATTRIBUTED',
                          'TARGET_EXCEPTION', 'ORACLE_EXCEPTION_UNATTRIBUTED',
                          'ORACLE_EXCEPTION_UNATTRIBUTED', 'PASS'])
