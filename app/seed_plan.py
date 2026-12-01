"""Reproducible, independently scoped seeds for a precomputed run plan."""
import random

from app.protocol_v2 import content_hash

VERSION = 'sha256-plan-1'


def _seed(master, defect, scope, index):
    return int(content_hash([VERSION, master, defect, scope, index])[:8], 16) & 0x7fff_ffff


def materialize(runs, defect, master, order):
    queue_seed = _seed(master, defect, 'queue', 0)
    sequences = {}
    used = {queue_seed}
    for repeat in sorted({run['repeat'] for run in runs}):
        seeds = {'queue': queue_seed}
        for scope in ('llm', 'hypothesis_search', 'hypothesis_explore'):
            value = _seed(master, defect, scope, repeat)
            while value in used:
                value = (value + 1) & 0x7fff_ffff
            seeds[scope] = value
            used.add(value)
        sequences[repeat] = seeds
    orderable = [{**run, 'planned_position': run['number'], 'seeds': sequences[run['repeat']]} for run in runs]
    if order == 'randomized':
        random.Random(queue_seed).shuffle(orderable)
    return [{**item, 'number': number} for number, item in enumerate(orderable, 1)]
