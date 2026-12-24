import json
from app.protocol_v2 import (ACCUMULATED_EXECUTION, ACCUMULATED_PROTOCOL, CLASSIFICATION_VERSION,
                             SUPPORTED_PROTOCOLS, TYPED_EXECUTION, TYPED_PROTOCOL)
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from time import time

from app.technical_execution import SCIENTIFIC_V1, SCIENTIFIC_V2

TERMINAL_STATUSES = {'COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'}
GATEWAY_RETRIES = 3


def plan_runs(
    requirements: list[str], repeats: int, budget: float, methods: list[str] | None = None,
) -> dict:
    runs = [
        {"method": method, "requirements": variant, "repeat": repeat}
        for method in methods or ["A"] for variant in requirements for repeat in range(1, repeats + 1)
    ]
    return {
        "runs": [{"number": number, **run} for number, run in enumerate(runs, 1)],
        "measured_seconds_upper_bound": len(runs) * 2 * budget,
    }


def initialize(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        # Reports and SSE can hold read snapshots while observations are committed.
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            position INTEGER PRIMARY KEY, session_id TEXT NOT NULL,
            run_id TEXT NOT NULL UNIQUE, number INTEGER NOT NULL,
            settings TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'QUEUED',
            UNIQUE(session_id, number)
        )""")
        db.execute('''CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY, cancel_requested_at TEXT, cancel_reason TEXT, cancel_finished_at TEXT
        )''')
        db.execute('INSERT OR IGNORE INTO sessions(session_id) SELECT DISTINCT session_id FROM jobs')
        columns = {row[1] for row in db.execute('PRAGMA table_info(jobs)')}
        for name, definition in {
            'attempts': 'INTEGER NOT NULL DEFAULT 0',
            'retry_at': 'REAL', 'waiting_since': 'REAL',
            'generation_spent': 'REAL NOT NULL DEFAULT 0',
            'gateway_retries': 'INTEGER NOT NULL DEFAULT 0',
            'dispatch_uncertain': 'INTEGER NOT NULL DEFAULT 0',
        }.items():
            if name not in columns:
                db.execute(f'ALTER TABLE jobs ADD COLUMN {name} {definition}')


def enqueue(path: Path, settings: dict) -> tuple[str, list[str]]:
    session = uuid4().hex
    created = datetime.now(timezone.utc).isoformat()
    plan = plan_runs(settings["requirements"], settings["repeats"], settings["budget"], settings["methods"])
    planned = plan["runs"]
    if settings.get('provenance', {}).get('protocol_version') in SUPPORTED_PROTOCOLS:
        from app.seed_plan import materialize
        planned = materialize(planned, settings['defect'], settings['master_seed'], settings['queue_order'])
    ids = []
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('INSERT INTO sessions(session_id) VALUES (?)', (session,))
        for item in planned:
            run_id = uuid4().hex
            ids.append(run_id)
            configuration = {
                **settings, "requirements": [item["requirements"]],
                "methods": [item["method"]], "repeats": 1,
            }
            if settings.get('execution_order') == SCIENTIFIC_V2 and item['method'] == 'A':
                configuration.update(execution_order=SCIENTIFIC_V1, provenance={
                    **settings['provenance'], 'classification_version': SCIENTIFIC_V1})
            if 'seeds' in item:
                configuration.update(seeds=item['seeds'], repeat_index=item['repeat'],
                                     planned_position=item['planned_position'], actual_position=item['number'])
            db.execute(
                "INSERT INTO jobs (session_id,run_id,number,settings) VALUES (?,?,?,?)",
                (session, run_id, item["number"], json.dumps(configuration)),
            )
            db.execute("INSERT INTO events (run_id,payload) VALUES (?,?)", (
                run_id, json.dumps({"stage": "queued", "provider": settings.get("provider", "Mock"),
                                    "settings": configuration, "created_at": created}),
            ))
    return session, ids


def claim(path: Path, now=None) -> tuple[str, dict] | None:
    now = time() if now is None else now
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute(
            "SELECT run_id, settings, status, retry_at, waiting_since FROM jobs WHERE status NOT IN ('COMPLETED','CANCELLED_DURING_EXECUTION','CANCELLED_BEFORE_START') ORDER BY position LIMIT 1"
        ).fetchone()
        if job is None:
            return None
        if job[2] not in {'QUEUED', 'WAITING_FOR_QUOTA', 'WAITING_FOR_GATEWAY'}:
            return None
        if job[2] != 'QUEUED':
            if now < job[3]:
                return None
            db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)',
                       (job[0], json.dumps({'stage': 'quota_probe' if job[2] == 'WAITING_FOR_QUOTA'
                                            else 'gateway_probe', 'wait_seconds': max(0, now - job[4])})))
        db.execute("UPDATE jobs SET status='RUNNING', attempts=attempts+1 WHERE run_id=?", (job[0],))
        return job[0], json.loads(job[1])


def attempt_count(path, run_id):
    with closing(sqlite3.connect(path)) as db:
        return db.execute('SELECT attempts FROM jobs WHERE run_id=?', (run_id,)).fetchone()[0]


def generation_spent(path, run_id):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute('SELECT generation_spent FROM jobs WHERE run_id=?', (run_id,)).fetchone()
        return row[0] if row else 0


def wait_for_quota(path, run_id, now=None):
    now = time() if now is None else now
    with closing(sqlite3.connect(path)) as db, db:
        attempts = db.execute('SELECT attempts FROM jobs WHERE run_id=?', (run_id,)).fetchone()[0]
        interval = min(60, 2 ** min(6, max(0, attempts - 1)))
        changed = db.execute("UPDATE jobs SET status='WAITING_FOR_QUOTA',retry_at=?,waiting_since=?,generation_spent=0 WHERE run_id=? AND status='RUNNING'",
                             (now + interval, now, run_id)).rowcount
        if not changed:
            return
        db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'quota_wait', 'reason': 'WAITING_FOR_QUOTA', 'attempt': attempts,
            'waiting_since': now, 'next_probe_at': now + interval, 'recovery_at': None,
            'interval_seconds': interval,
        })))


def recover_gateway_attempt(path, run_id, spent, evidence, now=None):
    """Commit the retry decision and cumulative charge in the same transaction."""
    now = time() if now is None else now
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT status, gateway_retries, generation_spent, settings FROM jobs
                             WHERE run_id=?""", (run_id,)).fetchone()
        if not row or row[0] != 'RUNNING':
            return
        _, retries, carried, settings = row
        budget = json.loads(settings)['budget']
        spent = min(budget, max(spent, carried))
        safe = evidence.get('dispatch') == 'not_sent'
        if not safe:
            status, decision = 'PAUSED', 'DISPATCH_UNCERTAIN'
        elif spent >= budget:
            status, decision = 'COMPLETED', 'BUDGET_EXHAUSTED'
        elif retries >= GATEWAY_RETRIES:
            status, decision = 'PAUSED', 'GATEWAY_RETRIES_EXHAUSTED'
        else:
            status, decision = 'WAITING_FOR_GATEWAY', 'RETRY'
        retry_at = now + 2 ** retries if decision == 'RETRY' else None
        db.execute("""UPDATE jobs SET status=?, generation_spent=?, dispatch_uncertain=?, retry_at=?,
                      waiting_since=?, gateway_retries=gateway_retries+? WHERE run_id=?""",
                   (status, spent, not safe, retry_at, now, decision == 'RETRY', run_id))
        db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'gateway_recovery', 'evidence': evidence, 'decision': decision, 'generation_seconds': spent,
            'reason': decision if decision != 'RETRY' else evidence.get('reason'),
            'remaining_seconds': budget - spent, 'retry_at': retry_at,
        })))
        if status == 'COMPLETED':
            db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
                'stage': 'completed', 'reason': decision, 'status': status, 'metrics': {'D': 0, 'F': 'UNKNOWN'},
            })))


