"""Save one Ollama technical generation, including partial responses on failure."""
import argparse
import json
import runpy
import threading
from hashlib import sha256
from pathlib import Path
from time import monotonic

from app.admission_fixtures import load
from app.llm_provider import GenerationFailure
from app.ollama_provider import OllamaConfiguration
from app.ollama_technical import OllamaTechnicalProvider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=('intervals', 'reservations'))
    parser.add_argument('method', choices=('A', 'C'))
    parser.add_argument('requirements', choices=('Full', 'Short'))
    parser.add_argument('model')
    parser.add_argument('digest')
    parser.add_argument('output', type=Path)
    parser.add_argument('--context', type=int, default=8192)
    parser.add_argument('--predict', type=int, default=6144)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--warm', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / 'generation-4-admission'
    fixture = load(args.fixture, root)
    context = {'buggy_code': fixture['buggy'], 'requirements': fixture[args.requirements.lower()],
               'interface': {field: fixture[field] for field in ('module', 'name', 'signature')}}
    configuration = OllamaConfiguration(args.model, args.digest, args.context, args.predict)
    provider = OllamaTechnicalProvider(configuration, warm=args.warm)
    output = args.output
    output.mkdir(parents=True)
    summary = {'profile': provider.profile, 'protocol': provider.protocol, 'prompt': provider.prompt_version,
               'artifact': provider.artifact_version, 'execution': provider.execution_version,
               'server': provider.version, 'model': args.model, 'digest': args.digest,
               'options': {'num_ctx': args.context, 'num_predict': args.predict, 'seed': args.seed,
                           'temperature': 0, 'think': False},
               'fixture': args.fixture, 'method': args.method, 'requirements': args.requirements,
               'warm': args.warm, 'T': 120}
    cancel = threading.Event()
    observe = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'ollama-config' / 'observe.py'))['observe']
    stopped = threading.Event()
    sampler = threading.Thread(target=observe, args=(stopped, output / 'resources.ndjson', 'ollama-g4-issue53'))
    sampler.start()
    with (output / 'response.ndjson').open('wb') as raw, (output / 'events.ndjson').open(
            'w', encoding='utf-8') as events:
        def publish(event):
            if event['type'] == 'response_line':
                raw.write(bytes.fromhex(event['hex']))
                raw.flush()
            elif event['type'] not in {'delta', 'completed'}:
                events.write(json.dumps(event) + '\n')
                events.flush()
                if event['type'] == 'response_terminal':
                    summary['terminal'] = event
            elif event['type'] == 'completed':
                summary['runtime'] = event['runtime']

        started = monotonic()
        try:
            artifact, generation = provider.generate(context, 120, args.method, publish, cancel, seed=args.seed)
            (output / 'checks.py').write_bytes(artifact.encode('utf-8'))
            summary.update(status='artifact_accepted', G=generation, execution_budget_per_revision=120 - generation)
        except GenerationFailure as exc:
            summary.update(status=str(exc), G=monotonic() - started)
        except KeyboardInterrupt:
            cancel.set()
            summary.update(status='CANCELLED', G=monotonic() - started)
        finally:
            stopped.set()
            sampler.join()
    (output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    with (output / 'SHA256SUMS').open('w', encoding='ascii') as manifest:
        for path in sorted(output.iterdir()):
            if path.name != 'SHA256SUMS':
                manifest.write(f'{sha256(path.read_bytes()).hexdigest()}  {path.name}\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
