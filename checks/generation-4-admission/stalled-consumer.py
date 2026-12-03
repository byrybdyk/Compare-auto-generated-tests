"""Drive the real Runner queue with a withheld NDJSON consumer."""
import asyncio
import json
from hashlib import sha256
from uuid import uuid4

from app.protocol_v2 import Target, build_artifact
from runner.service import TestJob, submit_search


async def main():
    target = Target('measurements', 'window_total', '(readings, window, *, factor=1)')
    source = '''from measurements import window_total
from hypothesis import strategies as st
def draw():
    return st.integers().map(lambda n: {"args": [[n], (0, 0)], "kwargs": {}})
def oracle(readings, window):
    return window_total(readings, window) == 0
'''
    code = build_artifact({'source': source, 'checks': [
        {'id': 'empty', 'oracle': 'oracle', 'strategy': 'draw', 'preconditions': []}]},
        'C', target, artifact_version='checks-4')
    job = TestJob(run_id=uuid4().hex, defect='synthetic-typed', revision='buggy', environment='python-3.7',
                  protocol='generation-4', phase='search', budget=4, hypothesis_seed=17,
                  code=code, artifact_sha256=sha256(code.encode()).hexdigest())
    response = await submit_search(job)
    iterator = response.body_iterator
    async with asyncio.timeout(25):
        first = json.loads(await anext(iterator))
        assert 'arguments' in first
        await asyncio.sleep(12)
        frames = [first, *[json.loads(line) async for line in iterator]]
    result = frames[-1]['result']
    assert result['event_queue_peak'] == 256, result
    assert result['observation_delivery_incomplete'], result
    assert result['stop_reason'] == 'OBSERVATION_DELIVERY_TIMEOUT', result
    assert any('counterexample_id' in event.get('arguments', {}) for event in frames)
    print(json.dumps({key: result[key] for key in
                      ('event_queue_peak', 'status', 'stop_reason', 'observation_delivery_incomplete',
                       'completed_checks', 'duration')}), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
