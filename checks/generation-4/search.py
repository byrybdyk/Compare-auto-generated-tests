"""Measure execution-4 search on synthetic strategies using the pinned image."""
import inspect
import json
import argparse
import math
import signal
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


class SearchDeadline(BaseException):
    pass


def stop_at_deadline(*_):
    raise SearchDeadline


def measure(chunks, include_filtered, deadline_seconds=None):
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
    sequence, statistics, first_run_seconds = defaultdict(list), {}, {}
    generated = defaultdict(int)
    statuses = defaultdict(lambda: defaultdict(int))
    first_properties = []

    def observe(kind, id, **event):
        if kind == 'example':
            generated[id] += 1
        if kind == 'result':
            statuses[id][event['status']] += 1
        if kind == 'result' and 'input' in event:
            sequence[id].append(event['input'])
        if kind == 'started':
            first_run_seconds.setdefault(id, perf_counter() - start)
        elif kind == 'property_finished':
            statistics[id] = event
        elif kind == 'property_started':
            first_properties.append(id)

    runner.emit = observe
    start = perf_counter()
    if deadline_seconds is not None:
        signal.signal(signal.SIGALRM, stop_at_deadline)
        signal.setitimer(signal.ITIMER_REAL, deadline_seconds)
    stopped = False
    try:
        runner.accumulated_search(checks, namespace, inspect.signature(target), target,
                                  {'seed': 17, 'phase': 'search'}, chunk_sizes=chunks)
    except SearchDeadline:
        stopped = True
    finally:
        if deadline_seconds is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
    elapsed = perf_counter() - start
    for name in strategies:
        row = statistics.setdefault(name, {'reason': 'DEADLINE' if name in first_properties else 'NOT_STARTED'})
        values = sequence[name]
        row.setdefault('examples', generated[name])
        row.setdefault('unique_inputs', len({json.dumps(value) for value in values}))
        repeats = len(values) - row['unique_inputs']
        row.update(repeats=repeats, repeat_fraction=repeats / len(values) if values else None,
                   observed_inputs=len(values),
                   first_run_seconds=first_run_seconds.get(name),
                   oracle_calls=statuses[name]['PASS'] + statuses[name]['FAIL'],
                   skipped_duplicates=0, repeat_failures=0, intentional_rechecks=0,
                   sequence_sha256=sha256(json.dumps(values).encode()).hexdigest(),
                   results=dict(statuses[name]))
    return dict(chunks=chunks, hypothesis=hypothesis.__version__, property_order=first_properties,
                deadline_seconds=deadline_seconds, deadline_triggered=stopped,
                seconds=elapsed, properties=statistics)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filtered', action='store_true', help='Include the expensive high-rejection strategy')
    parser.add_argument('--deadline-seconds', type=float, help='External shared deadline (Unix image only)')
    parser.add_argument('chunks', nargs='*', default=['32', '32', '128', '32,128,512,1024', '32,128,512,1024'])
    arguments = parser.parse_args()
    if arguments.deadline_seconds is not None and (
            not math.isfinite(arguments.deadline_seconds) or arguments.deadline_seconds <= 0):
        parser.error('Deadline must be positive and finite')
    for schedule in arguments.chunks:
        chunks = tuple(map(int, schedule.split(',')))
        if min(chunks) <= 0:
            parser.error('Chunk sizes must be positive')
        print(json.dumps(measure(chunks, arguments.filtered, arguments.deadline_seconds)), flush=True)
