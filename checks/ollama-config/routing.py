"""Resolve symbolic routing rules against named destinations and constraints."""


def _key(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('invalid name')
    return value.strip().casefold()


def _validate_table(table):
    if not isinstance(table, dict):
        raise ValueError('table must be a mapping')
    normalized = {}
    for raw, value in table.items():
        key = _key(raw)
        if key in normalized or not isinstance(value, list):
            raise ValueError('duplicate label or invalid destinations')
        normalized[key] = [_destination(item) for item in value]
    return normalized


def _destination(item):
    if not isinstance(item, dict):
        raise ValueError('destination must be a mapping')
    target = _key(item.get('to'))
    cost = item.get('cost', 1)
    flags = item.get('flags', [])
    if type(cost) is not int or cost < 0:
        raise ValueError('invalid cost')
    if not isinstance(flags, list):
        raise ValueError('invalid flags')
    return target, cost, {_key(flag) for flag in flags}


def _flags(values):
    if not isinstance(values, list):
        raise ValueError('required flags must be a list')
    return {_key(value) for value in values}


def _search(table, source, destination, required, max_hops):
    pending = [(0, (source,))]
    best = None
    while pending:
        cost, route = pending.pop()
        if route[-1] == destination:
            candidate = (cost, len(route), route)
            if best is None or (candidate[1], candidate[0], candidate[2]) < (best[1], best[0], best[2]):
                best = candidate
            continue
        if len(route) - 1 >= max_hops:
            continue
        for target, edge_cost, flags in table.get(route[-1], []):
            if target not in route and required <= flags:
                pending.append((cost + edge_cost, route + (target,)))
    if best is None:
        return None
    return {'cost': best[0], 'path': list(best[2])}


def find_route(table, source, destination, required=None, *, max_hops=4):
    if type(max_hops) is not int or not 0 <= max_hops <= 8:
        raise ValueError('invalid hop limit')
    graph = _validate_table(table)
    source, destination = _key(source), _key(destination)
    required = _flags([] if required is None else required)
    return _search(graph, source, destination, required, max_hops)
