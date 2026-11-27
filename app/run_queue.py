import json
import sqlite3
from contextlib import closing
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
                run_id, json.dumps({"stage": "queued", "provider": "Mock", "settings": configuration}),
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
