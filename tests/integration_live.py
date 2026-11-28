"""Snapshot/SSE handoff through the public API, independent of browser timing."""
import json
import time
from urllib.request import Request, urlopen
from pathlib import Path

BASE = 'http://127.0.0.1:8000'

def get(route, data=None, headers=None):
    with urlopen(Request(BASE + route, data=json.dumps(data).encode() if data is not None else None,
                         headers={'Content-Type': 'application/json', **(headers or {})}), timeout=15) as response:
        return json.load(response)

created = get('/api/runs', {'scenario': 'timeout', 'budget': 0.6})
route = '/api/runs/' + created['id']
snapshot = get(route)
cursor = snapshot['cursor']
deadline = time.monotonic() + 10
while get(route)['events'][-1]['stage'] != 'completed':
    assert time.monotonic() < deadline
    time.sleep(0.05)
final = get(route)
with urlopen(BASE + route + '/stream?after=' + str(cursor), timeout=10) as response:
    stream = response.read().decode()
delivered = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: ')]
assert [item['id'] for item in delivered] == [item['id'] for item in final['entries'] if item['id'] > cursor]
assert snapshot['entries'] + delivered == final['entries'], 'Events between snapshot and subscription must survive'
if delivered:
    with urlopen(Request(BASE + route + '/stream?after=0', headers={'Last-Event-ID': str(delivered[-1]['id'])}), timeout=10) as response:
        assert not any(line.startswith(b'data: ') for line in response.read().splitlines())
Path('/tmp/live-results.json').write_text(json.dumps({'snapshot': snapshot, 'delivered': delivered, 'final': final}, indent=2))
print('Snapshot cursor, delayed subscription and Last-Event-ID passed')
