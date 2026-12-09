"""Presentation of recorded evidence for the browser."""

import json

RESULT_FIELDS = ('status', 'stop_reason', 'duration', 'counters', 'properties',
                 'completed_checks', 'observation_delivery_incomplete', 'runner_observations',
                 'delivered_observations', 'observation_journal_seconds', 'observation_transfer_seconds')
JOURNAL_STAGES = {
    'findings': ('counterexample', 'exploration_finding', 'finding', 'early_recheck', 'recheck',
                 'replay_plan', 'transfer_incompatible'),
    'execution': ('phase_started', 'phase_result', 'check_result', 'property_progress'),
    'generation': ('context', 'generation', 'generation_event', 'generation_stopped', 'artifact_saved'),
}


def compact_result(result):
    return {key: result[key] for key in RESULT_FIELDS if key in result}


def monitor_event(event):
    result = {key: value for key, value in event.items()
              if key not in {'result', 'buggy', 'fixed', 'exploration', 'replays', 'candidates'}}
    if event['stage'] == 'replay_plan':
        result.pop('selected', None)
        result.pop('omitted_findings', None)
    if 'replay_plan' in result:
        result.pop('replay_plan')
    for key in ('result', 'buggy', 'fixed', 'exploration'):
        if key in event and isinstance(event[key], dict):
            result[key] = compact_result(event[key])
            if isinstance(event[key].get('logs'), str):
                result[key]['logs'] = event[key]['logs'][:2048]
    if 'replays' in event:
        result['replay_counts'] = replay_counts(event['replays'])
        if len(event['replays']) <= 5:
            result['replays'] = [
                {**replay, 'result': compact_result(replay['result'])} for replay in event['replays']
            ]
    return result


def replay_counts(replays):
    return {'recorded': len(replays),
            'completed': sum(replay['result'].get('status') in {'PASS', 'FAIL'} for replay in replays)}


def report_run(run, events):
    phases, remaining, failing = report_phases(run.pop('phases'), run['method'])
    run.pop('reproduction')
    evidence = {}
    rechecks = {}
    for event in events:
        stage = event['stage']
        if event.get('code') and 'artifact_saved' not in evidence:
            evidence['artifact_saved'] = {'code': event['code']}
        if stage in {'context', 'artifact_saved', 'check', 'technical_reexecution', 'completed'}:
            evidence[stage] = monitor_event(event)
        if stage == 'recheck':
            status = event.get('reproduction', 'UNKNOWN')
            key = f"{event.get('revision', 'unknown')} / {status}"
            rechecks[key] = rechecks.get(key, 0) + 1
        recorded_input = event.get('input')
        if recorded_input is None:
            recorded_input = event.get('arguments')
        if (recorded_input is not None and
                stage in {'counterexample', 'exploration_finding', 'finding'} and len(failing) < 5):
            failing.append({'revision': event.get('revision', 'buggy' if stage == 'counterexample' else 'fixed'),
                            'caseId': event.get('case_id'), 'input': recorded_input})
    for entry in evidence.values():
        entry.pop('replays', None)
    if not failing and evidence.get('check', {}).get('check', {}).get('arguments'):
        for phase in phases:
            if phase['result'].get('status') == 'FAIL':
                failing.append({'revision': phase['revision'], 'input': evidence['check']['check']['arguments']})
                break
    run.update(phases=phases, remaining=remaining, evidence=evidence, failing_inputs=failing, rechecks=rechecks)


def report_phases(phases, method):
    grouped = {}
    remaining = {}
    failing = {}
    for phase in phases:
        if phase['stage'] == 'legacy_terminal_results':
            legacy = [{'revision': 'buggy', 'phase': 'search' if method == 'C' else 'evaluate',
                       'result': phase.get('buggy', {})}]
            if phase.get('fixed') and not phase.get('replays'):
                legacy.append({'revision': 'fixed', 'phase': 'evaluate', 'result': phase['fixed']})
            if phase.get('exploration'):
                legacy.append({'revision': 'fixed', 'phase': 'explore', 'result': phase['exploration']})
            for entry in legacy:
                add_phase(grouped, remaining, failing, entry)
            for item in phase.get('replays', []):
                add_phase(grouped, remaining, failing, {'revision': 'fixed', 'phase': 'replay', **item})
        else:
            add_phase(grouped, remaining, failing, phase)
    return list(grouped.values()), remaining, list(failing.values())


def add_phase(grouped, remaining, failing, phase):
    result = phase.get('result', {})
    revision, name = phase.get('revision'), phase.get('phase')
    if not revision or not name:
        return
    status, reason = result.get('status'), result.get('stop_reason')
    key = (revision, name, status, reason, bool(result.get('observation_delivery_incomplete')))
    entry = grouped.setdefault(key, {'revision': revision, 'phase': name, 'count': 0,
                                     'result': {}, 'duration': None})
    entry['count'] += 1
    entry['result'] = compact_result(result)
    if isinstance(result.get('duration'), (int, float)):
        entry['duration'] = (entry['duration'] or 0) + result['duration']
    if isinstance(phase.get('budget'), (int, float)):
        remaining[revision] = max(0, phase['budget'] - (result.get('duration') or 0))
    for case in result.get('case_results', []):
        if case.get('status') == 'FAIL' and case.get('input') is not None and len(failing) < 5:
            failing[(revision, case.get('id'), json.dumps(case['input']))] = {
                'revision': revision, 'caseId': case.get('id'), 'input': case['input'],
            }
    if status == 'FAIL' and not result.get('case_results') and len(failing) < 5:
        arguments = phase.get('arguments')
        if arguments is not None:
            failing[(revision, None, json.dumps(arguments))] = {'revision': revision, 'input': arguments}
