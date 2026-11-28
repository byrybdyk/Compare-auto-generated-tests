"""Compare retained identical synthetic fixtures; no generated source execution."""
import json
from pathlib import Path

root = Path('/tmp/container-evidence')
baseline = [json.loads(line) for line in (root/'windows.jsonl').read_text().splitlines()]
baseline = [row for row in baseline if row['model'] == 'qwen2.5-coder:3b']
groups = {'Windows #17': baseline}
for profile in ['initial', 'cached']:
    groups['Docker '+profile] = [json.loads(line) for line in (root/profile/'results.jsonl').read_text().splitlines()]
reference = {(row['method'], row['index'], row['cancel']): row for row in baseline}
for name, rows in groups.items():
    for row in rows:
        original = reference[(row['method'], row['index'], row['cancel'])]
        assert row['input_sha256'] == original['input_sha256'] and row['options'] == original['options']

def span(values):
    return f'{min(values):.2f}–{max(values):.2f}' if values else 'N/A'
lines = ['# Synthetic Windows/Docker comparison', '',
    'All prompt SHA-256 and generation options match the frozen Windows fixtures.', '',
    '| Runtime | Method | Mode | n | TTFT s | Total s | Schema | Prompt tok/s | Output tok/s |',
    '|---|---|---|---:|---|---|---|---|---|']
for name, rows in groups.items():
    for method in ['A', 'C']:
        for mode in ['cold', 'warm']:
            selected = [row for row in rows if row['method']==method and not row['cancel'] and (row['index']==0)==(mode=='cold')]
            prompt, output = [], []
            for row in selected:
                terminal = row.get('terminal') or {}
                if terminal.get('prompt_eval_duration'):
                    prompt.append((terminal['prompt_eval_count']-terminal.get('prompt_eval_cached_count',0))*1e9/terminal['prompt_eval_duration'])
                if terminal.get('eval_duration'):
                    output.append(terminal['eval_count']*1e9/terminal['eval_duration'])
            lines.append(f"| {name} | {method} | {mode} | {len(selected)} | {span([r['ttft'] for r in selected if 'ttft' in r])} | {span([r['seconds'] for r in selected])} | {sum(bool(r.get('schema_valid')) for r in selected)}/{len(selected)} | {span(prompt)} | {span(output)} |")
resources = {}
for profile in ['initial', 'cached']:
    samples = [json.loads(line) for line in (root/(profile+'-monitor.jsonl')).read_text(encoding='utf-8-sig').splitlines()]
    gpu = [[float(value.strip()) for value in sample['gpu'].split(',')] for sample in samples]
    stats = [json.loads(sample['stats']) for sample in samples]
    def gib(value):
        # Docker reports human units; retain raw samples and interpret GiB/MiB.
        text = value.split('/')[0].strip()
        if text.endswith('GiB'): return float(text[:-3])
        if text.endswith('MiB'): return float(text[:-3])/1024
        if text.endswith('KiB'): return float(text[:-3])/1024**2
        return float(text.rstrip('B'))/1024**3
    resources[profile] = {'samples':len(samples), 'peak_host_vram_mib':max(row[0] for row in gpu),
        'peak_gpu_percent':max(row[2] for row in gpu),
        'peak_container_cpu_percent_of_one_core':max(float(row['CPUPerc'].rstrip('%')) for row in stats),
        'peak_container_memory_gib':max(gib(row['MemUsage']) for row in stats),
        'minimum_host_free_ram_kib':min(sample['free_ram_kib'] for sample in samples)}
    lines += ['', f'{profile} sampled resources: `{json.dumps(resources[profile])}`.']
lines += ['', 'Cold means unloaded model, not cleared OS file cache. Docker cached has persistent CUDA JIT cache prepared on E:.',
    'The first empty-CUDA-cache A request hit T=120 with incomplete output; it remains included above.',
    'Subsequent one-time synthetic CUDA setup took 129.277 s outside experimental runs. T remains120 for every measured request.',
    'Docker CPU is percent of one logical core; container RAM accounting differs from Windows process working sets.',
    'Host RAM/background GPU usage differed from the historical Windows measurement; this is descriptive engineering evidence, not causal attribution.',
    'Compare output token rates, not wall time alone: response lengths vary. No D/F or BugsInPy inputs were used.', '']
(root/'comparison.md').write_text('\n'.join(lines),encoding='utf-8')
(root/'comparison-resources.json').write_text(json.dumps(resources,indent=2))
print('\n'.join(lines))
