"""Summarize actual acceptance artifacts; never execute generated tests."""
import json
from collections import Counter, defaultdict
from pathlib import Path

root = Path('/tmp/acceptance')
lines = ['# Actual local Ollama UI results', '',
         '| Session | Method | Requirements | Runs | Validated | Reached pair | G min–max s | D outcomes | F outcomes |',
         '|---|---|---|---:|---:|---:|---|---|---|']
summary = {}
identifiers = set()
for profile in ['default', 'repeats']:
    data = json.loads((root / 'ollama' / (profile + '.json')).read_text())
    records = {record['id']: record['events'] for record in data['records']}
    groups = defaultdict(list)
    for run in data['report']['runs']:
        events = records[run['id']]
        sessions = [event['session_id'] for event in events if event['stage'] == 'generation_session']
        assert len(sessions) == 1 and sessions[0] not in identifiers
        identifiers.add(sessions[0])
        terminal = events[-1]
        groups[(run['method'], run['requirements'])].append({
            'id': run['id'], 'metrics': run['metrics'], 'G': run['generation_seconds'],
            'validated': any(event['stage'] == 'check' for event in events),
            'pair': bool(terminal.get('buggy') and (terminal.get('fixed') or terminal.get('exploration'))),
            'reason': terminal.get('reason'), 'buggy': terminal.get('buggy', {}).get('status'),
            'fixed': terminal.get('fixed', terminal.get('exploration', {})).get('status')})
    summary[profile] = {'session_id': data['session']['id'], 'groups': []}
    for (method, requirements), rows in groups.items():
        known_g = [row['G'] for row in rows if row['G'] is not None]
        d = dict(Counter(str(row['metrics']['D']) for row in rows))
        f = dict(Counter(str(row['metrics']['F']) for row in rows))
        g_range = f'{min(known_g):.3f}–{max(known_g):.3f}' if known_g else 'N/A'
        lines.append(f"| {profile} | {method} | {requirements} | {len(rows)} | {sum(row['validated'] for row in rows)} | {sum(row['pair'] for row in rows)} | {g_range} | {d} | {f} |")
        summary[profile]['groups'].append({'method': method, 'requirements': requirements, 'rows': rows})
lines += ['', f'{len(identifiers)} distinct generation sessions. T=120, one attempt each; locked model/digest/options.',
          'Generation failures and runtime incompatibilities are retained. No target-defect success criterion.',
          'This is local acceptance, not second-machine evidence or a scientific comparison of the two models.', '']
(root / 'ollama-summary.md').write_text('\n'.join(lines), encoding='utf-8')
(root / 'ollama-summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
print('\n'.join(lines))
