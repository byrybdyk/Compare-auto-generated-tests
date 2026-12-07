"""Verify the #46 technical comparison from committed Runner observations."""

import argparse
import json
import sqlite3
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path

from app.accumulated_fixture import artifact
from app.accumulated_metrics import metrics_from_evidence
from app.observation_integrity import EMPTY, encode, extend
from app.protocol_v2 import ACCUMULATED_EXECUTION, ACCUMULATED_PROTOCOL, canonical
from app.technical_execution import EARLY_RECHECK_V1
from reexecute import verified_cases


def case_key(case):
    return canonical([case['id'], case['input']])


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def verify_observations(observations, event, receipt, summary, seeds, containers):
    result = event['result'].copy()
    phase = event['phase']
    seed = seeds['hypothesis_search' if phase == 'search' else 'hypothesis_explore']
    candidates = result.pop('candidates')
    early = result.pop('early_rechecks')
    count = result.pop('delivered_observations')
    result.pop('transfer_seconds')
    unique_inputs = result.pop('unique_observed_property_inputs')
    assert not result.pop('observation_delivery_incomplete') and not summary['delivery_incomplete']
    assert result['status'] == summary['status']
    chain = result.pop('observation_chain_hash')
    seal = result.pop('observation_summary_hash')
    assert receipt == (count, 1, chain, 0)
    assert count == len(observations) == summary['delivered_observations']
    actual, checks = EMPTY, 0
    findings, failures, inputs, rechecks = {}, {}, set(), {}
    resumed = False
    confirmed = False

    remember_container(result, containers)
    for index, observed in enumerate(observations, 1):
        assert observed.pop('delivery_sequence') == index
        observed.pop('delivery_id')
        actual = extend(actual, encode(observed))
        if 'check_result' in observed:
            check = observed['check_result']
            checks += check['status'] in {'PASS', 'FAIL'}
            if 'input' in check:
                key = case_key(check)
                inputs.add(key)
                if check['status'] == 'FAIL':
                    failures.setdefault(key, None)
            resumed |= confirmed
        elif 'property_progress' in observed:
            progress = observed['property_progress']
            scope = [progress['schedule'], seed, phase, progress['id']]
            expected = sha256(encode(scope).encode()).digest()[:16]
            assert progress['seed'] == int.from_bytes(expected, 'big')
        elif 'early_recheck' in observed:
            identifier = observed['counterexample_id']
            assert identifier in findings and identifier not in rechecks and not confirmed
            repeat = observed['early_recheck']
            remember_container(repeat['result'], containers)
            rechecks[identifier] = repeat
            confirmed = repeat['result']['status'] == 'FAIL' and repeat['result']['completed_checks'] > 0
        elif 'counterexample_id' in observed:
            identifier = observed['counterexample_id']
            assert identifier not in findings and case_key(observed) in failures
            findings[identifier] = observed

    assert actual == chain == summary['chain_hash']
    assert extend(actual, encode(result)) == seal == summary['summary_hash']
    assert checks == result['completed_checks'] == summary['completed_checks']
    assert len(inputs) == unique_inputs == summary['unique_inputs']
    assert list(findings.values()) == candidates
    assert list(map(case_key, candidates)) == list(failures)
    assert len(candidates) == summary['findings']
    assert early == [{'counterexample_id': identifier, **repeat}
                     for identifier, repeat in rechecks.items()]
    assert [repeat['result']['status'] for repeat in rechecks.values()] == summary['early_rechecks']
    return resumed


def remember_container(result, containers):
    if name := result.get('container'):
        assert name not in containers
        containers.add(name)


