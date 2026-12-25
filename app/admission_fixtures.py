"""Allowlisted generation-4 admission inputs."""
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path('/admission')
FIXTURES = {'intervals': 'technical', 'reservations': 'technical',
            'route_weight': 'control', 'journal': 'control'}
SEEDS = {'technical': 63041, 'control': 52187}


def load(name, root=ROOT):
    key = f'{FIXTURES[name]}/{name}.json'
    config = json.loads((root / 'candidate-configuration.json').read_text(encoding='utf-8'))
    data = (root / key).read_bytes()
    if sha256(data).hexdigest() != config['fixtures_sha256'][key]:
        raise ValueError(f'Admission fixture checksum mismatch: {key}')
    return json.loads(data)


def context(name, variant):
    fixture = load(name)
    return {'buggy_code': fixture['buggy'], 'requirements': fixture[variant.lower()],
            'interface': {field: fixture[field] for field in ('module', 'name', 'signature')}}
