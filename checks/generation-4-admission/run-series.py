"""Submit a frozen admission series to the protected local Worker."""
import argparse
import json
import time
from pathlib import Path
from urllib.request import Request, urlopen

from app.admission_fixtures import FIXTURES, SEEDS


def fetch(base, route, payload=None, *, raw=False):
    headers = {'Content-Type': 'application/json', 'X-Benchmark-Intent': 'generation-4-admission'}
    request = Request(base + route, headers=headers,
                      data=None if payload is None else json.dumps(payload).encode())
    with urlopen(request, timeout=60) as response:
        return response.read() if raw else json.load(response)


def run_series(base, series, output, *, resume=False):
    status = fetch(base, '/api/providers/codex')
    if status != {'ready': True, 'model': 'gpt-6.2-sol'}:
        raise SystemExit(f'Codex readiness failed: {status}')
    output.mkdir(parents=True, exist_ok=resume)
    for pair, group in FIXTURES.items():
        if group != series:
            continue
        if resume and (output / f'{pair}-session.json').exists():
            saved = output / f'{pair}-report.json'
            if not saved.exists() or not (output / f'{pair}.zip').exists():
                raise SystemExit(f'{pair} already submitted. Reconcile its session before resuming.')
            if any(row['status'] == 'PROVIDER_PAUSED' for row in json.loads(
                    saved.read_text(encoding='utf-8'))['runs']):
                raise SystemExit(f'{pair} was paused by the provider.')
            continue
        configuration = dict(provider='Codex', defect=pair, generation_profile='technical', budget=120,
                             methods=['A', 'C'], requirements=['Full', 'Short'],
                             master_seed=SEEDS[series], queue_order='sequential', repeats=1)
        queued = fetch(base, '/api/runs', configuration)
        route = '/api/sessions/' + queued['session_id']
        (output / f'{pair}-session.json').write_text(json.dumps(queued, indent=2), encoding='utf-8')
        print(pair, queued['session_id'], flush=True)
        previous = None
        while True:
            current = fetch(base, route)
            states = [run['status'] for run in current['runs']]
            if states != previous:
                print(pair, states, flush=True)
                previous = states
            if all(state in {'COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START', 'PROVIDER_PAUSED'}
                   for state in states):
                break
            if 'PROVIDER_PAUSED' in states:
                break
            time.sleep(2)
        report = fetch(base, route + '/report', raw=True)
        (output / f'{pair}-report.json').write_bytes(report)
        (output / f'{pair}.zip').write_bytes(fetch(base, route + '/export', raw=True))
        if 'PROVIDER_PAUSED' in states:
            raise SystemExit(f'{pair} interrupted, saved partial evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('series', choices=('technical', 'control'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--url', default='http://127.0.0.1:18041')
    parser.add_argument('--review', type=Path, help='Technical review for control series')
    parser.add_argument('--resume', action='store_true', help='Skip pairs with previously exported results')
    args = parser.parse_args()
    if args.series == 'control' and (not args.review or not json.loads(
            args.review.read_text(encoding='utf-8')).get('technical_admitted')):
        parser.error('Control requires a passing technical review')
    run_series(args.url, args.series, args.output, resume=args.resume)
