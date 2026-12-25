"""Compare late and early confirmation on a deterministic synthetic search.

Run inside the Mock web container. Search events are simulated at a fixed
cadence, but confirmations and Fixed Replay execute on the strict Runner.
"""
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen
from uuid import uuid4

from app.accumulated_fixture import artifact


def measure(early, revision, generation_seconds):
    remaining = 120 - generation_seconds
    run_id = uuid4().hex
    code = artifact('C')
    if revision == 'fixed':
        code = code.replace('window_total(readings, window) == 0', 'window_total(readings, window) != 0')
    digest = sha256(code.encode()).hexdigest()
    findings, rechecks, replay, events = {}, {}, {}, []
    journal = Path('/tmp') / (run_id + '-early-recheck.jsonl')

    def execute(revision, phase, case, deadline):
        budget = deadline - monotonic()
        if budget <= 0:
            return {'status': 'NOT_RUN'}
        payload = dict(run_id=run_id, defect='synthetic-typed', revision=revision,
                       environment='python-3.7', protocol='generation-4', phase=phase,
                       budget=budget, hypothesis_seed=17, code=code, artifact_sha256=digest,
                       selection=case)
        request = Request('http://runner:8000/jobs', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=budget + 10) as response:
            return json.load(response)

    start = monotonic()
    deadline = start + remaining
    generated = 0
    while monotonic() + 0.025 < deadline and generated < 10_000:
        sleep(0.025)
        value = generated % 500
        generated += 1
        if value in (1, 2, 4) and value not in findings:
            case = {'id': 'empty', 'input': {'args': [[value], {'$tuple': [0, 0]}], 'kwargs': {}}}
            with journal.open('a', encoding='utf-8') as output:
                output.write(json.dumps({'stage': 'finding', 'artifact_sha256': digest, **case}) + '\n')
                output.flush()
                os.fsync(output.fileno())
            findings[value] = case
            events.append(['finding', value])
            if early and not rechecks:
                phase = 'recheck' if revision == 'buggy' else 'explore_recheck'
                result = execute(revision, phase, case, deadline)
                rechecks[value] = result['status']
                events.append(['early_recheck', value, result['status'], result.get('duration')])
    # Search spends the remaining time on its next observation in this fixture.
    sleep(max(0, deadline - monotonic()))
    for value, case in findings.items():
        if value not in rechecks:
            phase = 'recheck' if revision == 'buggy' else 'explore_recheck'
            rechecks[value] = execute(revision, phase, case, deadline)['status']
    if revision == 'buggy':
        fixed_deadline = monotonic() + remaining
        for value, case in findings.items():
            replay[value] = execute('fixed', 'replay', case, fixed_deadline)['status']
        events.append(['replay_complete', all(status in ('PASS', 'FAIL') for status in replay.values())])
    detects = any(status == 'FAIL' and replay.get(value) == 'PASS' for value, status in rechecks.items())
    false_positive = revision == 'fixed' and 'FAIL' in rechecks.values()
    return dict(early=early, revision=revision, T=120, synthetic_G=generation_seconds,
                generated=generated, unique=min(500, generated), findings=list(findings),
                rechecks=rechecks, fixed_replay=replay, events=events,
                D=1 if detects else 'UNKNOWN', F=1 if false_positive else 'UNKNOWN',
                journal=str(journal))


if __name__ == '__main__':
    generation_seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 115
    if not 0 <= generation_seconds < 120:
        raise ValueError('Synthetic G must be in [0, 120)')
    for revision in ('buggy', 'fixed'):
        for early in (False, True):
            print(json.dumps(measure(early, revision, generation_seconds)), flush=True)
