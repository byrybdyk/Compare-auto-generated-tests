"""Temporary loopback-only HTTPS fixture. It cannot start a generation."""

import argparse
import ssl
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/readyz":
            self.send_error(404)
        elif self.headers.get("Authorization") != "Bearer synthetic-admission-probe":
            self.send_error(401)
        else:
            body = b'{"status":"ready","fixture":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *_args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("certificate")
    parser.add_argument("key")
    parser.add_argument("--port", type=int, default=18443)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be positive")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(args.certificate, args.key)
    with HTTPServer(("127.0.0.1", args.port), HealthHandler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        print("WSL HTTPS readiness fixture listening on loopback.", flush=True)
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            server.timeout = min(1, deadline - time.monotonic())
            server.handle_request()


if __name__ == "__main__":
    main()
