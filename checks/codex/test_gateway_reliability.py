import json
import sqlite3
import sys
import threading
import unittest
from contextlib import closing, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from wsl_admission_gateway import Gateway, Job


class PlainTestGateway(Gateway):
    process_request_thread = ThreadingHTTPServer.process_request_thread


@contextmanager
def running_gateway(command, path):
    with PlainTestGateway(('127.0.0.1', 0), b'local-fixture', command, [], [], None, path) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def request(route, data=None):
            return urlopen(Request(f'http://127.0.0.1:{server.server_port}/v1/generations{route}',
                                   data=None if data is None else json.dumps(data).encode(),
                                   headers={'Authorization': 'Bearer local-fixture', 'Content-Type': 'application/json'}),
                           timeout=3)

        try:
            yield request
        finally:
            server.shutdown()
            thread.join()


class ReliabilityTests(unittest.TestCase):
    def test_terminal_stream_waits_for_slot_release(self):
        job = Job({'budget_ms': 5000}, [
            sys.executable, '-c',
            'import sys,time; sys.stdin.readline(); print(\'{"type":"completed"}\', flush=True); time.sleep(.15)',
        ])
        stream = job.stream()
        event = next(stream)
        self.assertTrue(job.finished)
        self.assertEqual(event['type'], 'completed')
        self.assertEqual(list(stream), [])

    def test_sequential_jobs_and_preflight_proof_survive_gateway_restart(self):
        preflight = {'type': 'error', 'code': 'PREFLIGHT_RPC_FAILED', 'rpc': 'model/list', 'failure': 'timeout'}
        command = [sys.executable, '-c', 'import json,sys,time; body=json.loads(sys.stdin.readline()); '
                   'print(sys.argv[1] if body["context"] == "timeout" else \'{"type":"completed"}\', flush=True); '
                   'time.sleep(.15)', json.dumps(preflight)]
        first, second, pending = (uuid4().hex for _ in range(3))

        def payload(identifier, context):
            return {'generation_id': identifier, 'context': context, 'requirements': 'fixture', 'budget_ms': 2000}

        with TemporaryDirectory() as output:
            path = Path(output) / 'admissions.sqlite'
            with running_gateway(command, path) as request:
                with request('', payload(first, 'timeout')) as reply:
                    self.assertEqual(reply.status, 201)
                with request(f'/{first}/events') as reply:
                    self.assertEqual([json.loads(line) for line in reply], [preflight])
                with request('', payload(second, 'success')) as reply:
                    self.assertEqual(reply.status, 201)
                with request(f'/{second}/events') as reply:
                    self.assertEqual([json.loads(line) for line in reply], [{'type': 'completed'}])

            # A Gateway crash between dispatch and final-state persistence can leave only the admission record.
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('INSERT INTO admissions VALUES (?,?)', (pending, json.dumps({'id': pending})))
            with running_gateway(command, path) as request:
                with request(f'/{first}/state') as reply:
                    state = json.load(reply)
                    self.assertEqual(state['dispatch'], 'not_sent')
                    self.assertEqual(state['rpc'], 'model/list')
                    self.assertTrue(state['finished'])
                with request(f'/{pending}/state') as reply:
                    state = json.load(reply)
                    self.assertEqual(state['id'], pending)
                    self.assertTrue(state['reconciled'])
                    self.assertNotEqual(state.get('dispatch'), 'not_sent')
                for identifier in (first, pending):
                    with self.assertRaises(HTTPError) as error:
                        request('', payload(identifier, 'timeout'))
                    with error.exception as reply:
                        self.assertEqual(reply.status, 409)
                        self.assertEqual(json.load(reply)['code'], 'DUPLICATE_GENERATION')
