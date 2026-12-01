def window_total(readings, window, *, factor=1):
    """Total selected measurements."""
    if not isinstance(readings, list) or type(window) is not tuple or len(window) != 2:
        raise ValueError('invalid readings or window')
    start, stop = window
    if type(start) is not int or type(stop) is not int or start < 0 or stop < start:
        raise ValueError('invalid boundaries')
    if type(factor) is not int or any(type(value) is not int for value in readings):
        raise ValueError('expected integers')
    return factor * sum(readings[start:stop + 1])