def pause(path, run_id, reason, spent):
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute("UPDATE jobs SET status='PAUSED',generation_spent=? WHERE run_id=? AND status='RUNNING'", (spent, run_id)).rowcount
        if not changed:
            return
        db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'provider_paused', 'reason': reason, 'generation_seconds': spent,
        })))


def resume(path, run_id):
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute("""UPDATE jobs SET status='QUEUED',gateway_retries=0
                                WHERE run_id=? AND status='PAUSED' AND dispatch_uncertain=0""", (run_id,)).rowcount
        if changed:
            db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({'stage': 'provider_resume'})))
        return bool(changed)


def running_ids(path):
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("SELECT run_id FROM jobs WHERE status='RUNNING'")]


def requeue_unopened(path, run_id):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""UPDATE jobs SET status='QUEUED', attempts=attempts-1
                      WHERE run_id=? AND status='RUNNING'""", (run_id,))


def preserved_metrics(events):
    from app.method_a import pair_metrics
    from app.accumulated_metrics import incomplete_delivery
    from app.scientific_metrics import scientific_method, scientific_outcomes
    if method := scientific_method(events):
        return scientific_outcomes(events, method, incomplete=incomplete_delivery(events))['metrics']
    metrics = {'D': 'UNKNOWN', 'F': 'UNKNOWN'}
    accumulated = any(event.get('settings', {}).get('provenance', {}).get('protocol_version') == ACCUMULATED_PROTOCOL
                      or event.get('classification_version') == ACCUMULATED_EXECUTION for event in events)
    if accumulated:
        from app.accumulated_metrics import metrics_from_evidence
        return metrics_from_evidence(events)
    typed = any(event.get('settings', {}).get('provenance', {}).get('protocol_version') == TYPED_PROTOCOL
                or event.get('classification_version') == TYPED_EXECUTION for event in events)
    if any(event.get('settings', {}).get('provenance', {}).get('protocol_version') in SUPPORTED_PROTOCOLS
           or event.get('classification_version') in (CLASSIFICATION_VERSION, TYPED_EXECUTION) for event in events):
        reliable_buggy = set()
        observed_fixed_failures = set()
        accepted = {'REPRODUCED', 'NOT_RECHECKED'}
        for event in events:
            checkpoint = event.get('outcomes', event.get('metrics', {}))
            for name in metrics:
                value = checkpoint.get(name)
                if value in {0, 1} and metrics[name] != 1:
                    metrics[name] = value
            if event['stage'] == 'recheck' and 'input' in event:
                key = (event.get('artifact_sha256'), event['case_id'], json.dumps(event['input'], sort_keys=not typed))
                if event['revision'] == 'buggy' and event['reproduction'] in accepted:
                    reliable_buggy.add(key)
                if event['revision'] == 'fixed' and event['reproduction'] in accepted:
                    metrics['F'] = 1
            if event.get('revision') == 'fixed' and event['stage'] == 'phase_result':
                result = event.get('result', {})
                for case in result.get('case_results', []):
                    if 'input' not in case:
                        continue
                    key = (event.get('artifact_sha256'), case['id'], json.dumps(case['input'], sort_keys=not typed))
                    if case.get('status') == 'PASS' and key in reliable_buggy and event['phase'] in {'evaluate', 'replay'}:
                        metrics['D'] = 1
                    if case.get('status') == 'FAIL':
                        if event['phase'] == 'explore_recheck' or (
                                key in observed_fixed_failures and event['phase'] in {'replay', 'recheck'}):
                            metrics['F'] = 1
                        observed_fixed_failures.add(key)
        return metrics
    buggy_fail, unstable, fixed_fail = set(), set(), set()
    pair = {'buggy': [], 'fixed': []}
    checkpoints = []
    for event in events:
        checkpoints.append(event.get('outcomes', event.get('metrics', {})))
        if event.get('stage') != 'phase_result':
            continue
        result = event.get('result', {})
        if event.get('method') == 'A' or ('method' not in event and event.get('phase') == 'evaluate'):
            pair[event['revision']].append(event)
        arguments = event.get('arguments')
        examples = result.get('candidates', []) if event.get('phase') in {'search', 'explore'} else [arguments]
        for example in examples:
            key = (event.get('artifact_sha256'), json.dumps(example, sort_keys=True))
            if event.get('revision') == 'buggy':
                if (result.get('status') == 'FAIL' or
                        event.get('phase') == 'search' and result.get('status') in {'PASS', 'TIMEOUT'}):
                    buggy_fail.add(key)
                elif event.get('phase') == 'recheck' and result.get('status') not in {'FAIL', 'TIMEOUT'}:
                    unstable.add(key)
            else:
                if (result.get('status') == 'PASS' and event.get('phase') in {'evaluate', 'replay', 'recheck'}
                        and key in buggy_fail and key not in unstable):
                    metrics['D'] = 1
                if (result.get('status') == 'FAIL' or event.get('phase') == 'explore'
                        and result.get('status') == 'TIMEOUT' and result.get('completed_checks', 0) > 0):
                    if key in fixed_fail or result.get('duration', -1) >= event.get('budget', float('inf')):
                        metrics['F'] = 1
                    fixed_fail.add(key)
    if pair['buggy'] and pair['fixed']:
        def reproduction(records):
            if records[0]['result'].get('status') != 'FAIL':
                return None
            if len(records) > 1:
                return {'FAIL': 'REPRODUCED', 'TIMEOUT': 'NOT_RECHECKED'}.get(records[1]['result'].get('status'), 'UNSTABLE')
            if records[0]['result'].get('duration', -1) >= records[0].get('budget', float('inf')):
                return 'NOT_RECHECKED'
            return 'UNSTABLE'
        metrics = pair_metrics(pair['buggy'][0]['result'].get('status'), pair['fixed'][0]['result'].get('status'),
                               reproduction(pair['buggy']), reproduction(pair['fixed']))
    for checkpoint in checkpoints:
        for name in metrics:
            if checkpoint.get(name) in {0, 1}:
                metrics[name] = checkpoint[name]
    return metrics


def recover_interrupted(path):
    interrupted = []
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for (run_id,) in db.execute("SELECT run_id FROM jobs WHERE status='RUNNING'").fetchall():
            events = [json.loads(row[0]) for row in db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id', (run_id,))]
            if not events or events[-1]['stage'] != 'completed':
                interrupted.append(run_id)
                db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (run_id, json.dumps({
                    'stage': 'completed', 'reason': 'INFRASTRUCTURE_INTERRUPTED',
                    'metrics': preserved_metrics(events), 'recovered_at': datetime.now(timezone.utc).isoformat(),
                })))
            db.execute("UPDATE jobs SET status='COMPLETED' WHERE run_id=?", (run_id,))
    return interrupted


def unfinished_codex_sessions(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("""
            SELECT DISTINCT session_id FROM jobs
            WHERE status IN ('QUEUED', 'PAUSED', 'WAITING_FOR_QUOTA', 'WAITING_FOR_GATEWAY')
              AND json_extract(settings, '$.provider') = 'Codex'
              AND COALESCE(json_extract(settings, '$.provenance.protocol_version'), '') NOT IN ('generation-2', 'generation-3', 'generation-4')
        """)]


def finish(path: Path, run_id: str, status='COMPLETED') -> None:
    if status not in TERMINAL_STATUSES:
        raise ValueError('Invalid terminal status')
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET status=? WHERE run_id=? AND status='RUNNING'", (status, run_id))


def cancelled(path, run_id):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute('SELECT s.cancel_requested_at FROM jobs j JOIN sessions s ON s.session_id=j.session_id WHERE j.run_id=?', (run_id,)).fetchone()
        return bool(row and row[0])


def request_cancel(path, session_id, reason='USER_CANCELLED'):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        session = db.execute('SELECT cancel_requested_at,cancel_reason FROM sessions WHERE session_id=?', (session_id,)).fetchone()
        if session is None:
            raise ValueError('Unknown session')
        pending = []
        for run_id, status, attempts, waiting_since in db.execute('SELECT run_id,status,attempts,waiting_since FROM jobs WHERE session_id=? ORDER BY position', (session_id,)).fetchall():
            if status in TERMINAL_STATUSES:
                continue
            last = db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id DESC LIMIT 1', (run_id,)).fetchone()
            if status == 'RUNNING' and last and json.loads(last[0]).get('stage') == 'completed':
                db.execute("UPDATE jobs SET status='COMPLETED' WHERE run_id=?", (run_id,))
            else:
                pending.append((run_id, attempts, status, waiting_since))
        if not pending:
            return [] if session[0] else None
        stamp = session[0] or datetime.now(timezone.utc).isoformat()
        reason = session[1] or reason
        db.execute('UPDATE sessions SET cancel_requested_at=?,cancel_reason=? WHERE session_id=?', (stamp, reason, session_id))
        active = []
        for run_id, attempts, old_status, waiting_since in pending:
            if not session[0]:
                db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (run_id, json.dumps({'stage': 'cancellation_requested', 'reason': reason, 'at': stamp})))
            if old_status == 'WAITING_FOR_QUOTA' and waiting_since is not None:
                db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (run_id, json.dumps({
                    'stage': 'quota_wait_closed', 'wait_seconds': max(0, time() - waiting_since), 'reason': reason,
                })))
            if attempts == 0:
                status = 'CANCELLED_BEFORE_START'
                db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (run_id, json.dumps({
                    'stage': 'completed', 'status': status, 'reason': reason, 'cancelled_at': stamp,
                    'metrics': {'D': 'UNKNOWN', 'F': 'UNKNOWN'},
                })))
                db.execute('UPDATE jobs SET status=? WHERE run_id=?', (status, run_id))
            else:
                db.execute("UPDATE jobs SET status='CANCEL_REQUESTED' WHERE run_id=?", (run_id,))
                active.append(run_id)
        if not active:
            db.execute('UPDATE sessions SET cancel_finished_at=? WHERE session_id=?', (stamp, session_id))
        return active


def pending_cancellations(path):
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("SELECT run_id FROM jobs WHERE status='CANCEL_REQUESTED' ORDER BY position")]


def record_cancel_event(path, run_id, event):
    if event.get('stage') not in {'cancellation_stopped', 'cancellation_cleanup_failed'}:
        raise ValueError('Invalid cancellation event')
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT 1 FROM jobs WHERE run_id=? AND status='CANCEL_REQUESTED'", (run_id,)).fetchone()
        if row:
            db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)',
                       (run_id, json.dumps(event)))


def record_cancel_stop(path, run_id, reason, stage='cancellation_stopped'):
    record_cancel_event(path, run_id, {'stage': stage, 'reason': reason})


def finalize_cancel(path, run_id, cleanup_seconds=0):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""
            SELECT j.session_id, s.cancel_reason FROM jobs j JOIN sessions s ON s.session_id=j.session_id
            WHERE j.run_id=? AND j.status='CANCEL_REQUESTED'
        """, (run_id,)).fetchone()
        if row is None:
            return
        events = [json.loads(event[0]) for event in db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id', (run_id,))]
        stamp = datetime.now(timezone.utc).isoformat()
        failed_cleanup = [event for event in events if event['stage'] == 'cancellation_cleanup_failed']
        db.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'completed', 'status': 'CANCELLED_DURING_EXECUTION', 'reason': row[1],
            'metrics': preserved_metrics(events), 'cancelled_at': stamp,
            'cleanup_seconds': cleanup_seconds + sum(event.get('cleanup_seconds', 0) for event in failed_cleanup),
            'cleanup_attempts': len(failed_cleanup) + 1,
        })))
        db.execute("UPDATE jobs SET status='CANCELLED_DURING_EXECUTION' WHERE run_id=?", (run_id,))
        remaining = db.execute("SELECT COUNT(*) FROM jobs WHERE session_id=? AND status NOT IN ('COMPLETED','CANCELLED_DURING_EXECUTION','CANCELLED_BEFORE_START')", (row[0],)).fetchone()[0]
        if not remaining:
            db.execute('UPDATE sessions SET cancel_finished_at=? WHERE session_id=?', (stamp, row[0]))


