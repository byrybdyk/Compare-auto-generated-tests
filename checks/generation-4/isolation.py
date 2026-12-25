"""Read-only-root namespace availability and benign filesystem isolation probe."""
import json
import os
import subprocess
import sys
from pathlib import Path

PRODUCER = """
import os
from pathlib import Path
assert os.environ['TMPDIR'] == '/tmp/first'
for directory in (Path('/tmp'), Path('/dev/shm')):
    (directory / 'generation4-marker').write_text('synthetic')
os.environ['GENERATION4_CHILD_ONLY'] = 'synthetic'
"""
CONSUMER = """
import json, os
from pathlib import Path
assert os.environ['TMPDIR'] == '/tmp/second'
print(json.dumps({key: Path(key, 'generation4-marker').exists() for key in ('/tmp','/dev/shm')}))
assert 'GENERATION4_CHILD_ONLY' not in os.environ
"""

for directory in ('/tmp/first', '/tmp/second'):
    Path(directory).mkdir()
subprocess.run([sys.executable, '-IBu', '-c', PRODUCER], check=True,
               env={**os.environ, 'TMPDIR': '/tmp/first'}, close_fds=True)
subprocess.run([sys.executable, '-IBu', '-c', CONSUMER], check=True,
               env={**os.environ, 'TMPDIR': '/tmp/second'}, close_fds=True)
for flags in (['-Ur'], ['-m'], ['-p', '-f']):
    result = subprocess.run(['unshare', *flags, 'true'], stderr=subprocess.PIPE, universal_newlines=True)
    print(json.dumps({'unshare': flags, 'returncode': result.returncode, 'stderr': result.stderr.strip()}))
