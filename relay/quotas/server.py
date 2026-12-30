"""Serve readings to Wi-Fi Devboards over HTTPS on a private network."""
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import signal
import socket
import ssl
from threading import Thread

from .protocol import WAIT

DEFAULT_PORT = 8766
QUOTAS_PATH = "/v1/quotas"
HEALTH_PATH = "/healthz"
CLIENT_TIMEOUT_SECONDS = 5
TOKEN = re.compile(r"[0-9a-f]{64}")


class QuotaHandler(BaseHTTPRequestHandler):
    server_version = "ClaudeQuotas"
    sys_version = ""

    def do_GET(self):
        if self.path == HEALTH_PATH:
            # Says that the relay runs, nothing about the account.
            self.reply(200, b"ok\n")
            return
        if self.path != QUOTAS_PATH:
            self.reply(404, b"Not found\n")
            return
        expected = f"Bearer {self.server.token}".encode("ascii")
        supplied = self.headers.get("Authorization", "").encode("latin-1", "replace")
        if not compare_digest(supplied, expected):
            self.reply(401, b"Unauthorized\n")
            return

        cache = self.server.cache
        if cache.claim():
            Thread(target=cache.refresh, daemon=True).start()
        line = cache.line() or WAIT
        self.reply(200 if line[4:5] in (b"R", b"D") else 503, line)

    def reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep requests and readings out of the logs."""


class QuotaServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, tls, token, cache):
        self.tls = tls
        self.token = token
        self.cache = cache
        super().__init__(address, QuotaHandler)

    def finish_request(self, request, client_address):
        # The TLS handshake runs in the client's thread: a slow client delays nobody else.
        request.settimeout(CLIENT_TIMEOUT_SECONDS)
        with self.tls.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)
            try:
                secure.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def handle_error(self, request, client_address):
        """Port scans and dropped connections are not worth a log line."""


def load_token(config):
    token = (config / "token").read_text().strip()
    if not TOKEN.fullmatch(token):
        raise ValueError(f"{config / 'token'} does not contain a relay token")
    return token


def load_tls(config):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(config / "server.crt", config / "server.key")
    return tls


def run(cache, bind, port, config):
    def terminate(_signal, _frame):
        raise KeyboardInterrupt

    token, tls = load_token(config), load_tls(config)
    signal.signal(signal.SIGTERM, terminate)
    with QuotaServer((bind, port), tls, token, cache) as server:
        print(f"Relay listening on https://{bind}:{server.server_port}{QUOTAS_PATH}", flush=True)
        server.serve_forever()
