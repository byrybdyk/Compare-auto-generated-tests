"""Reiterate one run's events inside the caller's SQLite read snapshot."""

import json
from contextlib import closing

from app.archive import CHUNK_SIZE, write_json

MAX_CACHED_BYTES = 96 * 1024 * 1024
MAX_CACHED_EVENTS = 100_000


class ReportEvents:
    def __init__(self, db, run_id):
        self.db = db
        self.run_id = run_id

    def __iter__(self):
        for payload, in self.db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id', (self.run_id,)):
            yield json.loads(payload)

    def __reversed__(self):
        for payload, in self.db.execute('SELECT payload FROM events WHERE run_id=? ORDER BY id DESC', (self.run_id,)):
            yield json.loads(payload)

    def for_report(self):
        # The existing analysis revisits the journal several times. Decode one
        # bounded run once when possible, and use indexed cursors for larger runs.
        remaining = MAX_CACHED_BYTES
        events = []
        with closing(self.db.execute('SELECT CAST(payload AS BLOB) FROM events WHERE run_id=? ORDER BY id',
                                     (self.run_id,))) as rows:
            for payload, in rows:
                remaining -= len(payload)
                if remaining < 0 or len(events) == MAX_CACHED_EVENTS:
                    return self
                events.append(json.loads(payload))
        return events

    def write_json(self, output):
        rows = self.db.execute('SELECT CAST(payload AS BLOB), json_valid(payload) '
                               'FROM events WHERE run_id=? ORDER BY id', (self.run_id,))
        buffer = bytearray(b'[')
        for index, (payload, valid) in enumerate(rows):
            if not valid:
                # The HTTP report and ZIP have always required strict JSON.
                raise ValueError(f'Invalid JSON in event {index} of run {self.run_id}')
            if index:
                buffer.extend(b',')
            buffer.extend(payload)
            if len(buffer) >= CHUNK_SIZE:
                output.write(buffer)
                buffer.clear()
        buffer.extend(b']')
        output.write(buffer)

    def artifacts(self):
        rows = self.db.execute("SELECT json_extract(payload, '$.code') "
                               "FROM events WHERE run_id=? ORDER BY id", (self.run_id,))
        for index, (code,) in enumerate(rows):
            if code is not None:
                yield index, code.encode()


def write_document(output, document, runs_key, db):
    """Write the document with each run's events read from SQLite in order."""
    output.write(b'{')
    for key, value in document.items():
        if key == runs_key:
            continue
        write_json(output, key)
        output.write(b':')
        write_json(output, value)
        output.write(b',')
    write_json(output, runs_key)
    output.write(b':[')
    for index, run in enumerate(document[runs_key]):
        if index:
            output.write(b',')
        output.write(b'{')
        for key, value in run.items():
            write_json(output, key)
            output.write(b':')
            write_json(output, value)
            output.write(b',')
        output.write(b'"events":')
        ReportEvents(db, run['id']).write_json(output)
        output.write(b'}')
    output.write(b']}')
