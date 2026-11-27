import json
import subprocess
import unittest
from hashlib import sha256
from urllib.error import HTTPError
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:8000/jobs"
ISOLATION_PROBE = """
import os
from pathlib import Path
assert os.getuid() == 65534
assert not Path('/var/run/docker.sock').exists()
assert not Path('/data').exists()
assert not any(name.startswith(('OPENAI_', 'CODEX_')) for name in os.environ)
assert {path.name for path in Path('/sys/class/net').iterdir()} == {'lo'}
try:
    Path('/unexpected-write').write_text('probe')
except OSError:
    pass
else:
    raise AssertionError('root filesystem is writable')
assert '/tmp' in Path('/proc/mounts').read_text()
assert os.statvfs('/tmp').f_blocks * os.statvfs('/tmp').f_frsize <= 8 * 1024**2
cgroup = Path('/sys/fs/cgroup')
assert (cgroup / 'memory.max').read_text().strip() == str(128 * 1024**2)
assert (cgroup / 'pids.max').read_text().strip() == '32'
quota, period = map(int, (cgroup / 'cpu.max').read_text().split())
assert quota * 2 == period
assert 'CapEff:\t0000000000000000' in Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\t1' in Path('/proc/self/status').read_text()
print('isolated')
"""


def execute(code, budget, **overrides):
    job = {
        "run_id": "1" * 32, "defect": "score-fixture", "revision": "buggy",
        "environment": "python-3.12", "code": code, "budget": budget,
        "artifact_sha256": sha256(code.encode()).hexdigest(),
    }
    job.update(overrides)
    request = Request(URL, data=json.dumps(job).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


class RunnerTests(unittest.TestCase):
    def test_isolation(self):
        result = execute(code=ISOLATION_PROBE, budget=5)
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(result["logs"].strip(), "isolated")

    def test_rejects_docker_overrides(self):
        with self.assertRaises(HTTPError) as failure:
            execute(code="pass", budget=5, image="override")
        self.assertEqual(failure.exception.code, 422)

    def test_rejects_mismatched_artifact(self):
        with self.assertRaises(HTTPError) as failure:
            execute("pass", 5, artifact_sha256="0" * 64)
        self.assertEqual(failure.exception.code, 422)

    def test_pilot_distinguishes_oracle_failure_from_runtime_error(self):
        header = 'CHECK = {"id": "sample", "arguments": [], "preconditions": []}\n'
        target = {"defect": "youtube-dl-1", "environment": "python-3.7"}
        runtime_error = header + 'def oracle(): raise RuntimeError("AssertionError")'
        self.assertEqual(execute(runtime_error, 5, **target)["status"], "INCOMPATIBLE")
        failure = header + 'def oracle(): print("x" * 40000); return False'
        self.assertEqual(execute(failure, 5, **target)["status"], "FAIL")

    def test_pilot_rejects_empty_check(self):
        with self.assertRaises(HTTPError) as failure:
            execute("pass", 5, defect="youtube-dl-1", environment="python-3.7")
        self.assertEqual(failure.exception.code, 422)

    def test_timeout_cleans_up_and_preserves_logs(self):
        result = execute(code="import time\nprint('started')\nwhile True: print('x' * 4096)", budget=3)
        self.assertEqual(result["status"], "TIMEOUT", result)
        self.assertIn("started", result["logs"])
        remaining = subprocess.check_output(
            ["docker", "ps", "-aq", "--filter", "name=^/compare-v01-"], text=True
        )
        self.assertEqual(remaining.strip(), "")


if __name__ == "__main__":
    unittest.main()
