"""Re-execute one accepted local artifact via the historical isolated Worker."""
import argparse
import json
import math
from hashlib import sha256
from pathlib import Path
from shutil import copyfileobj

from app import admission_fixtures, protocol_v2, web
from app.ollama_technical import COMPACT_PROMPT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if Path('/run/secrets/benchmark_codex_gateway').exists():
        raise SystemExit('Use the isolated Runner network without Gateway credentials')
    expected = dict(line.split()[::-1] for line in
                    (args.request / 'SHA256SUMS').read_text(encoding='ascii').splitlines())

    def verified(name):
        data = (args.request / name).read_bytes()
        if sha256(data).hexdigest() != expected[name]:
            raise ValueError(f'Checksum mismatch: {name}')
        return data

    summary = json.loads(verified('summary.json'))
    code = verified('checks.py').decode('utf-8')
    manifest = protocol_v2.read_artifact(code)
    fixture = summary['fixture']
    if fixture not in ('intervals', 'reservations'):
        raise ValueError('Only technical fixtures are supported')
    method, requirements = summary['method'], summary['requirements']
    context = admission_fixtures.context(fixture, requirements)
    duration = summary['G']
    if (summary['profile'] != 'ollama-technical-4' or summary['status'] != 'artifact_accepted'
            or summary['T'] != 120 or not math.isfinite(duration) or not 0 < duration < 120
            or summary['protocol'] != protocol_v2.ACCUMULATED_PROTOCOL
            or summary['prompt'] not in (protocol_v2.ACCUMULATED_PROMPT, COMPACT_PROMPT)
            or summary['execution'] != protocol_v2.ACCUMULATED_EXECUTION
            or manifest['version'] != protocol_v2.ACCUMULATED_ARTIFACT
            or manifest['target'] != context['interface'] or manifest['method'] != method):
        raise ValueError('Expected accepted generation-4 evidence for this technical cell')
    args.output.mkdir()
    # Validate the frozen admission settings, then attach local provenance to
    # this offline execution. The public admission API remains unchanged.
    template = web.RunSettings(provider='Codex', defect=fixture, generation_profile='technical',
                               methods=[method], requirements=[requirements],
                               master_seed=admission_fixtures.SEEDS['technical'])
    settings = template.model_copy(update={'provider': 'Ollama', 'provenance': {
        'configuration_id': summary['profile'], 'model': summary['model'], 'digest': summary['digest'],
        'runtime': summary['server'], 'parameters': summary['options'],
        'protocol_version': summary['protocol'], 'prompt_version': summary['prompt'],
        'artifact_version': summary['artifact'], 'classification_version': summary['execution'],
    }})
    session_id, [run_id] = web.run_queue.enqueue(web.DATABASE, settings.model_dump())
    claimed, configuration = web.run_queue.claim(web.DATABASE)
    if claimed != run_id:
        raise RuntimeError('Expected a fresh isolated database')
    settings = settings.model_copy(update={'seeds': configuration['seeds']})
    web.run_fixture(run_id, settings, archived_artifact=(code, duration))
    web.run_queue.finish(web.DATABASE, run_id)
    with web.report_snapshot(session_id, compact=True) as (_, report, _db):
        [result] = report['runs']
        if report['scientific_groups'] or result['execution_budget']['llm_requests'] != 0:
            raise RuntimeError('Expected offline technical execution')
        (args.output / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    with web.export_session(session_id).file as source, (args.output / 'execution.zip').open('xb') as destination:
        copyfileobj(source, destination)
    print(json.dumps({key: result[key] for key in ('status', 'metrics', 'execution_budget', 'execution_counters')}))


if __name__ == '__main__':
    main()
