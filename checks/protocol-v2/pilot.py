"""Independent fixtures for contract acceptance and pre-registration of sampling."""
import argparse
import inspect
import json
from hashlib import sha256
from urllib.request import Request, urlopen

import buggy
from app.ollama_provider import OllamaProvider
from app.llm_provider import GenerationFailure
from app.protocol_v2 import Target, VERSION, build_artifact
from app.seed_plan import materialize
from app.run_queue import plan_runs
from app.versioned_run import run_versioned


FIXTURES = [
    (buggy.score, 'Return twice the integer value plus the integer keyword-only bonus, defaulting to zero.'),
    (buggy.parse_count, 'Parse a decimal integer string. Raise ValueError for invalid text, or for a negative '
                        'integer unless allow_negative is True. Return the parsed integer otherwise.'),
]


def target_for(function):
    return Target('synthetic_fixture', function.__name__, str(inspect.signature(function)))


def executor(revision, code, digest, budget, phase, candidate, seeds):
    stream = phase in ('search', 'explore')
    job = {'run_id': digest[:32], 'defect': 'synthetic-protocol', 'revision': revision,
           'environment': 'python-3.7', 'artifact_sha256': digest, 'code': code,
           'budget': budget, 'phase': phase, 'protocol': VERSION, 'selection': candidate,
           'hypothesis_seed': seeds['hypothesis_search' if revision == 'buggy' else 'hypothesis_explore']}
    request = Request('http://runner:8000/jobs' + ('/search' if stream else ''),
                      data=json.dumps(job).encode(), headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=budget + 20) as response:
        if not stream:
            return json.load(response)
        candidates = []
        for line in response:
            event = json.loads(line)
            if 'result' in event:
                return {**event['result'], 'candidates': candidates}
            candidates.append(event['arguments'])
    raise RuntimeError('No terminal Runner result')


def case(identifier, oracle, args, kwargs=None, preconditions=None):
    return {'id': identifier, 'oracle': oracle, 'args': args, 'kwargs': kwargs or {},
            'preconditions': preconditions or []}


def controlled():
    seeds = {'hypothesis_search': 123, 'hypothesis_explore': 124}
    target = target_for(buggy.score)
    a = {'checks': [case('bonus', 'bonus_check', [2], {'bonus': 3}), case('plain', 'plain_check', [2])],
         'source': 'from synthetic_fixture import score\n'
                   'def bonus_check(value, *, bonus): return score(value, bonus=bonus) == value * 2 + bonus\n'
                   'def plain_check(value): return score(value) == value * 2\n'}
    c = {'checks': [{'id': 'property', 'preconditions': [], 'oracle': 'check', 'strategy': 'strategy'}],
         'source': 'from synthetic_fixture import score\n'
                   'from hypothesis import strategies as st\n'
                   'def check(value, *, bonus): return score(value, bonus=bonus) == value * 2 + bonus\n'
                   'def strategy(): return st.just({"args": [2], "kwargs": {"bonus": 3}})\n'}
    for method, result in [('A', a), ('C', c)]:
        code = build_artifact(result, method, target)
        phases, events = [], []

        def execute(*args):
            output = executor(*args, seeds)
            phases.append((args, output))
            return output

        run_versioned(method, {}, 30, lambda *_: (code, 1), execute, events.append)
        assert events[-1]['metrics'] == {'D': 1, 'F': 0}, events[-1]
        assert len({args[2] for args, _ in phases}) == 1
        assert all(result['completed_checks'] > 0 for _, result in phases)
        if method == 'A':
            assert [r['completed_checks'] for args, r in phases if args[4] == 'evaluate'] == [2, 2]
        else:
            assert events[-1]['replays'][0]['input'] == {'args': [2], 'kwargs': {'bonus': 3}}
            assert events[-1]['exploration_completed']
        print(json.dumps({'controlled': method, 'metrics': events[-1]['metrics'],
                          'phases': [(args[4], r['counters']) for args, r in phases]}), flush=True)


def sampled(temperature):
    for function, requirements in FIXTURES:
        target = target_for(function)
        context = {'buggy_code': inspect.getsource(function), 'requirements': requirements,
                   'interface': vars(target)}
        runs = materialize(plan_runs(['Full'], 2, 120, ['A', 'C'])['runs'],
                           function.__name__, 71537, 'randomized')
        for run in runs:
            generator_events = []
            review_events = []
            phases = []
            method, seeds = run['method'], run['seeds']

            def execute(*args):
                result = executor(*args, seeds)
                phases.append({'revision': args[0], 'digest': args[2], 'budget': args[3],
                               'phase': args[4], 'selection': args[5], 'result': result})
                return result

            def generate(inputs, budget):
                return OllamaProvider().generate(inputs, budget, method, generator_events.append,
                                                seed=seeds['llm'], temperature=temperature)

            try:
                run_versioned(method, context, 120, generate, execute, review_events.append)
            except GenerationFailure as error:
                review_events.append({'stage': 'generation_failed', 'reason': error.code})
            print(json.dumps({'fixture': function.__name__, 'temperature': temperature, 'run': run,
                              'phases': phases, 'provider_events': generator_events, 'events': review_events}),
                  flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--temperature', type=float, choices=(0, 0.2, 0.5))
    args = parser.parse_args()
    if args.temperature is None:
        controlled()
    else:
        sampled(args.temperature)
