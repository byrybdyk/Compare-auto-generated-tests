import json
import unittest
from pathlib import Path

from app.argument_wire import decode_call, encode_call


WORKLOADS = Path(__file__).resolve().parents[1] / 'checks' / 'generation-4-admission'


def outcome(function, wire, *, tuple_rows=False):
    call = decode_call(wire)
    try:
        value = function(*call['args'], **call['kwargs'])
    except Exception as error:
        result = {'raises': type(error).__name__}
    else:
        if tuple_rows and isinstance(value, list) and all(type(row) is tuple for row in value):
            value = [list(row) for row in value]
        elif tuple_rows:
            return {'invalid_shape': type(value).__name__}, encode_call(call)
        result = {'want': value}
    return result, encode_call(call)


@unittest.skipUnless(WORKLOADS.is_dir(), 'Requires admission fixture source tree')
class GenerationFourAdmissionTests(unittest.TestCase):
    def test_candidate_pairs_and_independent_reference_cases(self):
        technical = sorted((WORKLOADS / 'technical').glob('*.json'))
        control = sorted((WORKLOADS / 'control').glob('*.json'))
        self.assertEqual((len(technical), len(control)), (2, 2))
        for path in technical + control:
            data = json.loads(path.read_text(encoding='utf-8'))
            with self.subTest(path=path.name):
                functions = {}
                for revision in ('buggy', 'fixed'):
                    namespace = {}
                    exec(compile(data[revision], path.name, 'exec'), namespace)
                    functions[revision] = namespace[data['name']]
                differences = 0
                for case in data['cases']:
                    wire = {key: case[key] for key in ('args', 'kwargs')}
                    expected = {key: case[key] for key in ('want', 'raises') if key in case}
                    tuple_rows = data['module'] in {'intervals', 'journal'}
                    fixed, after = outcome(functions['fixed'], wire, tuple_rows=tuple_rows)
                    self.assertEqual(fixed, expected)
                    self.assertEqual(after, wire)
                    buggy, _ = outcome(functions['buggy'], wire, tuple_rows=tuple_rows)
                    self.assertEqual(buggy != expected, case['different'])
                    differences += case['different']
                self.assertGreaterEqual(differences, 2)
