"""WSL admission-only HTTPS façade for one isolated Codex generation at a time."""

import argparse
import hmac
import json
import os
import signal
import socket
import ssl
import subprocess
import threading
import time
import uuid
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIELDS = {"context", "requirements", "budget_ms"}
MAX_BODY = 32768
MAX_EVENTS_BYTES = 262144


def owned_job_groups(commands):
    """Find only this profile's isolated process-group leaders, never readiness commands."""
    groups = {}
    for entry in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            arguments = entry.read_bytes().decode().rstrip('\0').split('\0')
            pid = int(entry.parent.name)
            if arguments not in commands or entry.stat().st_uid != os.getuid() or os.getpgid(pid) != pid:
                continue
            groups[pid] = (entry.parent / 'stat').read_text().rsplit(')', 1)[1].split()[19]
        except (OSError, UnicodeError, IndexError):
            continue
    return groups


def pending_gateway_forks():
    """A gateway crash may occur between fork and exec of its isolated wrapper."""
    current = Path('/proc/self/cmdline').read_bytes()
    for entry in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            if int(entry.parent.name) != os.getpid() and entry.stat().st_uid == os.getuid() and entry.read_bytes() == current:
                return True
        except OSError:
            continue
    return False


def readiness_result(returncode, diagnostic):
    for line in reversed(diagnostic.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if returncode == 0 and event == {"type": "ready", "model": "gpt-6.2-sol"}:
            return 200, {"status": "ready", "model": "gpt-6.2-sol"}
        if isinstance(event, dict) and event.get("code") in {"AUTH_REQUIRED", "MODEL_MISMATCH"}:
            return 503, {"code": event["code"]}
    return 503, {"code": "SERVICE_UNAVAILABLE"}


def parse_request(raw):
    def unique_pairs(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate field")
        return result

    data = json.loads(raw, object_pairs_hook=unique_pairs)
    if not isinstance(data, dict) or not FIELDS <= set(data) or set(data) - FIELDS - {'generation_id'}:
        raise ValueError("Invalid request fields")
    if 'generation_id' in data and (not isinstance(data['generation_id'], str) or not re.fullmatch('[a-f0-9]{32}', data['generation_id'])):
        raise ValueError('Invalid generation identifier')
    for key in ("context", "requirements"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError("Expected non-empty text")
    budget = data["budget_ms"]
    if type(budget) is not int or not 100 <= budget <= 2_147_483_647:
        raise ValueError("Budget out of range")
    return data


class Job:
    def __init__(self, request, command):
        request = dict(request)
        self.id = request.pop('generation_id', uuid.uuid4().hex)
        self.events = []
        self.lock = threading.Condition()
        self.finished = False
        self.terminal = False
        self.started = False
        self.cancelled = False
        self.bytes = 0
        request = {**request, "deadline_unix_ms": int(time.time() * 1000) + request["budget_ms"]}
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                        start_new_session=True)
        self.deadline = threading.Timer(request["budget_ms"] / 1000, self.expire)
        self.deadline.daemon = True
        self.deadline.start()
        threading.Thread(target=self.read, args=(request,), daemon=True).start()

    def stop(self):
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def expire(self):
        with self.lock:
            if not self.terminal:
                self.events.append({"type": "error", "code": "BUDGET_EXHAUSTED"})
                self.terminal = True
                self.lock.notify_all()
        if self.started:
            try:
                self.process.stdin.write('{"cancel":true}\n')
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                self.process.wait(timeout=2)
                return
            except subprocess.TimeoutExpired:
                pass
        self.stop()

    def read(self, request):
        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()
            for line in self.process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("type") not in {
                    "started", "delta", "completed", "interrupted", "error", "device_code",
                }:
                    continue
                with self.lock:
                    if self.terminal:
                        continue
                    self.bytes += len(line.encode())
                    if self.bytes > MAX_EVENTS_BYTES:
                        self.events.append({"type": "error", "code": "RESULT_TOO_LARGE"})
                        self.terminal = True
                        self.lock.notify_all()
                        self.stop()
                        break
                    self.events.append(event)
                    self.started |= event["type"] == "started"
                    self.terminal = event["type"] in {"completed", "interrupted", "error"}
                    self.lock.notify_all()
        except (OSError, UnicodeError):
            pass
        finally:
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.stop()
                self.process.wait()
            self.deadline.cancel()
            self.process.stdin.close()
            self.process.stdout.close()
            with self.lock:
                if not self.terminal:
                    self.events.append({"type": "error", "code": "PROVIDER_UNAVAILABLE"})
                self.finished = True
                self.lock.notify_all()

    def cancel(self):
        with self.lock:
            if self.finished or self.terminal:
                return False
            if self.cancelled:
                return True
            self.cancelled = True
            if not self.started:
                self.stop()
                return True
        try:
            self.process.stdin.write('{"cancel":true}\n')
            self.process.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def stream(self):
        offset = 0
        while True:
            with self.lock:
                self.lock.wait_for(lambda: offset < len(self.events) or self.finished or self.terminal)
                chunk = self.events[offset:]
                offset += len(chunk)
                finished = self.finished or self.terminal
            yield from chunk
            if finished:
                return


class Gateway(ThreadingHTTPServer):
    def __init__(self, address, token, command, status_command, login_command, tls):
        super().__init__(address, Handler)
        self.token = token
        self.command = command
        self.status_command = status_command
        self.login_command = login_command
        self.tls = tls
        self.lock = threading.Lock()
        self.readiness = threading.Lock()
        self.job = None
        self.reconciling_groups = {}
        self.cancelled_ids = set()
        self.used_ids = set()

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(5)
            request = self.tls.wrap_socket(request, server_side=True)
            request.settimeout(20)
        except (OSError, ssl.SSLError):
            request.close()
            return
        super().process_request_thread(request, client_address)

    def server_close(self):
        if self.job and not self.job.finished:
            self.job.stop()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorize(self):
        value = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(value, b"Bearer " + self.server.token):
            self.reply(401, {"code": "UNAUTHORIZED"})
            return False
        return True

    def job_at(self, suffix):
        with self.server.lock:
            job = self.server.job
        if job and self.path == f"/v1/generations/{job.id}/{suffix}":
            return job
        self.reply(404, {"code": "NOT_FOUND"})
        return None

    def reconcile_unknown(self, suffix, stop=False):
        match = re.fullmatch(r'/v1/generations/([a-f0-9]{32})/' + suffix, self.path)
        if not match:
            return False
        with self.server.lock:
            current = self.server.job
            if current and (current.id == match[1] or not current.finished):
                return False
            commands = [self.server.command, self.server.login_command]
            groups = owned_job_groups(commands)
            pending = getattr(self.server, 'reconciling_groups', {})
            self.server.reconciling_groups = pending
            for pid in list(pending):
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    del pending[pid]
            if stop:
                verified = owned_job_groups(commands)
                for pid, started in groups.items():
                    if verified.get(pid) == started:
                        try:
                            os.killpg(pid, signal.SIGKILL)
                            pending[pid] = started
                        except ProcessLookupError:
                            pass
                self.reply(202, {'accepted': True})
            else:
                active = bool(groups or pending or pending_gateway_forks())
                self.reply(200, {'id': match[1], 'started': active,
                                 'terminal': not active, 'finished': not active, 'reconciled': True})
        return True

    def do_GET(self):
        if not self.authorize():
            return
        if self.path == "/readyz":
            if not self.server.readiness.acquire(blocking=False):
                self.reply(503, {"code": "READINESS_BUSY"})
                return
            try:
                result = subprocess.run(self.server.status_command, capture_output=True,
                                        text=True, timeout=12, check=False)
                self.reply(*readiness_result(result.returncode, result.stdout + result.stderr))
            except (OSError, subprocess.TimeoutExpired):
                self.reply(503, {"code": "SERVICE_UNAVAILABLE"})
            finally:
                self.server.readiness.release()
            return
        if self.path.endswith('/state'):
            if self.reconcile_unknown('state'):
                return
            job = self.job_at('state')
            if job:
                with job.lock:
                    self.reply(200, {'id': job.id, 'started': job.started,
                                     'terminal': job.terminal, 'finished': job.finished})
            return
        job = self.job_at("events")
        if not job:
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            for event in job.stream():
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            pass

    def do_POST(self):
        if not self.authorize():
            return
        if self.path == "/v1/login":
            self.start_job({"budget_ms": 300000}, self.server.login_command, login=True)
            return
        if self.path != "/v1/generations":
            match = re.fullmatch(r'/v1/generations/([a-f0-9]{32})/interrupt', self.path)
            if match:
                with self.server.lock:
                    if not hasattr(self.server, 'cancelled_ids'):
                        self.server.cancelled_ids = set()
                    self.server.cancelled_ids.add(match[1])
            if self.reconcile_unknown('interrupt', stop=True):
                return
            job = self.job_at("interrupt")
            if job:
                accepted = job.cancel()
                self.reply(202 if accepted else 409, {"accepted": accepted})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid body")
            request = parse_request(self.rfile.read(length))
        except (ValueError, OSError):
            self.reply(400, {"code": "INVALID_REQUEST"})
            return
        self.start_job(request, self.server.command)

    def start_job(self, request, command, *, login=False):
        with self.server.lock:
            identifier = request.get('generation_id')
            if identifier in self.server.cancelled_ids:
                self.reply(409, {'code': 'CANCELLED'})
                return
            if identifier in self.server.used_ids:
                self.reply(409, {'code': 'DUPLICATE_GENERATION'})
                return
            if self.server.job and not self.server.job.finished:
                if login and self.server.job.is_login and not self.server.job.terminal:
                    self.reply(200, {"id": self.server.job.id})
                else:
                    self.reply(409, {"code": "BUSY"})
                return
            try:
                job = Job(request, command)
            except OSError:
                self.reply(503, {"code": "SERVICE_UNAVAILABLE"})
                return
            job.is_login = login
            self.server.job = job
            self.server.used_ids.add(job.id)
        self.reply(201, {"id": job.id})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", required=True)
    parser.add_argument("--certificate", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--port", type=int, default=18443)
    args = parser.parse_args()
    token = args.token_file.read_bytes().strip()
    if len(token) < 32:
        parser.error("Use a random admission token of at least 32 bytes")
    wrapper = str(Path(__file__).with_name("run-strict-wsl-auth.sh"))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(args.certificate, args.key)
    with Gateway(("127.0.0.1", args.port), token,
                 ["sh", wrapper, "turn", args.staged],
                 ["sh", wrapper, "ready-rpc", args.staged],
                 ["sh", wrapper, "login-rpc", args.staged], context) as gateway:
        print("WSL admission gateway listening on loopback.", flush=True)
        gateway.serve_forever()


if __name__ == "__main__":
    main()
