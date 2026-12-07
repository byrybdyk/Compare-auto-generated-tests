"""A controlled HTTPS gateway that serves readiness only."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import ssl


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/readyz':
            return self.send_error(404)
        if self.headers.get('Authorization') != 'Bearer isolated-provider-fixture-token-2026':
            return self.send_error(401)
        auth_required = Path('/fixture/tls/auth-required').exists()
        payload = (b'{"code":"AUTH_REQUIRED"}' if auth_required
                   else b'{"status":"ready","model":"gpt-6.2-sol"}')
        self.send_response(401 if auth_required else 200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == '__main__':
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain('/fixture/tls/ca.pem', '/fixture/tls/key.pem')
    with HTTPServer(('0.0.0.0', 8443), Handler) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.serve_forever()
