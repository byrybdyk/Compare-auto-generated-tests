"""Runner-owned spool for observations pending import into the experiment database."""

import json
import sqlite3
from contextlib import closing

from app.observation_integrity import EMPTY, encode, extend


PAGE_EVENTS = 256
PAGE_BYTES = 2 * 1024 * 1024
MAX_PENDING_BYTES = 256 * 1024 * 1024


class ObservationJournal:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS phases (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, request_hash TEXT NOT NULL,
                    written INTEGER NOT NULL DEFAULT 0, pending_bytes INTEGER NOT NULL DEFAULT 0,
                    result TEXT, chain_hash TEXT NOT NULL, summary_hash TEXT
                );
                CREATE TABLE IF NOT EXISTS observations (
                    phase_id TEXT NOT NULL, sequence INTEGER NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY (phase_id, sequence)
                ) WITHOUT ROWID;
            """)

    def start(self, phase_id, run_id, request_hash):
        with closing(sqlite3.connect(self.path)) as db, db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO phases (id,run_id,request_hash,chain_hash) VALUES (?,?,?,?)",
                (phase_id, run_id, request_hash, EMPTY),
            ).rowcount
            actual = db.execute("SELECT run_id,request_hash FROM phases WHERE id=?", (phase_id,)).fetchone()
            if actual != (run_id, request_hash):
                raise ValueError("Phase ID already belongs to a different request")
            return bool(inserted)

    def append(self, phase_id, events):
        payloads = [encode(event) for event in events]
        size = sum(map(len, payloads))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT SUM(pending_bytes) FROM phases").fetchone()[0] or 0
            if pending + size > MAX_PENDING_BYTES:
                raise OSError("Runner observation journal capacity exceeded")
            row = db.execute("SELECT written,chain_hash FROM phases WHERE id=? AND result IS NULL",
                             (phase_id,)).fetchone()
            if row is None:
                raise ValueError("Unknown or finished phase")
            cursor, chain_hash = row
            for payload in payloads:
                chain_hash = extend(chain_hash, payload)
            db.executemany("INSERT INTO observations VALUES (?,?,?)",
                           ((phase_id, sequence, payload)
                            for sequence, payload in enumerate(payloads, cursor + 1)))
            db.execute("UPDATE phases SET written=?,pending_bytes=pending_bytes+?,chain_hash=? WHERE id=?",
                       (cursor + len(payloads), size, chain_hash, phase_id))

    def finish(self, phase_id, result):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT chain_hash FROM phases WHERE id=? AND result IS NULL",
                             (phase_id,)).fetchone()
            if row:
                payload = encode(result)
                db.execute("UPDATE phases SET result=?,summary_hash=? WHERE id=?",
                           (payload, extend(row[0], payload), phase_id))

    def interrupt_abandoned(self):
        result = encode({
            "status": "INFRASTRUCTURE_ERROR", "stop_reason": "RUNNER_INTERRUPTED",
            "observation_delivery_incomplete": True,
        })
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            abandoned = list(db.execute("SELECT id,chain_hash FROM phases WHERE result IS NULL"))
            db.executemany("UPDATE phases SET result=?,summary_hash=? WHERE id=?",
                           ((result, extend(chain_hash, result), phase_id) for phase_id, chain_hash in abandoned))

    def abandoned_runs(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [row[0] for row in db.execute("SELECT DISTINCT run_id FROM phases WHERE result IS NULL")]

    def read(self, phase_id, after):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT written,result,chain_hash,summary_hash FROM phases WHERE id=?",
                             (phase_id,)).fetchone()
            if row is None:
                raise KeyError(phase_id)
            written, result, chain_hash, summary_hash = row
            events = []
            size = 0
            for sequence, payload in db.execute(
                """SELECT sequence,payload FROM observations WHERE phase_id=? AND sequence>?
                   ORDER BY sequence LIMIT ?""", (phase_id, after, PAGE_EVENTS)
            ):
                size += len(payload)
                if events and size > PAGE_BYTES:
                    break
                events.append({"sequence": sequence, "event": json.loads(payload)})
            delivered = events[-1]["sequence"] if events else after
            summary = json.loads(result) if result is not None and delivered == written else None
            return {"events": events, "written": written, "chain_hash": chain_hash,
                    "summary_hash": summary_hash if summary is not None else None,
                    "result": summary}

    def acknowledge(self, phase_id, sequence):
        """Purge only after the Worker has durably saved the final batch and summary."""
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute(
                "UPDATE phases SET pending_bytes=0 WHERE id=? AND written=? AND result IS NOT NULL",
                (phase_id, sequence),
            ).rowcount
            if changed:
                db.execute("DELETE FROM observations WHERE phase_id=?", (phase_id,))
            return bool(changed)
