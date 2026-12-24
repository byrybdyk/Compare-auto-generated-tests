"""Opt-in execution order for offline generation-4 comparisons."""

import json

EARLY_RECHECK_V1 = 'early-recheck-priority-replay-v1'
LIMITED_REPLAY_V1 = 'limited-replay-per-property-v1'
REPLAY_LIMITS = (1, 3, 5, 10)
SCIENTIFIC_V1 = 'scientific-generation-4-v1'
SCIENTIFIC_V2 = 'scientific-generation-4-v2'
SCIENTIFIC_ORDERS = (SCIENTIFIC_V1, SCIENTIFIC_V2)
SCIENTIFIC_REPLAY_LIMIT = 5


def replay_input_key(property_id, wire_input):
    # Match the Runner's finding identity, including keyword argument order.
    return json.dumps({'id': property_id, 'input': wire_input}, separators=(',', ':'), allow_nan=False)
