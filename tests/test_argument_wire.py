import json
import unittest

from app.argument_wire import decode_call, encode_call


class ArgumentWireTests(unittest.TestCase):
    def test_round_trip_preserves_nested_values_and_normalizes_only_outer_args(self):
        source = {
            'args': (['x', (True, None)], {'$tuple': [1], (2, 'k'): (3.5,)}),
            'kwargs': {'window': (1, [2, (3,)]), 'empty': []},
        }
        encoded = encode_call(source)
        decoded = decode_call(json.loads(json.dumps(encoded)))
        self.assertEqual(decoded, {'args': list(source['args']), 'kwargs': source['kwargs']})
        self.assertIs(type(decoded['args'][0][1]), tuple)
        self.assertIs(type(decoded['kwargs']['window'][1]), list)
        self.assertNotEqual(encode_call({'args': [[1]], 'kwargs': {}}),
                            encode_call({'args': [(1,)], 'kwargs': {}}))

    def test_unsupported_values_report_a_reason(self):
        for value in (object(), {1}, float('inf')):
            with self.subTest(value=type(value)), self.assertRaisesRegex(ValueError, 'argument value'):
                encode_call({'args': [value], 'kwargs': {}})

    def test_unknown_or_ambiguous_wire_values_are_rejected(self):
        for value in ({'$object': []}, {'$dict': [['x', 1], ['x', 2]]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_call({'args': [value], 'kwargs': {}})
