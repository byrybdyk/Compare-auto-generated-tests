def choose_label(entries, *, fallback=None):
    """Resolve the preferred label in entry order."""
    if not isinstance(entries, list) or (fallback is not None and type(fallback) is not str):
        raise ValueError('invalid arguments')
    for pair in entries:
        if type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str or type(pair[1]) is not int:
            raise ValueError('invalid entry')
    if not entries:
        return fallback
    best_label, best_weight = entries[0]
    for label, weight in entries[1:]:
        if weight >= best_weight:
            best_label, best_weight = label, weight
    return best_label