def session_summary(path, session_id):
    with closing(sqlite3.connect(path)) as db:
        session = db.execute('SELECT cancel_requested_at,cancel_reason,cancel_finished_at FROM sessions WHERE session_id=?', (session_id,)).fetchone()
        rows = db.execute('SELECT status,attempts FROM jobs WHERE session_id=?', (session_id,)).fetchall()
    if session is None:
        raise ValueError('Unknown session')
    started = sum(attempts > 0 or status in {'COMPLETED', 'CANCELLED_DURING_EXECUTION'} for status, attempts in rows)
    cancellation_seconds = ((datetime.fromisoformat(session[2]) - datetime.fromisoformat(session[0])).total_seconds()
                            if session[0] and session[2] else None)
    return {'planned': len(rows), 'started': started, 'completed': sum(status == 'COMPLETED' for status, _ in rows),
            'terminal': sum(status in TERMINAL_STATUSES for status, _ in rows),
            'cancelled_before_start': sum(status == 'CANCELLED_BEFORE_START' for status, _ in rows),
            'cancelled_during_execution': sum(status == 'CANCELLED_DURING_EXECUTION' for status, _ in rows),
            'intermediate_denominator': started or None, 'cancel_requested_at': session[0],
            'cancel_reason': session[1], 'cancel_finished_at': session[2], 'cancellation_seconds': cancellation_seconds}


