"""Windows host sampling around one sequential containerized pilot configuration."""
import argparse
import ctypes
import json
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path


class MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in
        ('total', 'available', 'page_total', 'page_available', 'virtual_total', 'virtual_available', 'extended')
    ]


def host(previous):
    memory = MemoryStatus()
    memory.length = ctypes.sizeof(memory)
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    windows = ctypes.windll.kernel32
    windows.GlobalMemoryStatusEx(ctypes.byref(memory))
    windows.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    ticks = [(value.dwHighDateTime << 32) + value.dwLowDateTime for value in (idle, kernel, user)]
    cpu = None
    if previous:
        elapsed = (ticks[1] - previous[1]) + (ticks[2] - previous[2])
        if elapsed > 0:
            cpu = (1 - (ticks[0] - previous[0]) / elapsed) * 100
    return {'cpu_percent': cpu, 'ram_used_bytes': memory.total - memory.available,
            'ram_total_bytes': memory.total}, ticks


def query(command):
    try:
        return subprocess.check_output(command, text=True, timeout=6, stderr=subprocess.STDOUT).strip()
    except (OSError, subprocess.SubprocessError) as error:
        return {'error': str(error)}


def observe(stopped, destination, container):
    previous = None
    with destination.open('x', encoding='utf-8') as output:
        while not stopped.is_set():
            timestamp = time.time()
            gpu = query(['nvidia-smi', '--query-gpu=index,name,memory.used,memory.total,utilization.gpu',
                         '--format=csv,noheader,nounits'])
            if isinstance(gpu, str):
                gpu = [item.strip().split(', ') for item in gpu.splitlines()]
            stats = query(['docker', 'stats', '--no-stream', '--format', '{{json .}}', container])
            if isinstance(stats, str):
                try:
                    stats = json.loads(stats)
                except ValueError:
                    stats = {'error': stats}
            host_load, previous = host(previous)
            print(json.dumps({'epoch': timestamp, 'gpu': gpu, 'ollama': stats, 'host': host_load}),
                  file=output, flush=True)
            stopped.wait(0.75)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('split', choices=['tuning', 'control'])
    parser.add_argument('model', choices=['3b', '7b', '4b'])
    parser.add_argument('num_ctx', type=int)
    parser.add_argument('num_predict', type=int)
    parser.add_argument('--digest')
    parser.add_argument('--output', type=Path, default=Path('.scratch/ollama-config'))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    key = f'{args.split}-{args.model}-{args.num_ctx}-{args.num_predict}'
    files = [args.output / (key + suffix) for suffix in ('.jsonl', '.log', '-resources.jsonl')]
    if any(path.exists() for path in files):
        raise SystemExit(f'Configuration already has evidence: {key}')
    container = query(['docker', 'compose', 'ps', '-q', 'ollama'])
    if not isinstance(container, str) or not container:
        raise SystemExit(f'Ollama container unavailable: {container}')
    stop = threading.Event()
    sampler = threading.Thread(target=observe, args=(stop, files[2], container), daemon=True)
    command = ['docker', 'compose', 'exec', '-T', '-e', 'PYTHONPATH=/src', 'web', 'python', '-B',
               '/tmp/ollama-config/pilot.py', args.split, args.model, str(args.num_ctx), str(args.num_predict)]
    if args.digest:
        command.extend(['--digest', args.digest])
    print(key, flush=True)
    sampler.start()
    try:
        with files[0].open('xb') as data, files[1].open('xb') as errors:
            return subprocess.call(command, stdout=data, stderr=errors)
    finally:
        stop.set()
        sampler.join(timeout=15)


if __name__ == '__main__':
    raise SystemExit(main())
