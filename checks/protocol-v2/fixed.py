def score(value, *, bonus=0):
    return value * 2 + bonus


def parse_count(text, allow_negative=False):
    number = int(text)
    if number < 0 and not allow_negative:
        raise ValueError('negative count')
    return number
