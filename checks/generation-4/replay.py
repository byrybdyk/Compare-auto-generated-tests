"""Technical Replay timing. The shared-container process baseline is synthetic only."""
import argparse
import json
import subprocess
from time import perf_counter
from uuid import uuid4

IMAGE = 'compare-v01-evaluation:typed-fixed'
LIMITS = ['--network=none', '--read-only', '--user=65534:65534', '--cap-drop=ALL',
          '--security-opt=no-new-privileges', '--pids-limit=32', '--memory=256m',
          '--log-driver=none', '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777']
CHECK = """
import sys, time
opened = time.monotonic_ns()
import json, resource
from measurements import window_total
imported = time.monotonic_ns()
result = window_total([1, 2, 3], (0, 3))
checked = time.monotonic_ns()
print(json.dumps([opened, imported, checked, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, result]))
"""
BATCH = """
import subprocess, sys
for _ in range(int(sys.argv[1])):
    subprocess.run([sys.executable, '-IBu', '-c', sys.argv[2]], check=True)
"""
TIMED_DRIVER = """
import json, subprocess, sys, time
for _ in range(int(sys.argv[1])):
    launch = time.monotonic_ns()
    process = subprocess.Popen([sys.executable, '-IBu', '-c', sys.argv[2]], stdout=subprocess.PIPE)
    line = process.stdout.readline()
    received = time.monotonic_ns()
    assert process.wait() == 0
    opened, imported, checked, rss, verdict = json.loads(line)
    print(json.dumps([opened, imported, checked, rss, verdict, opened - launch, received - checked]))
"""


def docker(*args):
    return subprocess.check_output(['docker', *args], timeout=30, text=True)


def measure(size, shared, deadline, *, instrumented=False):
    started = perf_counter()
    totals = dict(create=0, start_attach=0, remove=0, imports=0, check=0, completed=0, peak_python_kib=0)
    if instrumented:
        totals.update(python_start=0, local_result_transfer=0)
    for _ in range(1 if shared else size):
        if perf_counter() >= deadline:
            break
        name = 'generation4-replay-' + uuid4().hex
        if instrumented:
            command = ['python', '-IBu', '-c', TIMED_DRIVER, str(size if shared else 1), CHECK]
        elif shared:
            command = ['python', '-IBu', '-c', BATCH, str(size), CHECK]
        else:
            command = ['python', '-IBu', '-c', CHECK]
        before = perf_counter()
        try:
            docker('create', '--name', name, '--pull=never', *LIMITS, IMAGE, *command)
            totals['create'] += perf_counter() - before
            before = perf_counter()
            output = docker('start', '-a', name)
            totals['start_attach'] += perf_counter() - before
            for line in output.splitlines():
                opened, imported, checked, rss, verdict, *timings = json.loads(line)
                assert verdict == 6, verdict
                totals['imports'] += (imported - opened) / 1e9
                totals['check'] += (checked - imported) / 1e9
                totals['peak_python_kib'] = max(totals['peak_python_kib'], rss)
                totals['completed'] += 1
                if instrumented:
                    launch, transfer = timings
                    totals['python_start'] += launch / 1e9
                    totals['local_result_transfer'] += transfer / 1e9
        finally:
            before = perf_counter()
            docker('rm', '-f', name)
            totals['remove'] += perf_counter() - before
    return dict(size=size, mode='shared' if shared else 'strict', instrumented=instrumented,
                wall=perf_counter() - started, **totals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--budget', type=float, default=900, help='Technical seconds per measurement')
    parser.add_argument('--instrumented', action='store_true', help='Separate child startup and local output pipe')
    parser.add_argument('sizes', nargs='*', type=int, default=[10, 50, 100, 300, 1000])
    options = parser.parse_args()
    for size in options.sizes:
        for shared in (True, False):
            print(json.dumps(measure(size, shared, perf_counter() + options.budget,
                                     instrumented=options.instrumented)), flush=True)
