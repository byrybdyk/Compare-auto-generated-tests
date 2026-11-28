import json
import os
import subprocess
import threading
import time
from hashlib import sha256
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = os.environ.get('RUNNER_URL', 'http://127.0.0.1:8000')


def interrupt(run_id):
    with urlopen(Request(BASE + '/jobs/interrupt', data=json.dumps({'run_id': run_id}).encode(),
                         headers={'Content-Type': 'application/json'}), timeout=25) as response:
        return json.load(response)


identifier = uuid4().hex
assert interrupt(identifier) == {'status': 'interrupted', 'run_id': identifier}
pre_cancel_code = 'print(1)'
with urlopen(Request(BASE + '/jobs', data=json.dumps({
    'run_id': identifier, 'code': pre_cancel_code, 'artifact_sha256': sha256(pre_cancel_code.encode()).hexdigest(),
    'defect': 'score-fixture', 'revision': 'buggy', 'environment': 'python-3.12', 'budget': 2,
}).encode(), headers={'Content-Type': 'application/json'}), timeout=5) as response:
    assert json.load(response)['status'] == 'CANCELLED'
try:
    interrupt('../unrelated')
    raise AssertionError('Expected invalid identifier rejection')
except HTTPError as error:
    assert error.code == 422
print('Scoped Runner interruption contract passed')

if os.environ.get('CHECK_ACTIVE_RUNNER') == '1':
    run_id = uuid4().hex
    code = "import time\nprint('active', flush=True)\ntime.sleep(30)"
    results = []
    def execute():
        job = {'run_id': run_id, 'code': code, 'artifact_sha256': sha256(code.encode()).hexdigest(),
               'defect': 'score-fixture', 'revision': 'buggy', 'environment': 'python-3.12', 'budget': 30}
        with urlopen(Request(BASE + '/jobs', data=json.dumps(job).encode(), headers={'Content-Type': 'application/json'}), timeout=40) as response:
            results.append(json.load(response))
    thread = threading.Thread(target=execute, daemon=True)
    thread.start()
    def containers():
        return subprocess.check_output(['docker', 'ps', '-q', '--filter', 'label=benchmark.run_id=' + run_id], text=True).strip()
    deadline = time.monotonic() + 10
    while not containers() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert containers(), 'Expected an active isolated container'
    interrupt(uuid4().hex)
    assert containers(), 'Unrelated run interruption must not stop this container'
    interrupt(run_id)
    thread.join(10)
    assert not thread.is_alive()
    assert not containers()
    assert results[0]['status'] == 'CANCELLED', results
    print('Active Runner interruption and unrelated-run isolation passed')
