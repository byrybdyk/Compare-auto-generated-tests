"""Lossless call values carried as JSON. Compatible with Python 3.7."""

import math


def _scalar(value):
    return type(value) in (str, bool, int, type(None)) or (
        type(value) is float and math.isfinite(value))


def _encode(value):
    if _scalar(value):
        return value
    if type(value) is list:
        return [_encode(item) for item in value]
    if type(value) is tuple:
        return {'$tuple': [_encode(item) for item in value]}
    if type(value) is dict:
        return {'$dict': [[_encode(key), _encode(item)] for key, item in value.items()]}
    raise ValueError('Unsupported argument value: ' + type(value).__name__)


def _decode(value):
    if _scalar(value):
        return value
    if type(value) is list:
        return [_decode(item) for item in value]
    if type(value) is dict and set(value) == {'$tuple'} and type(value['$tuple']) is list:
        return tuple(_decode(item) for item in value['$tuple'])
    if type(value) is dict and set(value) == {'$dict'} and type(value['$dict']) is list:
        result = {}
        for pair in value['$dict']:
            if type(pair) is not list or len(pair) != 2:
                raise ValueError('Expected encoded dictionary key/value pair')
            key = _decode(pair[0])
            try:
                if key in result:
                    raise ValueError('Duplicate dictionary key')
                result[key] = _decode(pair[1])
            except TypeError as error:
                raise ValueError('Unsupported unhashable dictionary key') from error
        return result
    raise ValueError('Invalid encoded argument value')


def _convert(call, convert, containers):
    if (type(call) is not dict or set(call) != {'args', 'kwargs'}
            or type(call['args']) not in containers or type(call['kwargs']) is not dict
            or any(type(key) is not str for key in call['kwargs'])):
        raise ValueError('Expected positional args and string-keyed kwargs')
    try:
        return {'args': [convert(arg) for arg in call['args']],
                'kwargs': {key: convert(arg) for key, arg in call['kwargs'].items()}}
    except RecursionError as error:
        raise ValueError('Cyclic or excessively nested argument value') from error


def encode_call(call):
    return _convert(call, _encode, (list, tuple))


def decode_call(call):
    return _convert(call, _decode, (list,))
