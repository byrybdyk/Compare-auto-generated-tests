"""Gracefully reload only this repository's protected gateway; keep auth and keys."""
import os
import signal
import time
from pathlib import Path

expected = str(Path(__file__).with_name('wsl_admission_gateway.py').resolve())
matches = []
for entry in Path('/proc').glob('[0-9]*/cmdline'):
    try:
        arguments = entry.read_bytes().decode().split('\0')
        if (entry.stat().st_uid == os.getuid() and expected in arguments and '--port' in arguments
                and arguments[arguments.index('--port') + 1] == '18444'):
            matches.append(int(entry.parent.name))
    except (OSError, UnicodeError, IndexError):
        continue
if len(matches) > 1:
    raise SystemExit('Ambiguous gateway ownership; no process was stopped')
if matches:
    pid = matches[0]
    os.kill(pid, signal.SIGINT)
    deadline = time.monotonic() + 8
    while Path(f'/proc/{pid}').exists():
        if time.monotonic() >= deadline:
            raise SystemExit('Gateway did not finish graceful shutdown')
        time.sleep(0.05)
print('Owned gateway stopped; authorization and certificates retained')
