"""Select saved PDF evidence without sending the primary journal to the browser."""

from collections import Counter

from app.diagnostics_view import report_run


TRANSPORT_STAGES = {'gateway_recovery', 'gateway_probe', 'quota_wait', 'quota_probe',
                    'quota_wait_closed', 'generation_stopped', 'provider_paused'}
TRANSPORT_EVENTS = {'gateway_http', 'request_rejected', 'error', 'provider_error'}
TIMES = ('observation_journal_seconds', 'observation_transfer_seconds',
         'container_create_seconds', 'process_seconds', 'cleanup_seconds')


def prepare_pdf_run(run, events):
    prompts = {}
    transport = Counter()
    phase_times = {}
    checks = []
    phase_counts = Counter()
    for event in events:
        stage = event['stage']
        data = event.get('event', {})
        kind = data.get('type') if isinstance(data, dict) else None
        if stage == 'generation_event' and kind == 'request':
            payload = data.get('payload', {})
            text = payload.get('requirements')
            context = payload.get('context')
            messages = data.get('body', {}).get('messages', [])
            if messages:
                text = next((message.get('content') for message in messages if message.get('role') == 'system'), None)
                context = next((message.get('content') for message in messages if message.get('role') == 'user'), None)
            if isinstance(text, str) or isinstance(context, str):
                key = (text if isinstance(text, str) else None, context if isinstance(context, str) else None)
                prompt = prompts.setdefault(key, {'prompt': key[0], 'context': key[1],
                                                  'version': data.get('prompt_version'), 'count': 0})
                prompt['count'] += 1
        if stage in TRANSPORT_STAGES or (stage == 'generation_event' and kind in TRANSPORT_EVENTS):
            source = data if stage == 'generation_event' else event
            transport[(kind if stage == 'generation_event' else stage, source.get('route'),
                       source.get('status') or source.get('http_status'),
                       source.get('reason') or source.get('code') or source.get('decision'))] += 1
        if stage != 'phase_result':
            continue
        result = event.get('result', {})
        revision, phase = event.get('revision'), event.get('phase')
        scope = revision, phase
        phase_counts[scope] += 1
        totals = phase_times.setdefault(scope, {})
        for field in TIMES:
            if isinstance(result.get(field), (int, float)):
                entry = totals.setdefault(field, {'seconds': 0, 'count': 0})
                entry['seconds'] += result[field]
                entry['count'] += 1
        for case in result.get('case_results', []):
            if len(checks) == 30:
                break
            checks.append({'revision': revision, 'phase': phase,
                           **{key: case[key] for key in ('id', 'input', 'status', 'reason') if key in case}})
    report_run(run, events)
    context = run['evidence'].get('context', {})
    run['evidence'] = {key: run['evidence'][key] for key in ('artifact_saved', 'completed')
                       if key in run['evidence']}
    if 'requirements' in context:
        run['evidence']['context'] = {'requirements': context['requirements']}
    run.update(prompts=list(prompts.values()), check_sample=checks,
               transport=[{'event': stage, 'route': route, 'status': status, 'reason': reason, 'count': count}
                          for (stage, route, status, reason), count in transport.items()],
               phase_times=[{'revision': revision, 'phase': phase, 'measurements': totals,
                             'count': phase_counts[revision, phase]}
                            for (revision, phase), totals in phase_times.items() if totals])
