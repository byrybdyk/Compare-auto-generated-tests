import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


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


def claim(path: Path) -> tuple[str, dict] | None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute(
            "SELECT run_id, settings FROM jobs WHERE status='QUEUED' ORDER BY position LIMIT 1"
        ).fetchone()
        if job is None:
            return None
        db.execute("UPDATE jobs SET status='RUNNING' WHERE run_id=?", (job[0],))
        return job[0], json.loads(job[1])


def finish(path: Path, run_id: str) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET status='COMPLETED' WHERE run_id=?", (run_id,))


def read_session(path: Path, session_id: str) -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT run_id,number,settings,status FROM jobs WHERE session_id=? ORDER BY position",
            (session_id,),
        )
        return [
            {"id": run_id, "number": number, "settings": json.loads(settings), "status": status}
            for run_id, number, settings, status in rows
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
        selected = next((run_id for run_id, _, status, _, _ in group if status == "RUNNING"), first_id)
        requirements = list(dict.fromkeys(row[1].get("requirements", ["Full"])[0] for row in group))
        methods = list(dict.fromkeys(row[1].get("methods", ["A"])[0] for row in group))
        completed = sum(row[2] == "COMPLETED" for row in group)
        sessions.append({
            "id": session_id, "run_id": selected, "provider": queued.get("provider", "Mock"),
            "created_at": queued.get("created_at"), "completed": completed, "planned": len(group),
            "status": "Completed" if completed == len(group) else
                "Running" if any(row[2] == "RUNNING" for row in group) else "Queued",
            "settings": {**settings, "requirements": requirements, "methods": methods,
                         "repeats": len(group) // (len(methods) * len(requirements))},
            "legacy": session_id == first_id,
            "metrics": [row[4] for row in group if row[4] is not None],
        })
    return sessions
