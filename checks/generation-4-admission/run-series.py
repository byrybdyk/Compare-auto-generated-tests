"""Submit a frozen admission series to the protected local Worker."""
import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.request import Request, urlopen

from app.admission_fixtures import FIXTURES, SEEDS
from app.technical_execution import SCIENTIFIC_V1, SCIENTIFIC_V2


def fetch(base, route, payload=None, *, raw=False, intent='generation-4-admission'):
    headers = {'Content-Type': 'application/json', 'X-Benchmark-Intent': intent}
    request = Request(base + route, headers=headers,
                      data=None if payload is None else json.dumps(payload).encode())
    with urlopen(request, timeout=60) as response:
        return response.read() if raw else json.load(response)


def run_series(base, series, output, *, resume=False, mixed=False):
    if mixed and series != 'technical':
        raise SystemExit('Mixed admission requires a newly frozen independent control set')
    status = fetch(base, '/api/providers/codex')
    if status != {'ready': True, 'model': 'gpt-6.2-sol'}:
        raise SystemExit(f'Codex readiness failed: {status}')
    output.mkdir(parents=True, exist_ok=resume)
    for pair, group in FIXTURES.items():
        if group != series:
            continue
        if resume and (output / f'{pair}-session.json').exists():
            saved = output / f'{pair}-report.json'
            if (not saved.exists() or not (output / f'{pair}.zip').exists()
                    or mixed and not (output / f'{pair}.sha256').exists()):
                raise SystemExit(f'{pair} already submitted. Reconcile its session before resuming.')
            report = json.loads(saved.read_text(encoding='utf-8'))
            if report['intermediate'] or len(report['runs']) != 4:
                raise SystemExit(f'{pair} has incomplete evidence. Review its session before resuming.')
            if mixed and [(row['defect'], row['method'], row['requirements'], row['classification_version'])
                          for row in report['runs']] != [
                (pair, method, variant, version)
                for method, version in (('A', SCIENTIFIC_V1), ('C', SCIENTIFIC_V2))
                for variant in ('Full', 'Short')
            ]:
                raise SystemExit(f'{pair} has evidence for a different matrix.')
            continue
        configuration = dict(provider='Codex', defect=pair, generation_profile='technical', budget=120,
                             methods=['A', 'C'], requirements=['Full', 'Short'],
                             master_seed=SEEDS[series], queue_order='sequential', repeats=1)
        intent = 'generation-4-admission'
        if mixed:
            configuration['execution_order'] = SCIENTIFIC_V2
            intent = 'generation-4-manual-scientific'
        # A lost POST response can still mean the Worker queued the session.
        pending = output / f'{pair}-pending.json'
        with pending.open('x', encoding='utf-8') as journal:
            json.dump(configuration, journal, indent=2)
        queued = fetch(base, '/api/runs', configuration, intent=intent)
        route = '/api/sessions/' + queued['session_id']
        (output / f'{pair}-session.json').write_text(json.dumps(queued, indent=2), encoding='utf-8')
        pending.unlink()
        print(pair, queued['session_id'], flush=True)
        previous = None
        while True:
            current = fetch(base, route)
            states = [run['status'] for run in current['runs']]
            if states != previous:
                print(pair, states, flush=True)
                previous = states
            if 'PAUSED' in states or all(state in {
                'COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'
            } for state in states):
                break
            time.sleep(2)
        report = fetch(base, route + '/report', raw=True)
        (output / f'{pair}-report.json').write_bytes(report)
        archive = output / f'{pair}.zip'
        archive.write_bytes(fetch(base, route + '/export', raw=True))
        with archive.open('rb') as stream:
            archive.with_suffix('.sha256').write_text(
                hashlib.file_digest(stream, 'sha256').hexdigest() + '\n', encoding='ascii')
        if any(state != 'COMPLETED' for state in states) or json.loads(report)['intermediate']:
            raise SystemExit(f'{pair} interrupted, saved partial evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('series', choices=('technical', 'control'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--url')
    parser.add_argument('--review', type=Path, help='Technical review for control series')
    parser.add_argument('--resume', action='store_true', help='Skip pairs with previously exported results')
    parser.add_argument('--mixed', action='store_true', help='Use the protected A/v1 + C/v2 route')
    args = parser.parse_args()
    if args.series == 'control' and (not args.review or not json.loads(
            args.review.read_text(encoding='utf-8')).get('technical_admitted')):
        parser.error('Control requires a passing technical review')
    base = args.url or ('http://127.0.0.1:18044' if args.mixed else 'http://127.0.0.1:18041')
    run_series(base, args.series, args.output, resume=args.resume, mixed=args.mixed)
