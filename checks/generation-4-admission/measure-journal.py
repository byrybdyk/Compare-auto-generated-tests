"""Measure the durable Runner-to-SQLite path with a consumer delayed until completion."""

import argparse
import json
import resource
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, process_time
from unittest.mock import patch

from app import observation_delivery
from runner.observation_journal import ObservationJournal


def observation(index):
    if index % 4:
        return {'check_result': {'type': 'result', 'id': 'property', 'status': 'PASS',
                                 'input': {'args': [index], 'kwargs': {}}, 'check_started': True}}
    return {'id': 'property', 'counterexample_id': f'{index:064x}', 'input': {'args': [index], 'kwargs': {}},
            'artifact_sha256': 'a' * 64, 'preconditions': [], 'oracle': 'test_property',
            'reason': 'ORACLE_REJECTED', 'reproduction': 'NOT_RECHECKED'}


def measure(count):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        runner_path = root / 'runner.sqlite'
        worker_path = root / 'worker.sqlite'
        with sqlite3.connect(worker_path) as db:
            db.executescript("""
                CREATE TABLE events(run_id TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE jobs(run_id TEXT PRIMARY KEY, status TEXT NOT NULL);
                INSERT INTO jobs VALUES ('run','RUNNING');
            """)
        observation_delivery.initialize(worker_path)
        journal = ObservationJournal(runner_path)
        journal.start('phase', 'run', 'request')
        started = monotonic()
        cpu_started = process_time()
        batch = []
        peak = 0
        for index in range(count):
            event = observation(index)
            batch.append(event)
            peak = max(peak, len(batch))
            if len(batch) == 64 or 'counterexample_id' in event:
                journal.append('phase', batch)
                batch.clear()
        if batch:
            journal.append('phase', batch)
        journal.finish('phase', {'status': 'TIMEOUT'})
        produced = monotonic()
        producer_cpu = process_time() - cpu_started
        runner_bytes = sum(path.stat().st_size for path in root.glob('runner.sqlite*'))

        pages = 0

        def request(phase_id, after=None, acknowledge=None):
            nonlocal pages
            if acknowledge is not None:
                assert journal.acknowledge(phase_id, acknowledge)
                return {"acknowledged": acknowledge}
            pages += 1
            return journal.read(phase_id, after)

        with patch.object(observation_delivery, 'request', request):
            summary = observation_delivery.transfer(
                worker_path, 'run', 'phase',
                lambda event: {'stage': 'observation', 'observation': event},
                lambda result, delivered, _: {'stage': 'phase_result',
                                               'result': {**result, 'delivered': delivered}},
                allowance=300,
            )
        finished = monotonic()
        consumer_cpu = process_time() - cpu_started - producer_cpu
        with sqlite3.connect(worker_path) as db:
            actual = db.execute("SELECT COUNT(*) FROM events WHERE json_extract(payload,'$.stage')='observation'").fetchone()[0]
            assert db.execute('PRAGMA quick_check').fetchone() == ('ok',)
        assert actual == count == summary['delivered']
        assert not summary.get('observation_delivery_incomplete')
        return {'observations': count, 'unique_findings': (count + 3) // 4, 'pages': pages,
                'producer_buffer_peak': peak, 'spool_seconds': produced - started,
                'delivery_seconds': finished - produced, 'producer_cpu_seconds': producer_cpu,
                'consumer_cpu_seconds': consumer_cpu, 'peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                'runner_sqlite_bytes': runner_bytes, 'worker_sqlite_bytes': worker_path.stat().st_size}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('count', type=int, choices=(10_000, 50_000, 100_000))
    print(json.dumps(measure(parser.parse_args().count)), flush=True)
