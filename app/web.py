import csv
import io
import json
import sqlite3
from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.check_artifact import read_check
from app.fixture import BUGGY_CODE, REQUIREMENTS
from app.method_a import Event, run_buggy, run_pair
from app.mock import generate_mock

app = FastAPI()
DATABASE = Path("/data/runs.sqlite")
RUN_LOCK = Lock()


class RunSettings(BaseModel, extra="forbid"):
    defect: Literal["score-fixture", "youtube-dl-1"] = "score-fixture"
    scenario: Literal["success", "invalid", "timeout"] = "success"
    budget: float = Field(default=120, gt=0, le=120)


def save(run_id: str, event: Event) -> None:
    with sqlite3.connect(DATABASE) as db:
        db.execute("INSERT INTO events (run_id, payload) VALUES (?, ?)",
                   (run_id, json.dumps(event)))


def run_fixture(run_id: str, settings: RunSettings) -> None:
    check = None

    def generate(context: dict[str, str], budget: float) -> tuple[str, float]:
        nonlocal check
        code, used = generate_mock(context, budget, settings.scenario)
        if settings.defect == "youtube-dl-1" and used < budget:
            try:
                check = read_check(code)
            except ValueError:
                return "assert (", used
            save(run_id, {"stage": "check", "check": check})
        return code, used

    def execute(revision: str, code: str, digest: str, budget: float) -> Event:
        request = Request(
            "http://runner:8000/jobs",
            data=json.dumps({
                "run_id": run_id, "defect": settings.defect, "revision": revision,
                "environment": "python-3.7" if settings.defect == "youtube-dl-1" else "python-3.12",
                "code": code, "budget": budget, "artifact_sha256": digest,
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=budget + 10) as response:
                return json.load(response)
        except (URLError, TimeoutError):
            return {"status": "INFRASTRUCTURE_ERROR", "logs": ""}

    def publish(event: Event) -> None:
        if check is not None and event["stage"] in {"finding", "recheck"}:
            event = {**event, "check": check}
        save(run_id, event)

    with RUN_LOCK:
        if settings.defect == "youtube-dl-1":
            buggy_code = Path("/pilot/buggy-context.txt").read_text(encoding="utf-8")
            requirements = Path("/pilot/full.txt").read_text(encoding="utf-8")
            publish({"stage": "context", "buggy_code": buggy_code, "requirements": requirements})
            run_pair(generate, execute, buggy_code, requirements, settings.budget, publish)
        else:
            def execute_buggy(code: str, budget: float) -> Event:
                return execute("buggy", code, sha256(code.encode()).hexdigest(), budget)

            run_buggy(generate, execute_buggy, BUGGY_CODE, REQUIREMENTS, settings.budget, publish)


@app.post("/api/runs", status_code=202)
def start(settings: RunSettings, tasks: BackgroundTasks):
    run_id = uuid4().hex
    save(run_id, {"stage": "queued", "provider": "Mock", "settings": settings.model_dump()})
    tasks.add_task(run_fixture, run_id, settings)
    return {"id": run_id}


@app.get("/api/runs/{run_id}")
def read(run_id: str):
    with sqlite3.connect(DATABASE) as db:
        records = db.execute("SELECT payload FROM events WHERE run_id = ? ORDER BY id", (run_id,))
        events = [json.loads(row[0]) for row in records]
    if not events:
        raise HTTPException(status_code=404, detail="Unknown run")
    return {"id": run_id, "events": events}


@app.get("/api/runs/{run_id}/export")
def export(run_id: str):
    report = read(run_id)
    events = report["events"]
    if events[-1]["stage"] != "completed" or "metrics" not in events[-1]:
        raise HTTPException(status_code=409, detail="Pilot report is unavailable")
    archive = io.BytesIO()
    metrics = events[-1]["metrics"]
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps({
            "format_version": 1, "application_version": "0.1", "protocol_version": "0.1",
            "run_id": run_id, "provider": "Mock", "scientific": False,
        }))
        bundle.writestr("events.json", json.dumps(events))
        bundle.writestr("metrics.json", json.dumps(metrics))
        checks = next((event["code"] for event in events if "code" in event), None)
        if checks is not None:
            bundle.writestr("checks.py", checks)
        table = io.StringIO(newline="")
        writer = csv.writer(table)
        writer.writerow(["run_id", "provider", "D", "F"])
        writer.writerow([run_id, "Mock", metrics["D"], metrics["F"]])
        bundle.writestr("runs.csv", table.getvalue())
    return Response(archive.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{run_id}.zip"'})


DATABASE.parent.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(DATABASE) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL
    )""")

app.mount("/", StaticFiles(directory="/ui", html=True), name="ui")
