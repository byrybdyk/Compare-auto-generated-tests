from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4
import json
import sqlite3
from urllib.error import URLError
from urllib.request import Request, urlopen

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.fixture import BUGGY_CODE, REQUIREMENTS
from app.method_a import Event, run_buggy

app = FastAPI()
DATABASE = Path("/data/runs.sqlite")
RUN_LOCK = Lock()


class RunSettings(BaseModel, extra="forbid"):
    scenario: Literal["success", "invalid", "timeout"] = "success"
    budget: float = Field(default=120, gt=0, le=120)


def save(run_id: str, event: Event) -> None:
    with sqlite3.connect(DATABASE) as db:
        db.execute("INSERT INTO events (run_id, payload) VALUES (?, ?)",
                   (run_id, json.dumps(event)))


def run_fixture(run_id: str, settings: RunSettings) -> None:
    def generate(context: dict[str, str], budget: float) -> tuple[str, float]:
        match settings.scenario:
            case "success":
                return 'assert score(2) == 3\nprint("Fixture check passed.")', 0
            case "invalid":
                return "assert (", 0
            case "timeout":
                return "", budget

    def execute(code: str, budget: float) -> Event:
        request = Request(
            "http://runner:8000/fixture/buggy",
            data=json.dumps({
                "run_id": run_id, "defect": "score-fixture", "revision": "buggy",
                "environment": "python-3.12", "code": code, "budget": budget,
                "artifact_sha256": sha256(code.encode()).hexdigest(),
            }).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=budget + 10) as response:
                return json.load(response)
        except (URLError, TimeoutError):
            return {"status": "INFRASTRUCTURE_ERROR", "logs": ""}

    with RUN_LOCK:
        run_buggy(generate, execute, BUGGY_CODE, REQUIREMENTS, settings.budget,
                  lambda event: save(run_id, event))


@app.post("/api/runs", status_code=202)
def start(settings: RunSettings, tasks: BackgroundTasks):
    run_id = uuid4().hex
    save(run_id, {"stage": "queued", "provider": "Mock"})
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


DATABASE.parent.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(DATABASE) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, payload TEXT NOT NULL
    )""")

app.mount("/", StaticFiles(directory="/ui", html=True), name="ui")
