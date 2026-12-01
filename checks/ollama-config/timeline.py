"""Summarize availability windows with precedence and bounded output."""


def _minute(value):
    if type(value) is int:
        result = value
    elif isinstance(value, str):
        parts = value.split(':')
        if len(parts) != 2 or not all(len(part) == 2 and part.isdigit() for part in parts):
            raise ValueError('expected HH:MM')
        hour, minute = map(int, parts)
        if minute > 59:
            raise ValueError('invalid minute')
        result = hour * 60 + minute
    else:
        raise ValueError('invalid minute type')
    if not 0 <= result <= 1440:
        raise ValueError('minute outside day')
    return result


def _interval(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError('invalid interval')
    begin, end = map(_minute, value)
    if begin >= end:
        raise ValueError('interval must increase')
    return begin, end


def _rule(value):
    if not isinstance(value, dict) or 'window' not in value:
        raise ValueError('invalid rule')
    begin, end = _interval(value['window'])
    label = value.get('status', 'open')
    priority = value.get('priority', 0)
    if label not in ('open', 'busy', 'closed') or type(priority) is not int:
        raise ValueError('invalid priority or status')
    return begin, end, label, priority


def _best(active, default):
    if not active:
        return default
    return max(active, key=lambda rule: (rule[3], -rule[4]))[2]


def _segments(boundaries, rules, default):
    output = []
    for left, right in zip(boundaries, boundaries[1:]):
        active = [rule for rule in rules if rule[0] <= left and right <= rule[1]]
        status = _best(active, default)
        if output and output[-1]['status'] == status:
            output[-1]['end'] = right
        else:
            output.append({'start': left, 'end': right, 'status': status})
    return output


def summarize(rules, window, *, default='open', include_closed=True):
    if not isinstance(rules, list) or default not in ('open', 'busy', 'closed'):
        raise ValueError('invalid input')
    if type(include_closed) is not bool:
        raise ValueError('invalid include_closed')
    begin, end = _interval(window)
    clipped = []
    boundaries = {begin, end}
    for index, value in enumerate(rules):
        left, right, status, priority = _rule(value)
        left = max(begin, left)
        right = min(end, right)
        if left < right:
            boundaries.update((left, right))
            clipped.append((left, right, status, priority, index))
    segments = _segments(sorted(boundaries), clipped, default)
    if not include_closed:
        segments = [part for part in segments if part['status'] != 'closed']
    minutes = {'open': 0, 'busy': 0, 'closed': 0}
    for part in segments:
        minutes[part['status']] += part['end'] - part['start']
    return {'segments': segments, 'minutes': minutes}
