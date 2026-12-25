"""Import Runner observations and advance the recovery cursor in one transaction."""

import json
import sqlite3
from contextlib import closing
from http.client import HTTPException as HTTPTransportError
from time import monotonic, sleep, time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.observation_integrity import EMPTY, encode, extend


ROOT = "http://runner:8000/observations"


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS observation_imports (
            phase_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, cursor INTEGER NOT NULL,
            finished INTEGER NOT NULL, chain_hash TEXT NOT NULL,
            ack_pending INTEGER NOT NULL DEFAULT 0
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS pending_observation_ack
                      ON observation_imports(phase_id) WHERE ack_pending=1""")


def read_cursor(path, phase_id):
    return read_checkpoint(path, phase_id)[:2]


def read_checkpoint(path, phase_id):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT cursor,finished,chain_hash FROM observation_imports WHERE phase_id=?",
                         (phase_id,)).fetchone()
    return row or (0, 0, EMPTY)


def persist(path, run_id, phase_id, previous, cursor, chain_hash, events, *,
            finished=False, recovered=False, ack_pending=False):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT run_id,cursor,finished FROM observation_imports WHERE phase_id=?",
                         (phase_id,)).fetchone()
        if row is not None and row != (run_id, previous, 0):
            raise ValueError("Observation cursor changed before commit")
        status = db.execute("SELECT status FROM jobs WHERE run_id=?", (run_id,)).fetchone()
        allowed = {"RUNNING", "CANCEL_REQUESTED"}
        if recovered:
            allowed.update({"COMPLETED", "CANCELLED_DURING_EXECUTION"})
        if status is None or status[0] not in allowed:
            raise ValueError("Observation run is no longer active")
        db.executemany("INSERT INTO events(run_id,payload) VALUES (?,?)",
                       ((run_id, json.dumps(event)) for event in events))
        db.execute("""INSERT INTO observation_imports VALUES (?,?,?,?,?,?)
                      ON CONFLICT(phase_id) DO UPDATE SET cursor=excluded.cursor,
                          finished=excluded.finished, chain_hash=excluded.chain_hash,
                          ack_pending=excluded.ack_pending""",
                   (phase_id, run_id, cursor, finished, chain_hash, ack_pending))


def acknowledge(path, phase_id, cursor):
    try:
        response = request(phase_id, acknowledge=cursor)
    except (OSError, HTTPTransportError, ValueError):
        return  # The committed marker remains eligible for a later retry.
    if response != {"acknowledged": cursor}:
        return
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE observation_imports SET ack_pending=0 WHERE phase_id=? AND cursor=?",
                   (phase_id, cursor))


def retry_acknowledgements(path):
    with closing(sqlite3.connect(path)) as db:
        pending = list(db.execute("SELECT phase_id,cursor FROM observation_imports WHERE ack_pending=1"))
    for phase_id, cursor in pending:
        acknowledge(path, phase_id, cursor)


def request(phase_id, *, after=None, submit=None, acknowledge=None):
    url = f"{ROOT}/{phase_id}"
    if after is not None:
        url += f"?after={after}"
    if acknowledge is not None:
        url += f"?sequence={acknowledge}"
    data = json.dumps(submit).encode() if submit is not None else None
    with urlopen(Request(url, data=data, headers={"Content-Type": "application/json"},
                         method="DELETE" if acknowledge is not None else None), timeout=3) as response:
        return json.load(response)


def transfer(path, run_id, phase_id, transform, summarize, *, submit=None, allowance=20, recovered=False):
    """Deliver ordered pages; an identical submission is safe to retry after disconnect."""
    cursor, finished, chain_hash = read_checkpoint(path, phase_id)
    if finished:
        return None
    deadline = monotonic() + allowance
    started = monotonic()
    if submit is not None:
        submit = {**submit, "observation_deadline": time() + submit["budget"]}
    while monotonic() < deadline:
        try:
            if submit is not None:
                request(phase_id, submit=submit)
                submit = None
            page = request(phase_id, after=cursor)
        except HTTPError as error:
            if error.code == 404 and submit is None:
                raise
            if error.code < 500:
                raise
            sleep(0.1)
            continue
        except (OSError, HTTPTransportError):
            sleep(0.1)
            continue
        observations = page["events"]
        end = cursor + len(observations)
        if (any(item["sequence"] != expected for expected, item in enumerate(observations, cursor + 1))
                or not cursor <= end <= page["written"]):
            raise ValueError("Observation sequence is incomplete")
        events = [{**transform(item["event"]), "delivery_id": phase_id,
                   "delivery_sequence": item["sequence"]} for item in observations]
        for item in observations:
            chain_hash = extend(chain_hash, encode(item["event"]))
        result = page["result"]
        if result is not None:
            if end != page["written"]:
                raise ValueError("Summary precedes final observation")
            verified = (chain_hash == page["chain_hash"]
                        and extend(chain_hash, encode(result)) == page["summary_hash"])
            if not verified:
                result = {**result, "observation_delivery_incomplete": True,
                          "stop_reason": "OBSERVATION_CHECKSUM_MISMATCH"}
            events.append(summarize({**result, "observation_chain_hash": chain_hash,
                                     "observation_summary_hash": page["summary_hash"]},
                                    end, monotonic() - started))
            persist(path, run_id, phase_id, cursor, end, chain_hash, events, finished=True,
                    recovered=recovered, ack_pending=verified)
            if verified:
                acknowledge(path, phase_id, end)
            return events[-1]["result"]
        if events:
            persist(path, run_id, phase_id, cursor, end, chain_hash, events, recovered=recovered)
            cursor = end
        else:
            if end != page["written"]:
                raise ValueError("Runner is missing committed observations")
            sleep(0.05)
    raise TimeoutError("Observation transfer deadline exceeded")
