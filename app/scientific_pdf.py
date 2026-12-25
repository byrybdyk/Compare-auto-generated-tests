"""Compact evidence for the scientific presentation of a completed session."""

import json
from collections import Counter, defaultdict
from hashlib import sha256

from app import experiment_summary as summary

PILOT_CONTEXT_SHA256 = '744b99b6fe06269f45279791fa5c3bf37e41ad3d334b36c6d361a131d53093f7'


def phase_totals(run):
    phases = defaultdict(list)
    skips = defaultdict(Counter)
    for phase in run['phases']:
        scope = phase['revision'], phase['phase']
        result = phase['result']
        if result.get('status') == 'NOT_RUN':
            skips[scope][result.get('stop_reason') or 'NOT_RUN'] += 1
        else:
            phases[scope].append(result)
    for (revision, phase, reason), count in run['skipped'].items():
        skips[revision, phase][reason or 'NOT_RUN'] += count
    for revision, phase in dict.fromkeys([*phases, *skips]):
        results = phases.get((revision, phase), [])
        stops = skips.get((revision, phase), {})
        checks = [(result.get('counters') or {}).get('completed_checks', result.get('completed_checks'))
                  for result in results]
        times = [result.get('duration') for result in results]
        yield {'revision': revision, 'phase': phase, 'checks': sum(checks) if None not in checks else None,
               'seconds': sum(times) if times and None not in times else None,
               'skipped': sum(stops.values()), 'executed': len(times), 'skip_reasons': dict(stops)}


def finding_sample(session_id, defect, runs):
    candidates = []
    reviewed = session_id == summary.REVIEWED_SESSION and defect == 'reservations'
    for run in runs:
        for item in run['sample']:
            event = item['finding']
            outcomes = item['outcomes']
            reproduced = 'REPRODUCED' in outcomes.get((event['revision'], 'Recheck'), ())
            fixed_pass = any('PASS' in statuses for (revision, _), statuses in outcomes.items() if revision == 'fixed')
            candidates.append({
                'number': run['number'], 'cell': f'{run["method"]} / {run["requirements"]}',
                'case_id': event['case_id'], 'oracle': event.get('oracle'), 'event_index': item['event_index'],
                'phase': event.get('phase'), 'revision': event['revision'], 'reason': event.get('reason'),
                'initial_reproduction': event.get('reproduction'), 'reproduced': reproduced, 'fixed_pass': fixed_pass,
                'reviewed_false_positive': summary.reviewed_false_positive(item, reviewed),
                'outcomes': [{'revision': revision, 'phase': phase, 'statuses': sorted(statuses)}
                             for (revision, phase), statuses in outcomes.items() if statuses],
                'input': json.dumps(event['input'], ensure_ascii=False),
            })
    selected = []
    for matches in (lambda case: case['reviewed_false_positive'],
                    lambda case: not case['reproduced'],
                    lambda case: case['revision'] == 'buggy' and case['reproduced'] and case['fixed_pass']):
        case = next((case for case in candidates if case not in selected and matches(case)), None)
        if case is not None:
            selected.append(case)
    return selected or candidates[:1]


def build_data(session_id, runs, fixture=None):
    if not summary.supported(runs):
        raise ValueError('Select a completed generation-4 defect session.')
    defect = runs[0]['defect']
    _, _, interface, diff, description = summary.defect_sources(runs, fixture)
    pilot_pair = defect == 'youtube-dl-1' and all(
        sha256((run['context'].get('buggy_code') or '').encode()).hexdigest() == PILOT_CONTEXT_SHA256 for run in runs)
    if pilot_pair:
        description = (
            'В match_str Buggy проверяет одни и те же условия наличия и отсутствия для любых значений. '
            'Поэтому положительный унарный фильтр принимает False, а отрицательный его отвергает. '
            'Fixed использует истинность самого логического значения и сохраняет проверку наличия для остальных типов.'
        )
    requirements = {
        variant: list(dict.fromkeys(run['context']['requirements'] for run in runs
                                    if run['requirements'] == variant
                                    and isinstance(run['context'].get('requirements'), str)))
        for variant in summary.REQUIREMENTS
    }

    def evidence(run):
        diagnostics = run.get('execution_diagnostics', {})
        return {
            **{key: run.get(key) for key in ('id', 'number', 'provider', 'model', 'classification_version',
                                            'metrics', 'generation_seconds', 'observation_delivery_incomplete')},
            'order': run['settings'].get('execution_order'),
            'budget': run.get('execution_budget', {}),
            'unknown': diagnostics.get('unknown', run.get('unknown_reasons', {})),
            'unknown_evidence': diagnostics.get('unknown_evidence', {}),
            'findings': dict(run['findings']),
            'phases': list(phase_totals(run)),
        }

    return {'session_id': session_id, 'defect': defect, 'interface': interface,
            'diff': diff, 'description': description, 'pilot_pair': pilot_pair, 'requirements': requirements,
            'cells': [{'method': method, 'requirements': variant,
                       'runs': [evidence(run) for run in runs if (run['method'], run['requirements']) == (method, variant)]}
                      for method, variant in summary.CELLS],
            'sample': finding_sample(session_id, defect, runs)}
