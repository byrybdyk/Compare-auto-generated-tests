"""Summarize saved admission observations without executing model code."""
import json
import sys
from collections import Counter
from pathlib import Path

from app.protocol_v2 import canonical, read_artifact


def describe(row):
    events = row['events']
    saved = next((event for event in events if event['stage'] == 'artifact_saved'), {})
    checks = read_artifact(saved['code'])['checks'] if saved else []
    phase_rows = []
    for phase in row['phases']:
        name, revision, result = phase['phase'], phase['revision'], phase['result']
        if name not in {'evaluate', 'search', 'explore'}:
            continue
        observations = [event['result'] for event in events if event['stage'] == 'check_result'
                        and event['phase'] == name and event['revision'] == revision]
        completed = [item for item in observations if item['status'] in {'PASS', 'FAIL'}]
        failures = [index for index, item in enumerate(completed) if item['status'] == 'FAIL']
        phase_rows.append({
            'revision': revision, 'phase': name, 'status': result['status'],
            'stop_reason': result.get('stop_reason'), 'seconds': result.get('duration'),
            'examples': result.get('counters', {}).get('examples'),
            'completed': len(completed),
            'unique_inputs': len({canonical(item['input']) for item in observations if 'input' in item}),
            'unique_executed_inputs_by_check': {
                name: len({canonical(item['input']) for item in completed if item['id'] == name})
                for name in sorted({item['id'] for item in completed})
            },
            'results_after_first_fail': len(completed) - failures[0] - 1 if failures else None,
            'observations': dict(Counter(item['status'] for item in observations)),
            'details': dict(Counter(item['detail'] for item in observations if 'detail' in item)),
            'properties': result.get('properties', {}),
        })
    return {
        'pair': row['defect'], 'method': row['method'], 'requirements': row['requirements'],
        'metrics': row['metrics'], 'reason': row['reason'], 'budget': row['execution_budget'],
        'observation_delivery_incomplete': row['observation_delivery_incomplete'],
        'manifest_checks': len(checks), 'artifact_sha256': saved.get('artifact_sha256'),
        'phases': phase_rows,
        'findings': [event for event in events if event['stage'] in {'counterexample', 'exploration_finding', 'finding'}],
        'rechecks_and_replays': [
            {'revision': item['revision'], 'phase': item['phase'], 'status': item['result']['status'],
             'seconds': item['result'].get('duration'), 'input': item.get('selection')}
            for item in row['phases'] if item['phase'] in {'recheck', 'replay', 'explore_recheck'}
        ],
    }


if __name__ == '__main__':
    rows = []
    for path in sys.argv[1:]:
        report = json.loads(Path(path).read_text(encoding='utf-8'))
        rows.extend(describe(row) for row in report['runs'])
    print(json.dumps(rows, indent=2))
