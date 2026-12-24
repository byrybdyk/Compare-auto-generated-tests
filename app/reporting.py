"""Descriptive protocol v0.1 aggregation from retained primary events only."""
from app.protocol_v2 import ACCUMULATED_PROTOCOL, SUPPORTED_PROTOCOLS
from collections import defaultdict
from datetime import datetime
from statistics import mean

from app.run_queue import preserved_metrics
from app.accumulated_metrics import incomplete_delivery
from app.execution_diagnostics import execution_diagnostics
from app.scientific_metrics import scientific_method, scientific_outcomes
from app.technical_execution import SCIENTIFIC_ORDERS

VERSION = 1


def generation_timing(events):
    attempts = []
    current = {'attempt': 1, 'carried_seconds': 0, 'cumulative_seconds': 0}
    tracked = False
    for event in events:
        if event['stage'] == 'attempt_started':
            if current['cumulative_seconds'] or tracked:
                attempts.append(current)
            current = {'attempt': event['attempt'], 'carried_seconds': event.get('carried_generation_seconds', 0), 'cumulative_seconds': 0}
            tracked = event.get('gateway_recovery_enabled', False)
            if tracked:
                current.update(cumulative_seconds=current['carried_seconds'], budget_seconds=event['generation_budget'])
        elif event['stage'] in {'artifact_saved', 'generation_stopped'}:
            current['cumulative_seconds'] = max(current['cumulative_seconds'], event.get('generation_seconds', 0))
            if tracked and event['stage'] == 'generation_stopped':
                current.update(reason=event['reason'], evidence=event.get('evidence', {}))
            elif tracked and event['stage'] == 'artifact_saved':
                current['reason'] = 'ARTIFACT_SAVED'
        elif tracked and event['stage'] == 'generation_event':
            data = event['event']
            if data.get('type') == 'generation_reserved':
                current['job_id'] = data['id']
            if data.get('type') == 'gateway_http':
                current.setdefault('http', []).append({'route': data['route'], 'status': data['status']})
            if data.get('type') == 'started':
                current['model_started'] = True
        elif tracked and event['stage'] == 'gateway_recovery':
            current.update(cumulative_seconds=event['generation_seconds'], recovery=event['decision'],
                           remaining_seconds=event['remaining_seconds'], evidence=event['evidence'])
    if current['cumulative_seconds'] or tracked:
        attempts.append(current)
    for attempt in attempts:
        attempt['elapsed_seconds'] = max(0, attempt['cumulative_seconds'] - attempt['carried_seconds'])
    return attempts


def metric(rows, name):
    defects = defaultdict(list)
    for row in rows:
        defects[row['defect']].append(row['metrics'][name])
    lower, upper, defined = [], [], []
    known = 0
    for values in defects.values():
        selected = [value for value in values if value in (0, 1)]
        known += len(selected)
        lower.append(sum(selected) / len(values))
        upper.append((sum(selected) + len(values) - len(selected)) / len(values))
        if selected:
            defined.append(mean(selected))
    return {'lower': mean(lower) if lower else None, 'upper': mean(upper) if upper else None,
            'defined': mean(defined) if defined else None, 'defects': len(defects),
            'covered_defects': len(defined), 'coverage': len(defined) / len(defects) if defects else None,
            'defined_runs': known, 'unknown_runs': len(rows) - known,
            'denominator': len(rows), 'unknown_fraction': (len(rows) - known) / len(rows) if rows else None}


def partial_phases(events):
    pending = {}
    for event in events:
        stage = event['stage']
        if stage in {'counterexample', 'exploration_finding'}:
            scope = ('buggy', 'search') if stage == 'counterexample' else ('fixed', 'explore')
        elif stage in {'phase_started', 'phase_result', 'check_result', 'property_progress'}:
            scope = (event['revision'], event['phase'])
        else:
            continue
        if stage == 'phase_result':
            pending.pop(scope, None)
            continue
        counts, properties = pending.setdefault(scope, (defaultdict(int), {}))
        if stage == 'property_progress':
            progress = event['property']
            properties[progress['id']] = progress
        elif stage == 'check_result':
            status = event['result']['status']
            counts['started_checks'] += bool(event['result'].get('check_started'))
            if status in {'PASS', 'FAIL'}:
                counts['completed_checks'] += 1
                counts['passes' if status == 'PASS' else 'failures'] += 1
            elif status == 'PRECONDITION_SKIPPED':
                counts['precondition_skips'] += 1
            else:
                counts['technical_errors'] += 1
        elif stage in {'counterexample', 'exploration_finding'}:
            counts['counterexamples'] += 1
    result = []
    for (revision, phase), (counts, properties) in pending.items():
        if properties:
            for name, field in (('examples', 'examples'), ('started_checks', 'started'),
                                ('precondition_skips', 'PRECONDITION_SKIPPED'),
                                ('passes', 'PASS'), ('failures', 'FAIL')):
                counts[name] = max(counts[name], sum(row.get(field, 0) for row in properties.values()))
            counts['completed_checks'] = counts['passes'] + counts['failures']
        result.append({'stage': 'phase_partial', 'revision': revision, 'phase': phase,
                       'result': {'status': 'PARTIAL', 'counters': dict(counts),
                                  'properties': {key: {'reason': 'PARTIAL', **row}
                                                 for key, row in properties.items()}}})
    return result


