"""Technical input for exercising the generation-4 pipeline without a provider."""
from app.protocol_v2 import (ACCUMULATED_ARTIFACT, ACCUMULATED_EXECUTION, ACCUMULATED_PROMPT,
                             ACCUMULATED_PROTOCOL, Target, build_artifact)
from app.pilot_targets import TARGETS

TARGET = Target('measurements', 'window_total', '(readings, window, *, factor=1)')
REQUIREMENTS = 'Sum the requested half-open window [start, stop) and multiply by the integer factor.'
PROVENANCE = {
    'provider': 'Mock', 'profile': 'technical', 'protocol_version': ACCUMULATED_PROTOCOL,
    'prompt_version': ACCUMULATED_PROMPT, 'artifact_schema_version': ACCUMULATED_ARTIFACT,
    'classification_version': ACCUMULATED_EXECUTION,
}


def artifact(method):
    source = 'from measurements import window_total\n'
    if method == 'A':
        checks = []
        for value in range(1, 101):
            name = f'check_{value}'
            source += f'def {name}(readings, window): return window_total(readings, window) == {value}\n'
            checks.append(dict(id=name, oracle=name, preconditions=[],
                               args=[[value, 0], {'$tuple': [0, 1]}], kwargs={}))
    else:
        source += '''
from hypothesis import strategies as st

def empty_inputs():
    return st.sampled_from([1, 2, 4]).map(lambda n: {"args": [[n], (0, 0)], "kwargs": {}})

def empty(readings, window):
    return window_total(readings, window) == 0

def zero_factor_inputs():
    return st.integers().map(lambda n: {"args": [[n], (0, 1)], "kwargs": {"factor": 0}})

def zero_factor(readings, window, *, factor):
    return window_total(readings, window, factor=factor) == 0
'''
        checks = [dict(id=name, oracle=name, strategy=name + '_inputs', preconditions=[])
                  for name in ('empty', 'zero_factor')]
    return build_artifact({'source': source, 'checks': checks}, method, TARGET,
                          artifact_version=ACCUMULATED_ARTIFACT)


def pilot_artifact(method):
    source = '''from youtube_dl.utils import match_str

def boolean_field(filter_str, fields):
    return match_str(filter_str, fields) is fields['enabled']
'''
    check = dict(id='boolean_field', oracle='boolean_field', preconditions=[])
    if method == 'A':
        checks = [dict(check, args=['enabled', {'$dict': [['enabled', False]]}], kwargs={})]
    else:
        source += '''
from hypothesis import strategies as st

def inputs():
    return st.tuples(st.booleans(), st.integers(0, 7)).map(
        lambda pair: {'args': ['enabled', {'enabled': pair[0], 'extra': pair[1]}], 'kwargs': {}})
'''
        checks = [dict(check, strategy='inputs')]
    return build_artifact({'source': source, 'checks': checks}, method, Target(**TARGETS['youtube-dl-1']),
                          artifact_version=ACCUMULATED_ARTIFACT)
