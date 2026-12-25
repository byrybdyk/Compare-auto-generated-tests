import json
from hashlib import sha256


EMPTY = "0" * 64


def encode(event):
    return json.dumps(event, separators=(",", ":"), allow_nan=False)


def extend(previous, payload):
    return sha256(bytes.fromhex(previous) + payload.encode()).hexdigest()
