"""Versioned ZIP is sufficient for offline recomputation and contains no credential."""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

BASE = 'http://127.0.0.1:8000'
def request(route, data=None, raw=False):
    with urlopen(Request(BASE + route, data=json.dumps(data).encode() if data is not None else None,
                         headers={'Content-Type': 'application/json'}), timeout=20) as response:
        return response.read() if raw else json.load(response)

created = request('/api/runs', {'provider': 'Mock', 'defect': 'youtube-dl-1', 'budget': 3,
                               'requirements': ['Full', 'Short']})
route = '/api/sessions/' + created['session_id']
deadline = time.monotonic() + 60
while request(route)['summary']['completed'] != 2:
    assert time.monotonic() < deadline
    time.sleep(0.1)
report = request(route + '/report')
archive = request(route + '/export', raw=True)
with ZipFile(io.BytesIO(archive)) as bundle, tempfile.TemporaryDirectory() as directory:
    manifest = json.loads(bundle.read('manifest.json'))
    assert manifest['format_version'] == 2 and manifest['metrics_version'] == 1
    assert manifest['scientific'] is False
    assert set(manifest['files']) == set(bundle.namelist()) - {'manifest.json'}
    for name, digest in manifest['files'].items():
        assert sha256(bundle.read(name)).hexdigest() == digest
    primary = json.loads(bundle.read('primary.json'))
    assert len(primary['records']) == 2
    for record in primary['records']:
        original = request('/api/runs/' + record['id'])
        assert record['events'] == original['events']
        assert json.loads(bundle.read('runs/' + record['id'] + '/events.json')) == original['events']
        assert any(name.startswith('runs/' + record['id'] + '/artifacts/') for name in bundle.namelist())
    assert 'environment/experiment-decisions.md' in bundle.namelist()
    assert 'environment/Dockerfile' in bundle.namelist()
    assert 'environment/pilot-Dockerfile' in bundle.namelist()
    assert 'environment/codex-check.mjs' in bundle.namelist()
    assert 'source/app/codex_provider.py' in bundle.namelist()
    assert {'inputs/full.txt', 'inputs/short.txt', 'inputs/buggy-context.txt'} <= set(bundle.namelist())
    assert len(bundle.read('runs.csv').decode().splitlines()) == 3
    config = os.environ.get('CODEX_GATEWAY_CONFIG')
    if os.environ.get('CHECK_PROTECTED_CREDENTIAL') == '1':
        assert config, 'Protected credential check was required but no gateway is configured'
    if config:
        credential = json.loads(Path(config).read_text())['token'].encode()
        assert all(credential not in bundle.read(name) for name in bundle.namelist())
    # Only bundled, versioned analysis code runs; generated artifacts remain inert.
    bundle.extractall(directory)
    result = subprocess.run([sys.executable, str(Path(directory) / 'recompute.py')], cwd=directory,
                            capture_output=True, text=True, timeout=10, check=True)
    recomputed = json.loads(result.stdout)
    saved = json.loads(bundle.read('metrics.json'))
    assert recomputed == saved
    assert saved['scientific_groups'] == []
    assert saved['descriptive_groups'] == report['descriptive_groups']
Path('/tmp/reporting-results.json').write_text(json.dumps({'session_id': created['session_id'], 'manifest': manifest,
    'report': report, 'offline_recomputed_equal': True,
    'credential_absent': True if config else None,
    'credential_check': 'actual_protected_gateway' if config else 'not_configured'}, indent=2))
Path('/tmp/reporting.zip').write_bytes(archive)
print('Report groups, primary events, CSV, hashes and offline recomputation passed')
print('Actual protected credential exclusion passed' if config else 'Credential check not configured; exclusion not verified')
