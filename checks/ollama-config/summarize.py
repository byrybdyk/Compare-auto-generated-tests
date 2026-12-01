"""Compute descriptive selection metrics from immutable per-configuration evidence."""
import argparse
import json
import re
import statistics
from pathlib import Path


def json_lines(path):
    with path.open(encoding='utf-8-sig') as source:
        return [json.loads(line) for line in source if line.strip()]


def peak(values):
    return max(values, default=None)


def memory_mib(value):
    match = re.match(r'^([\d.]+)\s*(B|KiB|MiB|GiB)\s*/', value or '')
    if not match:
        return None
    scale = {'B': 1 / 2**20, 'KiB': 1 / 1024, 'MiB': 1, 'GiB': 1024}
    return float(match[1]) * scale[match[2]]


def summarize(rows, resources, reviewed, split=None):
    table = []
    for row in rows:
        config, terminal = row['configuration'], row['terminal']
        phases = row['phases']
        phase_names = ('search', 'explore') if row['method'] == 'C' else ('evaluate',)
        checks = [sum(phase['result'].get('completed_checks', 0) for phase in phases
                      if phase['revision'] == revision and phase['phase'] in phase_names)
                  for revision in ('buggy', 'fixed')]
        statuses = {phase['result']['status'] for phase in phases}
        statuses.update(case.get('status') for phase in phases
                        for case in phase['result'].get('case_results', []))
        arguments = (False if 'ARGUMENT_INCOMPATIBLE' in statuses else True if all(checks) else None)
        compatible = all(checks) and not statuses & {'ARGUMENT_INCOMPATIBLE', 'ARTIFACT_CONTRACT'}
        codex = config.get('provider') == 'Codex'
        before = terminal.get('prompt_eval_count')
        output = terminal.get('eval_count')
        remaining = row['remaining_seconds']
        headroom = config['num_ctx'] - before - config['num_predict'] if isinstance(before, int) else None
        runtime = row.get('runtime') or {}
        request = next((event for event in row['provider_events'] if event['type'] == 'request'), None)
        gpu_enabled = bool(runtime.get('size_vram'))
        note = reviewed.get(row['id'], {})
        artifact_review = note.get('substantive')
        if codex:
            done_reason = 'stop' if any(event['type'] == 'completed' for event in row['provider_events']) else None
            runtime_admitted = done_reason == 'stop' and row['error'] is None
        else:
            done_reason = terminal.get('done_reason')
            runtime_admitted = (done_reason == 'stop' and gpu_enabled
                                and headroom is not None and headroom >= 0)
        executable = bool(runtime_admitted and row['schema_valid'] and row['contract_valid']
                          and compatible and remaining > 0)
        table.append({'id': row['id'], 'fixture': row['fixture'], 'method': row['method'],
                      'requirements': row['requirements'], 'terminal': done_reason,
                      'schema': row['schema_valid'], 'contract': row['contract_valid'],
                      'arguments': arguments, 'checks': checks, 'oracle': artifact_review,
                      'oracle_review': note.get('reason'),
                      'eligible': (executable and artifact_review is True
                                   and note.get('strategy_contract') is not False), 'candidate': executable,
                      'strategy_contract_review': note.get('strategy_contract'),
                      'generation': row['generation_seconds'], 'remaining': remaining,
                      'input_tokens': before, 'output_tokens': output, 'full_output_headroom': headroom,
                      'cached_input_tokens': terminal.get('prompt_eval_cached_count'),
                      'request_bytes': len(json.dumps(request['payload'] if codex else request['body']).encode()) if request else None,
                      'source_bytes': row['source_bytes'], 'requirements_bytes': row['requirements_bytes'],
                      'response_bytes': row['response_bytes'], 'artifact_bytes': row['artifact_bytes'],
                      'offload_mib': runtime['size_vram'] / 2**20 if gpu_enabled else None,
                      'reason': row['error'] or next((e.get('reason') for e in row['events']
                                                     if e['stage'] == 'completed'), None)})
    metrics = [item['generation'] for item in table]
    accepted = [item for item in table if item['eligible']]
    methods = {method: sum(item['method'] == method for item in accepted) for method in ('A', 'C')}
    multi_case = any(item['method'] == 'A' and min(item['checks']) >= 2 for item in accepted)
    if split == 'control':
        covered = {(item['fixture'], item['method']) for item in accepted}
        admitted = len(table) == 8 and min(methods.values()) >= 3 and len(covered) == 4 and multi_case
    elif split == 'tuning':
        admitted = len(table) == 4 and len(accepted) >= 3 and min(methods.values()) >= 1 and multi_case
    else:
        admitted = None
    return {'rows': table, 'counts': {'runs': len(table), 'stop': sum(x['terminal'] == 'stop' for x in table),
                                    'output_truncated': sum(x['terminal'] == 'length' for x in table),
                                    **{field: sum(x[field] is True for x in table)
                                       for field in ('schema', 'contract', 'arguments', 'oracle', 'eligible', 'candidate')}},
            'median_generation_seconds': statistics.median(metrics) if metrics else None,
            'admission': admitted, 'eligible_by_method': methods, 'a_multiple_cases': multi_case,
            'resources': {
                'sample_count': len(resources),
                'gpu_percent_peak': peak(int(gpu[4]) for sample in resources
                                         for gpu in sample['gpu'] if isinstance(gpu, list) and gpu[4].isdigit()),
                'vram_used_mib_peak': peak(int(gpu[2]) for sample in resources
                                          for gpu in sample['gpu'] if isinstance(gpu, list) and gpu[2].isdigit()),
                'host_cpu_percent_peak': peak(sample['host']['cpu_percent'] for sample in resources
                                              if sample['host']['cpu_percent'] is not None),
                'host_ram_used_gib_peak': peak(sample['host']['ram_used_bytes'] / 2**30 for sample in resources),
                'ollama_cpu_percent_peak': peak(float(sample['ollama']['CPUPerc'].rstrip('%'))
                                                for sample in resources if 'CPUPerc' in sample['ollama']),
                'ollama_ram_mib_peak': peak(value for sample in resources
                                            if (value := memory_mib(sample['ollama'].get('MemUsage'))) is not None),
            }}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('records', type=Path)
    parser.add_argument('--review', type=Path)
    args = parser.parse_args()
    resources = args.records.with_name(args.records.stem + '-resources.jsonl')
    review = json.loads(args.review.read_text(encoding='utf-8')) if args.review else {}
    summary = summarize(json_lines(args.records), json_lines(resources) if resources.exists() else [], review, args.records.stem.split('-')[0])
    print(json.dumps(summary, indent=2))