def verify_run(db, summary, historical):
    run_id = summary['run_id']
    receipts = {phase_id: rest for phase_id, *rest in db.execute(
        'SELECT phase_id,cursor,finished,chain_hash,ack_pending FROM observation_imports WHERE run_id=?',
        (run_id,))}
    pending = {}
    evidence, replay, containers, budget_by_revision = [], {}, set(), {}
    resumed = False
    provenance = None
    terminal = None
    budget = historical['T'] - historical['G']
    assert budget == summary['revision_budget']
    for payload, in db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY rowid', (run_id,)):
        event = json.loads(payload)
        stage = event.get('stage')
        if 'delivery_id' in event:
            pending.setdefault(event['delivery_id'], []).append(event)
        elif stage == 'technical_reexecution':
            assert all(event[field] == summary[field] == expected for field, expected in historical.items())
            assert provenance is None and event['mode'] == summary['mode']
            provenance = event
        elif stage in {'phase_result', 'recheck', 'transfer_incompatible'}:
            evidence.append(event)
            assert event['artifact_sha256'] == historical['artifact_sha256']
            if stage != 'phase_result':
                continue
            phase, result = event['phase'], event['result']
            if phase in {'search', 'explore'}:
                [phase_id] = pending.keys()
                details = summary['search' if phase == 'search' else 'exploration']
                resumed |= verify_observations(pending.pop(phase_id), event, tuple(receipts.pop(phase_id)),
                                               details, historical['seeds'], containers)
            else:
                revision = event['revision']
                assert 0 < event['budget'] <= budget_by_revision.get(revision, budget)
                if revision == 'fixed' and revision not in budget_by_revision and phase == 'replay':
                    assert event['budget'] == budget
                budget_by_revision[revision] = event['budget']
                remember_container(result, containers)
                if phase == 'replay':
                    key = case_key(event['selection'])
                    status = result['status']
                    if status in {'PASS', 'FAIL'}:
                        [observed] = result['case_results']
                        assert result['completed_checks'] == 1
                        assert case_key(observed) == key and observed['status'] == status
                    if key in replay:
                        assert replay[key] == 'FAIL'
                    else:
                        replay[key] = status
        elif stage == 'completed':
            assert terminal is None
            terminal = event

    assert provenance is not None and not pending and not receipts
    assert terminal['classification_version'] == ACCUMULATED_EXECUTION
    [search] = [e['result'] for e in evidence if e.get('phase') == 'search']
    candidates = search['candidates']
    candidate_ids = {case_key(case): case['counterexample_id'] for case in candidates}
    reproduced = {item['counterexample_id'] for item in search['early_rechecks']
                  if item['result']['status'] == 'FAIL' and item['result']['completed_checks'] > 0}
    reproduced.update(candidate_ids[case_key(e['selection'])] for e in evidence
                      if e['stage'] == 'phase_result' and e['revision'] == 'buggy'
                      and e['phase'] == 'recheck' and e['result']['status'] == 'FAIL'
                      and e['result']['completed_checks'] > 0)
    assert reproduced == {e['counterexample_id'] for e in evidence
                  if e['stage'] == 'recheck' and e['revision'] == 'buggy'
                  and e['reproduction'] == 'REPRODUCED'}
    if summary['mode'] == EARLY_RECHECK_V1:
        candidates = sorted(candidates, key=lambda case: case['counterexample_id'] not in reproduced)
    if summary['source_run_id'] is not None and summary['mode'] == EARLY_RECHECK_V1:
        assert reproduced and resumed
    plan = list(map(case_key, candidates))
    assert list(replay) == plan[:len(replay)]
    counts = Counter(replay.get(key, 'NOT_RUN') for key in plan)
    assert counts == summary['replay_counts']
    metrics = metrics_from_evidence(evidence)
    assert metrics == summary['metrics'] == terminal['metrics']
    return {**summary, 'independent_metrics': metrics, 'observed_replay_cases': len(replay),
            'checks_after_early_confirmation': resumed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('evidence', type=Path, nargs='+')
    parser.add_argument('--partial', action='store_true', help='Verify completed runs only')
    args = parser.parse_args()
    historical = {}
    for pair in ('intervals', 'reservations'):
        for row, _, checksum, generation in verified_cases(args.archives / f'{pair}.zip'):
            settings = row['settings']
            if settings['methods'] == ['C']:
                label = f"{pair}-{settings['requirements'][0]}"
                historical[label] = dict(label=label, source_run_id=row['id'], artifact_sha256=checksum,
                                         seeds=settings['seeds'], T=settings['budget'], G=generation)
    historical['synthetic'] = dict(label='synthetic', source_run_id=None,
                                   artifact_sha256=sha256(artifact('C').encode()).hexdigest(),
                                   seeds={'hypothesis_search': 17, 'hypothesis_explore': 17}, T=120, G=115)
    runs, sources, verified = [], {}, set()
    for folder in args.evidence:
        path = folder / 'events.sqlite'
        sources[folder.name] = digest(path)
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            assert db.execute('PRAGMA quick_check').fetchall() == [('ok',)]
            for report in sorted(folder.glob('*.json')):
                summary = json.loads(report.read_bytes())
                label, mode = summary['label'], summary['mode']
                assert mode in (ACCUMULATED_PROTOCOL, EARLY_RECHECK_V1) and (label, mode) not in verified
                try:
                    runs.append(verify_run(db, summary, historical[label]))
                except (AssertionError, KeyError, ValueError) as error:
                    error.add_note(f'{label}, {mode}, {summary["run_id"]}')
                    raise
                verified.add((label, mode))
    if not args.partial:
        assert verified == {(label, mode) for label in historical
                            for mode in (ACCUMULATED_PROTOCOL, EARLY_RECHECK_V1)}
    print(json.dumps({'sqlite_sha256': sources, 'runs': runs}, indent=2))


if __name__ == '__main__':
    main()