def read_session(path: Path, session_id: str) -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT run_id,number,settings,status,attempts,retry_at,generation_spent FROM jobs WHERE session_id=? ORDER BY position",
            (session_id,),
        )
        return [
            {"id": run_id, "number": number, "settings": json.loads(settings), "status": status,
             'attempts': attempts, 'next_probe_at': retry_at, 'generation_spent': spent}
            for run_id, number, settings, status, attempts, retry_at, spent in rows
        ]

def history(path: Path) -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("""
            SELECT j.session_id, j.run_id, j.settings, j.status,
                (SELECT payload FROM events WHERE run_id=j.run_id ORDER BY id LIMIT 1),
                (SELECT json_extract(payload, '$.metrics') FROM events WHERE run_id=j.run_id ORDER BY id DESC LIMIT 1)
            FROM jobs AS j ORDER BY j.position DESC
        """).fetchall()
        legacy = db.execute("""
            SELECT run_id, MIN(id), MAX(id)
            FROM events AS e WHERE NOT EXISTS (SELECT 1 FROM jobs AS j WHERE j.run_id=e.run_id)
            GROUP BY run_id ORDER BY MIN(id) DESC
        """).fetchall()
        cancellations = {row[0]: row[1] for row in db.execute('SELECT session_id,cancel_requested_at FROM sessions')}
        for run_id, first, last in legacy:
            phases = dict(db.execute("SELECT id,payload FROM events WHERE id IN (?,?)", (first, last)))
            settings = json.loads(phases[first]).get("settings", {})
            terminal = json.loads(phases[last])
            status = "COMPLETED" if terminal["stage"] == "completed" else "RUNNING"
            rows.append((run_id, run_id, json.dumps(settings), status, phases[first],
                         json.dumps(terminal.get("metrics"))))
    grouped: dict[str, list] = {}
    for session_id, run_id, settings, status, queued, last in rows:
        grouped.setdefault(session_id, []).append((
            run_id, json.loads(settings), status, json.loads(queued), json.loads(last) if last else None
        ))

    sessions = []
    for session_id, group in grouped.items():
        group.reverse()
        first_id, settings, _, queued, _ = group[0]
        settings = next((row[1] for row in group if row[1].get('execution_order') == SCIENTIFIC_V2), settings)
        selected = next((run_id for run_id, _, status, _, _ in group if status in {"RUNNING", 'WAITING_FOR_QUOTA', 'WAITING_FOR_GATEWAY', 'PAUSED', 'CANCEL_REQUESTED'}), first_id)
        requirements = list(dict.fromkeys(row[1].get("requirements", ["Full"])[0] for row in group))
        methods = list(dict.fromkeys(row[1].get("methods", ["A"])[0] for row in group))
        completed = sum(row[2] == "COMPLETED" for row in group)
        terminal = sum(row[2] in TERMINAL_STATUSES for row in group)
        sessions.append({
            "id": session_id, "run_id": selected, "provider": queued.get("provider", "Mock"),
            "created_at": queued.get("created_at"), "completed": completed, "planned": len(group),
            'terminal': terminal,
            'cancelled_during_execution': sum(row[2] == 'CANCELLED_DURING_EXECUTION' for row in group),
            'cancelled_before_start': sum(row[2] == 'CANCELLED_BEFORE_START' for row in group),
            "status": 'Cancelled' if terminal == len(group) and cancellations.get(session_id) else
                'Cancelling' if cancellations.get(session_id) else "Completed" if terminal == len(group) else
                "Running" if any(row[2] == "RUNNING" for row in group) else
                'Waiting for quota' if any(row[2] == 'WAITING_FOR_QUOTA' for row in group) else
                'Waiting for gateway' if any(row[2] == 'WAITING_FOR_GATEWAY' for row in group) else
                'Paused' if any(row[2] == 'PAUSED' for row in group) else "Queued",
            "settings": {**settings, "requirements": requirements, "methods": methods,
                         "repeats": len(group) // (len(methods) * len(requirements))},
            "legacy": session_id == first_id,
            "metrics": [row[4] for row in group if row[4] is not None],
        })
    return sessions
