import asyncio
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from starlette.requests import ClientDisconnect

from app.archive import TemporaryResponse
from app.report_events import ReportEvents, write_document


class EventSnapshotTests(unittest.TestCase):
    def test_document_and_artifacts_see_the_same_ordered_snapshot(self):
        events = [{'stage': 'queued'}, {'stage': 'generation', 'code': 'x = "пример"'},
                  {'stage': 'check_result', 'result': {'input': ['а' * 70000]}}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.sqlite'
            with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
                writer.execute('PRAGMA journal_mode=WAL')
                writer.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, run_id TEXT, payload TEXT)')
                with writer:
                    for event in events:
                        writer.execute('INSERT INTO events(run_id,payload) VALUES (?,?)',
                                       ('example', json.dumps(event, ensure_ascii=False)))
                        writer.execute('INSERT INTO events(run_id,payload) VALUES (?,?)', ('other', '{}'))
                reader.execute('BEGIN')
                source = ReportEvents(reader, 'example')
                self.assertEqual(list(source), events)
                with writer:
                    writer.execute('INSERT INTO events(run_id,payload) VALUES (?,?)',
                                   ('example', '{"stage":"completed"}'))
                self.assertEqual(list(reversed(source)), events[::-1])
                self.assertEqual(source.for_report(), events)
                with patch('app.report_events.MAX_CACHED_BYTES', 1):
                    self.assertIs(source.for_report(), source)
                    self.assertEqual(list(source.for_report()), events)
                self.assertEqual(list(source.artifacts()), [(1, events[1]['code'].encode())])
                output = io.BytesIO()
                write_document(output, {'summary': {}, 'runs': [{'id': 'example'}, {'id': 'empty'}]},
                               'runs', reader)
                self.assertEqual(json.loads(output.getvalue()), {
                    'summary': {}, 'runs': [{'id': 'example', 'events': events}, {'id': 'empty', 'events': []}],
                })


class TemporaryResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_closes_the_temporary_file(self):
        response = TemporaryResponse(lambda output: output.write(b'x' * 70000), 'application/zip')

        async def send(message):
            if message['type'] == 'http.response.start':
                self.assertIn((b'content-length', b'70000'), message['headers'])
            elif message['type'] == 'http.response.body':
                self.assertLess(len(message['body']), 70000)
                raise OSError('Client disconnected')

        async def receive():
            await asyncio.Event().wait()

        with self.assertRaises(ClientDisconnect):
            await response({'type': 'http', 'asgi': {'spec_version': '2.4'}}, receive, send)
        self.assertTrue(response.file.closed)
