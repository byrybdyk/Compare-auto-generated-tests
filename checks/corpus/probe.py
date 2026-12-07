"""Probe a single revision inside its isolated QA container (Python 3.7+)."""

import hashlib
import importlib
import inspect
import json
import os
import platform
import sys
import unittest
from pathlib import Path


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class RegressionResult(unittest.TestResult):
    def addFailure(self, test, err):
        traceback = err[2]
        code = getattr(test, test._testMethodName).__code__
        while traceback is not None:
            if traceback.tb_frame.f_code is code and issubclass(err[0], AssertionError):
                super().addFailure(test, err)
                return
            traceback = traceback.tb_next
        self.addError(test, err)


def main(spec):
    verify(platform.python_version() == spec["python"], "Python version mismatch")
    interface = spec["interface"]
    module = importlib.import_module(interface["module"])
    verify(digest(module.__file__) == spec["module_sha256"], "public module checksum mismatch")
    target = getattr(module, interface["name"])
    verify(str(inspect.signature(target)) == interface["signature"], "public signature mismatch")

    suite = unittest.defaultTestLoader.loadTestsFromName(spec["test"])
    verify(not unittest.defaultTestLoader.errors, "cannot load regression test")
    verify(suite.countTestCases() == 1, "expected exactly one regression test")
    test, = suite
    verify(test.id() == spec["test"], "unexpected regression test identity")
    source = inspect.getfile(getattr(test, test._testMethodName))
    expected = spec["source"]
    verify(Path(source).resolve() == Path(expected["path"]).resolve(), "unexpected regression source path")
    verify(digest(source) == expected["sha256"], "regression checksum mismatch")
    result = RegressionResult()
    suite.run(result)
    verify(result.testsRun == 1 and not (
        result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses
    ), "regression test errored, skipped, or used unittest expected-failure semantics")
    actual = "PASS" if result.wasSuccessful() else "FAIL"
    verify(actual == spec["expected"], "expected {}, got {}".format(spec["expected"], actual))
    print(json.dumps({"regression": actual, "interface": str(inspect.signature(target)), "python": spec["python"]}))


if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    main(json.loads(sys.argv[1]))
