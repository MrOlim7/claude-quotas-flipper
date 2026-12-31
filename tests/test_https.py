"""The Devboard firmware against the real relay, with the real network code of its framework.

HTTPClient, WiFiClientSecure and ssl_client come unchanged from the version of Arduino for ESP32
used by the firmware. Only Wi-Fi, storage and serial ports are simulated. Set MBEDTLS_DIR as in
test_certificate.py, and ARDUINO_ESP32_DIR:

    git clone --depth 1 --branch 2.0.17 https://github.com/espressif/arduino-esp32
"""
import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
from threading import Thread
import time
import unittest

from support import ROOT

from quotas.board import settings_line
from quotas.cache import QuotaCache
from quotas.certificates import generate
from quotas.protocol import Usage, Window
from quotas.server import QuotaServer, load_tls, load_token

ARDUINO = os.environ.get("ARDUINO_ESP32_DIR")
MBEDTLS = os.environ.get("MBEDTLS_DIR")

LIBRARIES = {
    "cores/esp32": (
        "WString.h", "WString.cpp", "Stream.h", "Stream.cpp", "Print.h", "Print.cpp", "Printable.h",
        "IPAddress.h", "IPAddress.cpp", "Client.h", "StreamString.h", "StreamString.cpp",
        "stdlib_noniso.h", "stdlib_noniso.c", "base64.h", "base64.cpp", "libb64",
    ),
    "libraries/WiFi/src": ("WiFiClient.h", "WiFiClient.cpp"),
    "libraries/HTTPClient/src": ("HTTPClient.h", "HTTPClient.cpp"),
    "libraries/WiFiClientSecure/src": (
        "WiFiClientSecure.h", "WiFiClientSecure.cpp", "ssl_client.h", "ssl_client.cpp",
        "esp_crt_bundle.h",
    ),
}


def build(folder):
    """Compile the firmware for this computer and return the program."""
    framework = Path(folder) / "framework"
    framework.mkdir()
    # Apart from the framework's own Arduino.h, which only compiles for the board.
    for source, names in LIBRARIES.items():
        for name in names:
            path = Path(ARDUINO) / source / name
            (shutil.copytree if path.is_dir() else shutil.copy)(path, framework / name)
    program = Path(folder) / "firmware"
    includes = ["-I", str(ROOT / "devboard/src"), "-I", str(ROOT / "tests/esp32"),
                "-isystem", str(framework), "-isystem", f"{MBEDTLS}/include"]
    jobs = []
    for source in (ROOT / "tests/test_https.cpp", *framework.rglob("*.c*")):
        command = ["cc"] if source.suffix == ".c" else ["c++", "-std=gnu++17"]
        flags = ["-Wall", "-Wextra", "-Werror"] if source.parent == ROOT / "tests" else ["-w"]
        output = Path(folder) / f"{source.stem}.o"
        jobs.append((output, subprocess.Popen(
            [*command, "-g", *flags, *includes, "-c", str(source), "-o", str(output)])))
    failed = [output.stem for output, job in jobs if job.wait()]
    if failed:
        raise RuntimeError(f"Not compiled: {', '.join(failed)}")
    library = Path(MBEDTLS) / "library"
    subprocess.run(["c++", *(str(output) for output, _ in jobs),
                    *(str(library / f"libmbed{name}.a") for name in ("tls", "x509", "crypto")),
                    "-o", str(program)], check=True)
    return str(program)


class CodexHandler(BaseHTTPRequestHandler):
    """Answers like the relay of Codex Quotas, and keeps what was asked."""

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers)))
        body = b"CQ1 R 27 7320 64 192300\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ClosingHandler(CodexHandler):
    """Reads nothing and leaves right after the handshake."""

    def handle(self):
        self.server.requests.append(None)


