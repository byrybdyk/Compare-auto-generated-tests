"""Pair new strict Fixed runs with the Buggy evidence and full baseline from #46."""

import argparse
import json
import sqlite3
from pathlib import Path
from runpy import run_path

from app import observation_delivery
from app.technical_execution import EARLY_RECHECK_V1, REPLAY_LIMITS, replay_input_key
from reexecute import verified_cases


def baseline(evidence, label, row, digest, generation):
    summary = json.loads((evidence / f'{label}-{EARLY_RECHECK_V1}.json').read_bytes())
    settings = row['settings']
    if (summary['source_run_id'], summary['artifact_sha256'], summary['seeds'], summary['G'], summary['T']) != (
        row['id'], digest, settings['seeds'], generation, settings['budget']
    ):
        raise ValueError(f'Baseline and archive mismatch for {label}')
    with sqlite3.connect(f'{(evidence / "events.sqlite").resolve().as_uri()}?mode=ro', uri=True) as db:
        phases = [json.loads(payload) for payload, in db.execute(
            "SELECT payload FROM events WHERE run_id=? AND json_extract(payload, '$.stage')='phase_result'",
            (summary['run_id'],))]
    [search] = [phase['result'] for phase in phases if phase['phase'] == 'search']
    if (search['observation_delivery_incomplete'] or summary['search']['late_rechecks']
            or search['status'] != 'TIMEOUT'
            or len(search['candidates']) != summary['search']['findings']
            or search['observation_chain_hash'] != summary['search']['chain_hash']):
        raise ValueError(f'Expected complete first-confirmation evidence and exhausted Buggy budget for {label}')
    ids = {replay_input_key(case['id'], case['input']): case['counterexample_id'] for case in search['candidates']}
    if len(ids) != len(search['candidates']):
        raise ValueError(f'Duplicate Buggy candidates in {label}')
    budget = settings['budget'] - generation
    replays = {}
    for phase in phases:
        if (phase['phase'] == 'replay' and phase['result'].get('completed_checks', 0)
                and phase['result']['status'] in {'PASS', 'FAIL'}):
            selection = phase['selection']
            key = replay_input_key(selection['id'], selection['input'])
            replays.setdefault(ids[key], phase['result']['status'])
    return summary, {**search, 'duration': budget}, replays


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    compare = run_path(str(Path(__file__).with_name('compare-recheck.py')))['compare']
    observation_delivery.ROOT = 'http://127.0.0.1:8000/observations'
    for pair in ('intervals', 'reservations'):
        for row, code, digest, generation in verified_cases(args.archives / f'{pair}.zip'):
            settings = row['settings']
            if settings['methods'] != ['C']:
                continue
            label = f'{pair}-{settings["requirements"][0]}'
            full, search, replays = baseline(args.baseline, label, row, digest, generation)
            (args.output / f'{label}-full.json').write_text(json.dumps(full, indent=2) + '\n', encoding='utf-8')
            for limit in REPLAY_LIMITS:
                result = compare(args.output, label, pair, code, settings['seeds'], generation, EARLY_RECHECK_V1,
                                 total=settings['budget'], source=row['id'], replay_limit=limit,
                                 archived_search=search, baseline_replays=replays)
                if result['exploration']['delivery_incomplete']:
                    raise RuntimeError(f'Incomplete Fixed delivery for {label}, limit {limit}')


if __name__ == '__main__':
    main()