def build_report(records, now=None, *, include_events=True, prepare_run=None):
    """Input: ordered run settings/status/attempts/events; output is JSON serializable."""
    from time import time
    now = time() if now is None else now
    rows = []
    grouped = defaultdict(list)
    for record in records:
        settings, events = record['settings'], record['events']
        provenance = settings.get('provenance', {})
        admitted = next((event['event'] for event in events if event.get('event', {}).get('type') == 'started'), {})
        phases = [event for event in events if event['stage'] == 'phase_result']
        if provenance.get('protocol_version') == ACCUMULATED_PROTOCOL:
            phases.extend(partial_phases(events))
        terminal = next((event for event in reversed(events) if event['stage'] == 'completed'), {})
        start = next((event['at'] for event in events if event['stage'] == 'generation' and 'at' in event), None)
        end = terminal.get('at') or terminal.get('cancelled_at') or terminal.get('recovered_at')
        elapsed = (max(0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())
                   if start is not None and end is not None else None)
        started = record.get('attempts', 0) > 0 or record['status'] in {'COMPLETED', 'CANCELLED_DURING_EXECUTION'}
        method = scientific_method(events)
        delivery_incomplete = incomplete_delivery(events) if method else False
        reason_sources = {}
        scientific = scientific_outcomes(events, method, incomplete=delivery_incomplete,
                                         reason_sources=reason_sources) if method else {}
        metrics = scientific['metrics'] if method else preserved_metrics(events)
        if settings.get('execution_order') in SCIENTIFIC_ORDERS:
            metrics.setdefault('F_all', 'UNKNOWN')
        metrics = {name: value if value in (0, 1) else 'UNKNOWN' for name, value in metrics.items()}
        waits = [event for event in events if event['stage'] == 'quota_wait']
        closed = [event.get('wait_seconds', 0) for event in events if event['stage'] in {'quota_probe', 'quota_wait_closed'}]
        open_wait = (max(0, now - waits[-1]['waiting_since']) if record['status'] == 'WAITING_FOR_QUOTA' and waits else 0)
        reproduction = []
        rechecks = defaultdict(int)
        for event in events:
            if 'reproduction' in event or 'fixed_reproduction' in event:
                reproduction.append(event)
            if event['stage'] == 'recheck':
                key = f"{event.get('revision', 'unknown')} / {event.get('reproduction', 'UNKNOWN')}"
                rechecks[key] += 1
        timings = generation_timing(events)
        recovery = next((event for event in reversed(events) if event['stage'] == 'gateway_recovery'), {})
        legacy_generation = [event['generation_seconds'] for event in events if event['stage'] == 'buggy' and 'generation_seconds' in event]
        generation = (sum(attempt['elapsed_seconds'] for attempt in timings) if timings else
                      max(legacy_generation) if legacy_generation else 0 if not started else None)
        durations = [event['result']['duration'] for event in phases if 'duration' in event.get('result', {})]
        counts = defaultdict(int)
        for phase in phases:
            for name, value in phase.get('result', {}).get('counters', {}).items():
                if name in {'generated_cases', 'valid_cases', 'generated_properties'}:
                    counts[name] = max(counts[name], value)
                else:
                    counts[name] += value
        if provenance.get('protocol_version') in SUPPORTED_PROTOCOLS and settings['methods'][0] == 'A':
            for event in events:
                data = event.get('event', {})
                if data.get('type') == 'completed' and isinstance(data.get('result', {}).get('checks'), list):
                    counts['generated_cases'] = len(data['result']['checks'])
        timing_source = 'phase_result' if phases else 'not_recorded'
        if not phases and 'buggy' in terminal:
            phases = [{'stage': 'legacy_terminal_results', **terminal}] + [event for event in events if 'recheck' in event['stage']]
            results = [terminal['buggy'], terminal.get('exploration', {})]
            results += [item.get('result', {}) for item in terminal.get('replays', [])]
            if not terminal.get('replays'):
                results.append(terminal.get('fixed', {}))
            results += [event.get('result', {}) for event in events if 'recheck' in event['stage']]
            durations = [result['duration'] for result in results if isinstance(result, dict) and 'duration' in result]
            timing_source = 'legacy_terminal_and_rechecks'
        row = {'id': record['id'], 'number': record.get('number'), 'status': record['status'],
               'started': started, 'provider': settings.get('provider', 'Mock'),
               'model': provenance.get('model', admitted.get('model')), 'digest': provenance.get('digest', admitted.get('digest')),
               'protocol_version': provenance.get('protocol_version', '0.1'),
               'classification_version': provenance.get('classification_version'),
               'configuration_id': provenance.get('configuration_id'),
               'defect': settings.get('defect', 'score-fixture'), 'method': settings['methods'][0],
               'requirements': settings['requirements'][0], 'settings': settings,
               'metrics': metrics, 'reason': terminal.get('reason') or (
                   recovery.get('decision') if record['status'] == 'PAUSED' else None),
               **{name: value for name, value in scientific.items() if name != 'metrics'},
               'attempts': record.get('attempts', 0), 'generation_seconds': generation,
               'generation_attempts': timings,
               'budget_generation_seconds': timings[-1]['cumulative_seconds'] if timings else None,
               'phase_seconds': sum(durations) if durations else 0 if not started else None,
               'elapsed_seconds': elapsed,
               'phase_timing_source': timing_source,
               'execution_counters': dict(counts),
               'phases': phases, 'reproduction': reproduction, 'rechecks': dict(rechecks),
               'quota': {'interruptions': len(waits), 'wait_seconds': sum(closed) + open_wait,
                         'open_wait': record['status'] == 'WAITING_FOR_QUOTA', 'history': waits}}
        if include_events:
            row['events'] = events
        if method:
            row['execution_diagnostics'] = execution_diagnostics(
                events, method, incomplete=delivery_incomplete, outcomes=scientific, reason_sources=reason_sources)
        if row['protocol_version'] == ACCUMULATED_PROTOCOL:
            row['observation_delivery_incomplete'] = delivery_incomplete if method else incomplete_delivery(events)
            budget_g = row['budget_generation_seconds'] if any('budget_seconds' in item for item in timings) else generation
            if record['status'] == 'WAITING_FOR_QUOTA' and any('budget_seconds' in item for item in timings):
                budget_g = 0
            available = max(0, settings.get('budget', 120) - budget_g) if budget_g is not None else None
            row['execution_budget'] = {
                'T': settings.get('budget', 120), 'G': budget_g, 'available_per_revision': available,
                'llm_requests': sum(event.get('event', {}).get('type') == 'request' for event in events),
                'revision_seconds': {
                    revision: sum(event['result'].get('duration', 0) for event in phases
                                  if event.get('revision') == revision)
                    for revision in ('buggy', 'fixed')},
            }
        if prepare_run is not None:
            prepare_run(row, events)
        rows.append(row)
        grouped[(row['provider'], row['model'], row['digest'], row['method'], row['requirements'],
                 row['protocol_version'], row['classification_version'], settings.get('generation_profile'),
                 row['configuration_id'], settings.get('execution_order'))].append(row)
        # Release the journal before the input iterator loads the next run.
        del record, events
    intermediate = any(row['status'] != 'COMPLETED' or row.get('observation_delivery_incomplete') for row in rows)
    groups = []
    for key, planned in grouped.items():
        started = [row for row in planned if row['started']]
        groups.append({'provider': key[0], 'model': key[1], 'digest': key[2], 'method': key[3], 'requirements': key[4],
            'protocol_version': key[5], 'classification_version': key[6], 'generation_profile': key[7],
            'configuration_id': key[8],
            'planned_runs': len(planned), 'started_runs': len(started),
            'completed_runs': sum(row['status'] == 'COMPLETED' for row in planned),
            'planned_defects': len({row['defect'] for row in planned}),
            'intermediate': intermediate, 'scientific': key[0] != 'Mock' and key[7] not in {'technical', 'pilot'},
            'D': metric(started, 'D'), 'F': metric(started, 'F'),
            **({'F_all': metric(started, 'F_all')} if key[9] in SCIENTIFIC_ORDERS else {}),
            'quota_interruptions': sum(row['quota']['interruptions'] for row in planned),
            'quota_wait_seconds': sum(row['quota']['wait_seconds'] for row in planned)})
    return {'metrics_version': VERSION, 'aggregation': 'equal_defect_weight', 'intermediate': intermediate,
            'descriptive_groups': groups,
            'scientific_groups': [group for group in groups if group['scientific'] and not intermediate],
            'runs': rows}
