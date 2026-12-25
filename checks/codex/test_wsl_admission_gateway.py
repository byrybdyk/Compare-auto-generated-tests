import sys
import unittest
import threading
from time import monotonic
import json
import subprocess
import os
import signal
from uuid import uuid4
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from types import SimpleNamespace

from wsl_admission_gateway import Handler, Job, MAX_BODY, MAX_EVENTS_BYTES, parse_request, readiness_result


class GatewayRequestTests(unittest.TestCase):
    def test_full_request_byte_budget(self):
        class FixtureHandler(Handler):
            def start_job(self, request, command, **kwargs):
                self.reply(201, {'context': request['context']})

        with ThreadingHTTPServer(('127.0.0.1', 0), FixtureHandler) as server:
            server.token = b'synthetic-local-token'
            server.command = []
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                body = {'context': '', 'requirements': 'synthetic', 'budget_ms': 100}
                overhead = len(json.dumps(body).encode())
                base = f'http://127.0.0.1:{server.server_port}/v1/generations'
                for offset in (-1, 0, 1):
                    with self.subTest(offset=offset):
                        body['context'] = 'x' * (MAX_BODY - overhead + offset)
                        request = Request(base, data=json.dumps(body).encode(), headers={
                            'Authorization': 'Bearer synthetic-local-token', 'Content-Type': 'application/json',
                        })
                        if offset <= 0:
                            with urlopen(request, timeout=2) as response:
                                self.assertEqual(json.load(response)['context'], body['context'])
                        else:
                            with self.assertRaises(HTTPError) as error:
                                urlopen(request, timeout=2)
                            with error.exception as response:
                                self.assertEqual(response.code, 400)
                                self.assertEqual(json.load(response), {'code': 'INVALID_REQUEST'})
            finally:
                server.shutdown()

    def test_event_budget_applies_to_the_sum_including_terminal_answer(self):
        started = {'type': 'started', 'model': 'gpt-6.2-sol'}
        delta = {'type': 'delta', 'text': 'x' * 4096}
        completed = {'type': 'completed', 'result': {'answer': ''}}
        overhead = sum(len((json.dumps(event) + '\n').encode()) for event in (started, delta, completed))
        for offset in (-1, 0, 1):
            with self.subTest(offset=offset):
                final = {'type': 'completed', 'result': {'answer': 'y' * (MAX_EVENTS_BYTES - overhead + offset)}}
                command = [sys.executable, '-c',
                           'import json,sys; sys.stdin.readline(); '
                           'print(sys.argv[1]); print(sys.argv[2]); '
                           'print(json.dumps({"type":"completed","result":{"answer":"y"*int(sys.argv[3])}}))',
                           json.dumps(started), json.dumps(delta), str(len(final['result']['answer']))]
                job = Job({'budget_ms': 5000}, command)
                expected = final if offset <= 0 else {'type': 'error', 'code': 'RESULT_TOO_LARGE'}
                self.assertEqual(list(job.stream()), [started, delta, expected])

    def test_retry_reopens_active_device_login_without_starting_another_job(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.token = b'synthetic-local-token'
        server.lock = threading.Lock()
        server.login_command = ['login-fixture']
        server.cancelled_ids = set()
        server.used_ids = set()
        server.job = SimpleNamespace(id=uuid4().hex, finished=False, terminal=False, is_login=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            request = Request(f'http://127.0.0.1:{server.server_port}/v1/login', data=b'{}',
                              headers={'Authorization': 'Bearer synthetic-local-token'})
            with urlopen(request, timeout=2) as response:
                self.assertEqual(json.load(response), {'id': server.job.id})
        finally:
            server.shutdown()
            server.server_close()

    def test_precreation_cancellation_blocks_a_late_generation_request(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.token = b'synthetic-local-token'
        server.lock = threading.Lock()
        server.job = None
        server.command = ['not-a-process']
        server.login_command = ['not-a-process-either']
        server.cancelled_ids = set()
        server.used_ids = set()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        identifier = uuid4().hex
        base = f'http://127.0.0.1:{server.server_port}'
        headers = {'Authorization': 'Bearer synthetic-local-token', 'Content-Type': 'application/json'}
        try:
            with urlopen(Request(base + f'/v1/generations/{identifier}/interrupt', data=b'{}', headers=headers), timeout=2) as response:
                self.assertTrue(json.load(response)['accepted'])
            request = Request(base + '/v1/generations', data=json.dumps({
                'context': 'synthetic', 'requirements': 'synthetic', 'budget_ms': 1000, 'generation_id': identifier,
            }).encode(), headers=headers)
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=2)
            self.assertEqual(error.exception.code, 409)
            self.assertEqual(json.load(error.exception)['code'], 'CANCELLED')
        finally:
            server.shutdown()
            server.server_close()

    def test_preallocated_generation_id_is_control_metadata_not_model_input(self):
        identifier = uuid4().hex
        parsed = parse_request(json.dumps({'context': 'synthetic', 'requirements': 'synthetic',
                                           'budget_ms': 1000, 'generation_id': identifier}).encode())
        job = Job(parsed, [sys.executable, '-c', 'import sys,json; d=json.loads(sys.stdin.readline()); assert "generation_id" not in d'])
        self.assertEqual(job.id, identifier)
        list(job.stream())
        with job.lock:
            self.assertTrue(job.lock.wait_for(lambda: job.finished, timeout=3))
        self.assertEqual(job.process.returncode, 0)

    def test_lost_job_id_reconciles_only_the_owned_process_group(self):
        command = [sys.executable, '-c', 'import time; time.sleep(30)']
        owned = subprocess.Popen(command, start_new_session=True)
        unrelated = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(31)'], start_new_session=True)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.token = b'synthetic-local-token'
        server.lock = threading.Lock()
        server.job = None
        server.command = command
        server.login_command = ['not-a-process']
        threading.Thread(target=server.serve_forever, daemon=True).start()
        identifier = uuid4().hex
        base = f'http://127.0.0.1:{server.server_port}/v1/generations/{identifier}'
        headers = {'Authorization': 'Bearer synthetic-local-token'}
        try:
            with urlopen(Request(base + '/state', headers=headers), timeout=2) as response:
                self.assertFalse(json.load(response)['finished'])
            with urlopen(Request(base + '/interrupt', data=b'{}', headers=headers), timeout=2) as response:
                self.assertTrue(json.load(response)['accepted'])
            owned.wait(timeout=2)
            with urlopen(Request(base + '/state', headers=headers), timeout=2) as response:
                self.assertTrue(json.load(response)['finished'])
            self.assertIsNone(unrelated.poll())
        finally:
            for process in (owned, unrelated):
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
            server.shutdown()
            server.server_close()

    def test_authenticated_job_state_distinguishes_terminal_from_finished(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.token = b'synthetic-local-token'
        server.lock = threading.Lock()
        server.job = object.__new__(Job)
        server.job.id = 'a' * 32
        server.job.lock = threading.Condition()
        server.job.started = server.job.terminal = server.job.dispatch_possible = True
        server.job.finished = False
        server.job.final_state = None
        server.job.created = monotonic()
        server.job.events = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            request = Request(f'http://127.0.0.1:{server.server_port}/v1/generations/{server.job.id}/state',
                              headers={'Authorization': 'Bearer synthetic-local-token'})
            with urlopen(request, timeout=2) as response:
                state = json.load(response)
            self.assertTrue(state['terminal'])
            self.assertFalse(state['finished'])
            server.job.finished = True
            with urlopen(request, timeout=2) as response:
                self.assertTrue(json.load(response)['finished'])
        finally:
            server.shutdown()
            server.server_close()

    def test_preserves_only_admitted_text_and_duration(self):
        raw = b'{"context":"synthetic input","requirements":"describe it","budget_ms":1000}'
        self.assertEqual(parse_request(raw), {
            "context": "synthetic input", "requirements": "describe it", "budget_ms": 1000,
        })

    def test_rejects_provider_model_paths_and_extra_inputs(self):
        for key in ("model", "provider", "cwd", "fixed", "patch"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_request(
                    b'{"context":"a","requirements":"b","budget_ms":1000,"'
                    + key.encode() + b'":"not allowed"}'
                )

    def test_rejects_invalid_budget_and_empty_context(self):
        for raw in (
            b'{"context":"a","requirements":"b","budget_ms":true}',
            b'{"context":"a","requirements":"b","budget_ms":2147483648}',
            b'{"context":"","requirements":"b","budget_ms":1000}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_request(raw)

    def test_supervisor_bounds_deadline_during_startup(self):
        job = Job({"budget_ms": 100}, [sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertEqual(list(job.stream()), [{"type": "error", "code": "BUDGET_EXHAUSTED"}])
        with job.lock:
            self.assertTrue(job.lock.wait_for(lambda: job.finished, timeout=3))

    def test_readiness_reports_auth_required_and_service_failure_separately(self):
        self.assertEqual(readiness_result(1, '{"type":"error","code":"AUTH_REQUIRED"}'),
                         (503, {"code": "AUTH_REQUIRED"}))
        self.assertEqual(readiness_result(1, "unable to start"),
                         (503, {"code": "SERVICE_UNAVAILABLE"}))
        self.assertEqual(readiness_result(0, '{"type":"ready","model":"gpt-6.2-sol"}'),
                         (200, {"status": "ready", "model": "gpt-6.2-sol"}))
