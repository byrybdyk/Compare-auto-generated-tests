"""Measure execution-4 search on synthetic strategies using the pinned image."""
import inspect
import json
import argparse
from collections import defaultdict
from hashlib import sha256
from time import perf_counter

import hypothesis
from hypothesis import strategies as st

from app.argument_wire import decode_call, encode_call
from runner import evaluator_v2 as runner


def target(value):
    return value


def call(strategy):
    return strategy.map(lambda value: {'args': [value], 'kwargs': {}})


def measure(chunk, include_filtered):
    runner.PROPERTY_CHUNK = chunk
    runner.encode_call, runner.decode_call = encode_call, decode_call
    strategies = {
        'wide': call(st.integers()),
        'small': call(st.integers(0, 100)),
        'finite': call(st.sampled_from([1, 2, 4])),
        'singleton': call(st.just(7)),
        'predicate': call(st.integers(0, 1000)),
    }
    if include_filtered:
        strategies['filtered'] = call(st.integers(0, 10000).filter(lambda value: value % 1000 == 0))
    namespace = {name: lambda strategy=strategy: strategy for name, strategy in strategies.items()}
    namespace.update(accept=lambda value: True, rare=lambda value: value == 500)
    checks = [{'id': name, 'strategy': name, 'oracle': 'accept',
               'preconditions': ['rare'] if name == 'predicate' else []} for name in strategies]
    sequence, statistics, first_inputs = defaultdict(list), {}, defaultdict(list)
    statuses = defaultdict(lambda: defaultdict(int))
    first_properties = []

    def observe(kind, id, **event):
        if kind == 'result':
            statuses[id][event['status']] += 1
        if kind == 'result' and 'input' in event:
            sequence[id].append(event['input'])
            if len(sequence[id]) % chunk == 1:
                first_inputs[id].append(event['input'])
        elif kind == 'property_finished':
            statistics[id] = event
        elif kind == 'property_started':
            first_properties.append(id)

    runner.emit = observe
    start = perf_counter()
    runner.accumulated_search(checks, namespace, inspect.signature(target), target,
                              {'seed': 17, 'phase': 'search'})
    elapsed = perf_counter() - start
    for name, row in statistics.items():
        values = sequence[name]
        initial = first_inputs[name]
        row.update(repeats=len(values) - row['unique_inputs'], turns_captured=len(initial),
                   zero_initial=sum(value == {'args': [0], 'kwargs': {}} for value in initial),
                   sequence_sha256=sha256(json.dumps(values).encode()).hexdigest(),
                   results=dict(statuses[name]))
    return dict(chunk=chunk, hypothesis=hypothesis.__version__, property_order=first_properties,
                seconds=elapsed, properties=statistics)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filtered', action='store_true', help='Include the expensive high-rejection strategy')
    parser.add_argument('chunks', type=int, nargs='*', default=[32, 32, 128, 10000])
    arguments = parser.parse_args()
    for size in arguments.chunks:
        print(json.dumps(measure(size, arguments.filtered)), flush=True)
