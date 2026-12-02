import unittest
from unittest.mock import patch

from app.argument_wire import decode_call
from runner import evaluator_v2


def target(value):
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

def throws_in_precondition(value):
    raise ValueError("precondition")

def expected(value):
    try:
        target(value)
    except ValueError:
        return True
    return False
'''
        checks = [
            dict(id='target', oracle='throws_in_target', preconditions=[], args=[-1], kwargs={}),
            dict(id='oracle', oracle='throws_in_oracle', preconditions=[], args=[1], kwargs={}),
            dict(id='precondition', oracle='expected', preconditions=['throws_in_precondition'], args=[-1], kwargs={}),
            dict(id='expected', oracle='expected', preconditions=[], args=[-1], kwargs={}),
            dict(id='missing-exception', oracle='expected', preconditions=[], args=[1], kwargs={}),
        ]
        manifest = dict(version='checks-4', checks=checks, target=dict(module=__name__, name='target'))
        events = []
        with patch.object(evaluator_v2, 'decode_call', decode_call, create=True), patch.object(
                evaluator_v2, 'emit', lambda kind, **data: events.append({'type': kind, **data})):
            evaluator_v2.run(source, {'manifest': manifest, 'selection': None, 'phase': 'evaluate'})
        self.assertEqual([event['status'] for event in events if event['type'] == 'result'],
                         ['TARGET_EXCEPTION', 'ORACLE_EXCEPTION_UNATTRIBUTED', 'PRECONDITION_EXCEPTION',
                          'PASS', 'FAIL'])
