def score(value, *, bonus=0):
    return value * 2


def parse_count(text, allow_negative=False):
    number = int(text)
    if number < 0:
        raise ValueError('negative count')
    return number