@unittest.skipUnless(ARDUINO and MBEDTLS, "needs ARDUINO_ESP32_DIR and MBEDTLS_DIR, see the top")
class HttpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        cls.program = build(cls.folder)
        cls.config = cls.create("relay", ["127.0.0.1", "localhost"])
        cls.stranger = cls.create("stranger", ["127.0.0.1", "localhost"])
        cls.token = load_token(cls.config)

    @classmethod
    def create(cls, name, hosts):
        generate(cls.folder / name, hosts)
        return cls.folder / name

    def start(self, server):
        """Run a server and count the connections it receives."""
        self.connections = 0
        accept = server.get_request

        def get_request():
            self.connections += 1
            return accept()

        server.get_request = get_request
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server.server_port

    def relay(self, token=None):
        now = time.time()
        week = now + 192300
        usage = Usage(Window(27, now + 7320), Window(64, week), (("Opus", Window(82, week)),))
        cache = QuotaCache(lambda: usage)
        self.assertTrue(cache.claim())
        cache.refresh()
        return self.start(
            QuotaServer(("127.0.0.1", 0), load_tls(self.config), token or self.token, cache))

    def simple_server(self, handler):
        server = HTTPServer(("127.0.0.1", 0), handler)
        server.requests = []
        server.socket = load_tls(self.config).wrap_socket(server.socket, server_side=True)
        return server, self.start(server)

    def settings(self, port, host="127.0.0.1", app=b"CLCFG ", ca=None):
        line = settings_line(f"https://{host}:{port}/v1/quotas", "Home", "private-password", self.token,
                             "pool.ntp.org", ((ca or self.config) / "ca.crt").read_text())
        return "usb " + (app + line[len(b"CLCFG "):]).decode().strip()

    def board(self, *lines):
        """Send these lines to a new board and return its answers."""
        result = subprocess.run([self.program], input="".join(f"{line}\n" for line in lines),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.log = result.stderr
        return [answer.replace("\r", "") for answer in result.stdout.split("\n\n")]

    def test_claude_by_address_and_by_name(self):
        for host in ("127.0.0.1", "localhost"):
            with self.subTest(host=host):
                port = self.relay()
                saved, test, first, second, *_ = self.board(
                    self.settings(port, host), "usb CLTEST", "flipper CL1?", "flipper CL1?")
                self.assertEqual(saved, "CLCFG OK")
                self.assertIn("certificate ok\nCLTEST reading ok\nCLTEST END ok", test)
                reading = r"CL1 M 82 192\d{3} Opus\nCL1 R 27 73\d\d 64 192\d{3} \d+$"
                self.assertRegex(first, r"^CL1 W\n" + reading)
                self.assertRegex(second, "^" + reading)
                # One verified connection for each request, and never a second one.
                self.assertEqual(self.connections, 3)

    def test_codex(self):
        server, port = self.simple_server(CodexHandler)
        saved, _, first, second, *_ = self.board(
            self.settings(port, app=b"CQCFG "), "flipper CQ1?", "flipper CQ1?", "flipper CQ1?")
        self.assertEqual(saved, "CQCFG OK")
        self.assertEqual((first, second), ("CQ1 R 27 7320 64 192300",) * 2)
        self.assertEqual(self.connections, len(server.requests))
        path, headers = server.requests[0]
        self.assertEqual(path, "/v1/quotas")
        self.assertEqual(headers["Host"], f"127.0.0.1:{port}")
        self.assertEqual(headers["Authorization"], f"Bearer {self.token}")
        self.assertNotIn("Quota-Detail", headers)

    def test_refusals(self):
        port = self.relay(token="f" * 64)
        self.assertIn("CLTEST token fail 401", self.board(self.settings(port), "usb CLTEST")[1])
        # The token never leaves for a server that is not the relay.
        server, port = self.simple_server(CodexHandler)
        answer = self.board(self.settings(port, ca=self.stranger), "usb CLTEST")[1]
        self.assertIn("CLTEST certificate fail untrusted\nCLTEST END fail", answer)
        self.assertEqual(server.requests, [])

    def test_a_lost_connection_is_not_opened_again(self):
        _, port = self.simple_server(ClosingHandler)
        answer = self.board(self.settings(port), "usb CLTEST")[1]
        self.assertIn("CLTEST certificate ok\nCLTEST network fail", answer)
        self.assertEqual(self.connections, 1)


if __name__ == "__main__":
    unittest.main()
