import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from time import time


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
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            position INTEGER PRIMARY KEY, session_id TEXT NOT NULL,
            run_id TEXT NOT NULL UNIQUE, number INTEGER NOT NULL,
            settings TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'QUEUED',
            UNIQUE(session_id, number)
        )""")
        columns = {row[1] for row in db.execute('PRAGMA table_info(jobs)')}
        for name, definition in {
            'attempts': 'INTEGER NOT NULL DEFAULT 0',
            'retry_at': 'REAL', 'waiting_since': 'REAL',
            'generation_spent': 'REAL NOT NULL DEFAULT 0',
        }.items():
            if name not in columns:
                db.execute(f'ALTER TABLE jobs ADD COLUMN {name} {definition}')


def enqueue(path: Path, settings: dict) -> tuple[str, list[str]]:
    session = uuid4().hex
    created = datetime.now(timezone.utc).isoformat()
    plan = plan_runs(settings["requirements"], settings["repeats"], settings["budget"], settings["methods"])
    ids = []
    with closing(sqlite3.connect(path)) as db, db:
        for item in plan["runs"]:
            run_id = uuid4().hex
            ids.append(run_id)
            configuration = {
                **settings, "requirements": [item["requirements"]],
                "methods": [item["method"]], "repeats": 1,
            }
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
            "SELECT run_id, settings, status, retry_at, waiting_since FROM jobs WHERE status!='COMPLETED' ORDER BY position LIMIT 1"
        ).fetchone()
        if job is None:
            return None
        if job[2] not in {'QUEUED', 'WAITING_FOR_QUOTA'}:
            return None
        if job[2] == 'WAITING_FOR_QUOTA':
            if now < job[3]:
                return None
            db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)',
                       (job[0], json.dumps({'stage': 'quota_probe', 'wait_seconds': max(0, now - job[4])})))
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
        db.execute("UPDATE jobs SET status='WAITING_FOR_QUOTA',retry_at=?,waiting_since=?,generation_spent=0 WHERE run_id=?",
                   (now + interval, now, run_id))
        db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'quota_wait', 'reason': 'WAITING_FOR_QUOTA', 'attempt': attempts,
            'waiting_since': now, 'next_probe_at': now + interval, 'recovery_at': None,
            'interval_seconds': interval,
        })))


def pause(path, run_id, reason, spent):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET status='PAUSED',generation_spent=? WHERE run_id=?", (spent, run_id))
        db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({
            'stage': 'provider_paused', 'reason': reason, 'generation_seconds': spent,
        })))


def resume(path, run_id):
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute("UPDATE jobs SET status='QUEUED' WHERE run_id=? AND status='PAUSED'", (run_id,)).rowcount
        if changed:
            db.execute('INSERT INTO events (run_id,payload) VALUES (?,?)', (run_id, json.dumps({'stage': 'provider_resume'})))
        return bool(changed)


def finish(path: Path, run_id: str) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET status='COMPLETED' WHERE run_id=?", (run_id,))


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
        selected = next((run_id for run_id, _, status, _, _ in group if status in {"RUNNING", 'WAITING_FOR_QUOTA', 'PAUSED'}), first_id)
        requirements = list(dict.fromkeys(row[1].get("requirements", ["Full"])[0] for row in group))
        methods = list(dict.fromkeys(row[1].get("methods", ["A"])[0] for row in group))
        completed = sum(row[2] == "COMPLETED" for row in group)
        sessions.append({
            "id": session_id, "run_id": selected, "provider": queued.get("provider", "Mock"),
            "created_at": queued.get("created_at"), "completed": completed, "planned": len(group),
            "status": "Completed" if completed == len(group) else
                "Running" if any(row[2] == "RUNNING" for row in group) else
                'Waiting for quota' if any(row[2] == 'WAITING_FOR_QUOTA' for row in group) else
                'Paused' if any(row[2] == 'PAUSED' for row in group) else "Queued",
            "settings": {**settings, "requirements": requirements, "methods": methods,
                         "repeats": len(group) // (len(methods) * len(requirements))},
            "legacy": session_id == first_id,
            "metrics": [row[4] for row in group if row[4] is not None],
        })
    return sessions
