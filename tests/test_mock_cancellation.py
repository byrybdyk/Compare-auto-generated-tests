import subprocess
import threading
import time
import unittest
from unittest.mock import patch
from app.llm_provider import GenerationFailure, MockProvider


class MockCancellationTests(unittest.TestCase):
    def test_cancel_stops_and_reaps_active_generation_process(self):
        processes = []
        original = subprocess.Popen
        def start(*args, **kwargs):
            process = original(*args, **kwargs)
            processes.append(process)
            return process
        cancel = threading.Event()
        timer = threading.Timer(0.1, cancel.set)
        timer.start()
        started = time.monotonic()
        try:
            with patch('subprocess.Popen', start):
                with self.assertRaises(GenerationFailure) as error:
                    MockProvider('timeout').generate({'buggy_code': 'synthetic', 'requirements': 'synthetic'}, 30, 'A', lambda _: None, cancel)
            self.assertEqual(error.exception.code, 'CANCELLED')
            self.assertLess(time.monotonic() - started, 1)
            self.assertTrue(processes)
            self.assertTrue(all(process.poll() is not None for process in processes))
        finally:
            timer.cancel()


if __name__ == '__main__':
    unittest.main()
