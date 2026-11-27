"""Summarize captured pilot records without executing generated source."""
import ast
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
if (root / 'telemetry.jsonl').exists():
    samples = [json.loads(line.lstrip('\ufeff')) for line in (root / 'telemetry.jsonl').read_text().splitlines()]
    utilization = []
    for before, after in zip(samples, samples[1:]):
        previous = {p['pid']: p['cpu_seconds'] for p in before['processes']}
        elapsed = (after['time'] - before['time']) / 1000
        cpu = sum(max(0, p['cpu_seconds'] - previous[p['pid']])
                  for p in after['processes'] if p['pid'] in previous)
        utilization.append(cpu / elapsed / 16 * 100)
    print('Peak sampled process CPU (% of 16 logical CPUs):', round(max(utilization), 2))
rows = [json.loads(line) for line in (root / 'results.jsonl').read_text().splitlines()]
print('| Model | Method | Mode | n | TTFT s | Total s | Schema | Prompt tok/s | Output tok/s |')
print('|---|---|---|---:|---|---|---|---|---|')
for model in ['qwen2.5-coder:7b', 'qwen2.5-coder:3b']:
    for method in ['A', 'C']:
        for mode in ['cold', 'warm']:
            group = [r for r in rows if r['model'] == model and r['method'] == method
                     and not r['cancel'] and (r['index'] == 0) == (mode == 'cold')]
            def span(values):
                return f'{min(values):.2f}–{max(values):.2f}' if values else 'n/a'
            prompt_rates, output_rates = [], []
            for r in group:
                t = r.get('terminal') or {}
                if t.get('prompt_eval_duration'):
                    prompt_rates.append((t['prompt_eval_count'] - t.get('prompt_eval_cached_count', 0)) * 1e9 / t['prompt_eval_duration'])
                if t.get('eval_duration'):
                    output_rates.append(t['eval_count'] * 1e9 / t['eval_duration'])
            print(f"| {model} | {method} | {mode} | {len(group)} | "
                  f"{span([r['ttft'] for r in group if 'ttft' in r])} | "
                  f"{span([r['seconds'] for r in group])} | "
                  f"{sum(bool(r.get('schema_valid')) for r in group)}/{len(group)} | "
                  f"{span(prompt_rates)} | {span(output_rates)} |")
    cancels = [r for r in rows if r['model'] == model and r['cancel']]
    print(f"\n{model} cancellation recovery: {[round(r.get('slot_recovery_seconds', -1), 3) for r in cancels]}\n")

print('\nStatic artifact inspection (separate from schema/syntax admission):')
for r in rows:
    if r['cancel']:
        continue
    try:
        source = json.loads(r['response'])['answer']
        nodes = ast.parse(source).body
        functions = {n.name for n in nodes if isinstance(n, ast.FunctionDef)}
        check = any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'CHECK' for t in n.targets) for n in nodes)
        print(r['model'], r['method'], r['index'], 'CHECK', check, 'oracle', 'oracle' in functions, 'strategy', 'strategy' in functions)
    except (ValueError, SyntaxError, KeyError):
        print(r['model'], r['method'], r['index'], 'invalid')
