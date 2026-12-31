"""Serve readings to Wi-Fi Devboards over HTTPS on a private network."""
from collections import Counter
from hmac import compare_digest
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import signal
import socket
import ssl
from threading import Lock, Thread
import time

from .protocol import DETAIL_HEADER, DETAIL_MODELS, READING, WAIT

DEFAULT_PORT = 8766
QUOTAS_PATH = "/v1/quotas"
HEALTH_PATH = "/healthz"
TOKEN = re.compile(r"[0-9a-f]{64}")

# A Devboard opens one short connection at a time. Behind Docker, several boards can share an address.
MAX_CONNECTIONS = 16
MAX_CONNECTIONS_PER_ADDRESS = 8
# For one read or write, then for the whole exchange.
CLIENT_TIMEOUT_SECONDS = 5
CLIENT_DEADLINE_SECONDS = 12
# The same problem of the same client is not printed again before this delay.
REPORT_SECONDS = 600
MAX_REPORTS = 64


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
            self.server.report(self.client_address[0], "sent a wrong token")
            self.reply(401, b"Unauthorized\n")
            return

        cache = self.server.cache
        if cache.claim():
            Thread(target=cache.refresh, daemon=True).start()
        answer = cache.answer(self.headers.get(DETAIL_HEADER) == DETAIL_MODELS) or WAIT
        self.reply(200 if READING.fullmatch(answer) else 503, answer)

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
    # server_close() must not wait for a slow client.
    block_on_close = False

    def __init__(self, address, tls, token, cache, output=None):
        self.tls = tls
        self.token = token
        self.cache = cache
        self._output = output or (lambda message: None)
        self._lock = Lock()
        self._clients = {}  # Accepted socket -> [address, deadline, TLS socket once wrapped]
        self._reports = {}
        super().__init__(address, QuotaHandler)

    def verify_request(self, request, client_address):
        """Refuse a connection before any thread or TLS work when too many are open."""
        address = client_address[0]
        with self._lock:
            open_by_address = Counter(client[0] for client in self._clients.values())
            accepted = (
                len(self._clients) < MAX_CONNECTIONS
                and open_by_address[address] < MAX_CONNECTIONS_PER_ADDRESS
            )
            if accepted:
                deadline = time.monotonic() + CLIENT_DEADLINE_SECONDS
                self._clients[request] = [address, deadline, request]
        if not accepted:
            self.report(address, "opened too many connections")
        return accepted

    def finish_request(self, request, client_address):
        # The TLS handshake runs in the client's thread: a slow client delays nobody else.
        request.settimeout(CLIENT_TIMEOUT_SECONDS)
        with self.tls.wrap_socket(
            request, server_side=True, do_handshake_on_connect=False
        ) as secure:
            with self._lock:
                self._clients[request][2] = secure
            try:
                secure.do_handshake()
            except ssl.SSLError as error:
                if "alert" in str(error).lower():
                    # The client read the certificate and said no.
                    self.report(client_address[0], "refused the certificate: check ca.crt and the "
                                                   "address, or update the Devboard firmware")
                raise
            super().finish_request(secure, client_address)
            try:
                secure.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def shutdown_request(self, request):
        with self._lock:
            self._clients.pop(request, None)
        super().shutdown_request(request)

    def service_actions(self):
        """Called twice a second: cut the clients that keep a connection open too long."""
        now = time.monotonic()
        with self._lock:
            overdue = [client[2] for client in self._clients.values() if now >= client[1]]
        for connection in overdue:
            try:
                # Not SSLSocket.shutdown(), which would also drop the TLS state in use.
                socket.socket.shutdown(connection, socket.SHUT_RDWR)
            except OSError:
                pass

    def report(self, address, problem):
        """Print a client problem once in a while. Never what the client sent."""
        now = time.monotonic()
        with self._lock:
            if now < self._reports.get((address, problem), 0):
                return
            self._reports = {key: end for key, end in self._reports.items() if end > now}
            if len(self._reports) >= MAX_REPORTS:
                return
            self._reports[address, problem] = now + REPORT_SECONDS
        self._output(f"Client {address} {problem}")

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

    def output(message):
        print(message, flush=True)

    token, tls = load_token(config), load_tls(config)
    signal.signal(signal.SIGTERM, terminate)
    with QuotaServer((bind, port), tls, token, cache, output) as server:
        output(f"Relay listening on https://{bind}:{server.server_port}{QUOTAS_PATH}")
        server.serve_forever()


def healthy(config, port):
    """Ask the relay of this computer whether it runs, and check that it uses this certificate."""
    context = ssl.create_default_context(cafile=str(config / "ca.crt"))
    # The certificate carries the name of the server on the network, not 127.0.0.1.
    context.check_hostname = False
    connection = HTTPSConnection("127.0.0.1", port, timeout=4, context=context)
    try:
        connection.request("GET", HEALTH_PATH)
        return connection.getresponse().status == 200
    except (HTTPException, OSError):
        return False
    finally:
        connection.close()
