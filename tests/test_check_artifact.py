import unittest

from app.check_artifact import read_check


class CheckArtifactTests(unittest.TestCase):
    def test_reads_serializable_arguments_without_executing_source(self):
        code = """
CHECK = {"id": "match-1", "arguments": ["enabled", {"enabled": False}], "preconditions": []}
def oracle(expression, fields):
    raise RuntimeError("must never run in controller")
"""
        self.assertEqual(read_check(code), {
            "id": "match-1", "arguments": ["enabled", {"enabled": False}], "preconditions": [],
        })

    def test_rejects_empty_artifact(self):
        with self.assertRaises(ValueError):
            read_check("pass")

    def test_rejects_non_json_arguments(self):
        with self.assertRaises(ValueError):
            read_check('CHECK = {"id": "x", "arguments": [b"x"], "preconditions": []}\ndef oracle(*a): pass')
