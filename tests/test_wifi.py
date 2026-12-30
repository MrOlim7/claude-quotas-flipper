"""Wi-Fi relay: real certificates, real HTTPS and the real command line."""
import base64
from http.client import HTTPSConnection
import os
from pathlib import Path
import re
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest

from support import RELAY, environment, install_fake_claude

from quotas.board import settings_line
from quotas.cache import QuotaCache
from quotas.certificates import generate, subject_alt_name
from quotas.claude import SourceError
from quotas.doctor import check, checked_url, describe
from quotas.protocol import Window
from quotas.server import QuotaServer, load_tls, load_token

URL = "https://quota.home.arpa:8766/v1/quotas"


class ConfigurationTests(unittest.TestCase):
    def test_host_names(self):
        self.assertEqual(subject_alt_name("192.168.1.20"), "IP:192.168.1.20")
        self.assertEqual(subject_alt_name("quota.home.arpa"), "DNS:quota.home.arpa")
        for host in ("", "https://x", "x:8766", "a b", "x\nDNS:evil", "-x", "a" * 64, "x.."):
            with self.subTest(host=host), self.assertRaises(ValueError):
                subject_alt_name(host)

    def test_relay_address(self):
        self.assertEqual(checked_url(URL), URL)
        for url in ("http://x/v1/quotas", "https://x/", "https://u:p@x/v1/quotas",
                    "https://x/v1/quotas?a", "https://x:99999/v1/quotas", "https:///v1/quotas",
                    "https://x y/v1/quotas"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                checked_url(url)

    def test_devboard_settings(self):
        ca = "-----BEGIN CERTIFICATE-----\nABC\n-----END CERTIFICATE-----\n"
        good = dict(url=URL, ssid="Réseau", password="motdepasse", token="a" * 64,
                    ntp="pool.ntp.org", ca=ca)
        line = settings_line(**good)
        self.assertTrue(line.startswith(b"CLCFG ") and line.endswith(b"\n"))
        self.assertEqual(
            base64.b64decode(line[6:]).decode(),
            "\n".join((URL, "Réseau", "motdepasse", "a" * 64, "pool.ntp.org", ca)),
        )
        settings_line(**{**good, "password": ""})
        for change in ({"ssid": ""}, {"ssid": "x" * 33}, {"ssid": "a\nb"}, {"password": "short"},
                       {"password": "x" * 64}, {"token": "A" * 64}, {"ntp": ""}, {"ca": "x"},
                       {"ca": ca.replace("ABC", "A" * 2400)}, {"url": "http://x/v1/quotas"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                settings_line(**{**good, **change})

    def test_doctor_messages(self):
        self.assertEqual(describe(200, b"CL1 R 27 9 64 -1 0\n")[0], True)
        self.assertIn("sample", describe(200, b"CL1 D 27 9 64 -1 0\n")[1])
        for status, body, text in (
            (401, b"", "token"), (503, b"CL1 W\n", "waiting"), (503, b"CL1 E 7\n", "signed in"),
            (503, b"CL1 E 6\n", "log"), (200, b"<html>", "Unexpected"), (404, b"", "Unexpected"),
        ):
            with self.subTest(status=status, body=body):
                ok, message = describe(status, body)
                self.assertFalse(ok)
                self.assertIn(text, message)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.config = Path(folder.name) / "nested" / "config"
        generate(cls.config, "localhost")
        cls.ca = cls.config / "ca.crt"
        cls.token = load_token(cls.config)

    def serve(self, read):
        server = QuotaServer(("127.0.0.1", 0), load_tls(self.config), self.token, QuotaCache(read))
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def fetch(self, path="/v1/quotas", token=None, host="localhost", ca=None):
        context = ssl.create_default_context(cafile=str(ca or self.ca)) if ca != "system" else \
            ssl.create_default_context()
        connection = HTTPSConnection(host, self.port, timeout=3, context=context)
        try:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def url(self):
        return f"https://localhost:{self.port}/v1/quotas"

    def test_files_are_private(self):
        self.assertEqual({path.name for path in self.config.iterdir()},
                         {"ca.crt", "server.crt", "server.key", "token"})
        for path in (self.config, *self.config.iterdir()):
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.assertEqual([path.name for path in self.config.parent.iterdir()], ["config"])
        with self.assertRaises(FileExistsError):
            generate(self.config, "localhost")

    def test_access(self):
        self.serve(lambda: (Window(27), Window(64)))
        self.assertEqual(self.fetch("/healthz"), (200, b"ok\n"))
        self.assertEqual(self.fetch("/"), (404, b"Not found\n"))
        self.assertEqual(self.fetch(), (401, b"Unauthorized\n"))
        self.assertEqual(self.fetch(token="x" * 64)[0], 401)
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.fetch(token=self.token, ca="system")
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.fetch(token=self.token, host="127.0.0.1")

    def test_nothing_is_read_without_a_display(self):
        reads = []
        self.serve(lambda: reads.append(1) or (Window(27), Window(64)))
        self.fetch("/healthz")
        self.fetch()
        self.assertEqual(reads, [])
        self.assertTrue(check(self.url(), self.ca, self.token, 5)[0])
        self.assertEqual(self.fetch(token=self.token), (200, b"CL1 R 27 -1 64 -1 0\n"))
        self.assertEqual(reads, [1])

    def test_first_reading_does_not_block_the_devboard(self):
        self.serve(lambda: time.sleep(1.5) or (Window(27), Window(64)))
        started = time.monotonic()
        self.assertEqual(self.fetch(token=self.token), (503, b"CL1 W\n"))
        self.assertLess(time.monotonic() - started, 1)
        self.assertTrue(check(self.url(), self.ca, self.token, 5)[0])

    def test_failure(self):
        def read():
            raise SourceError("no", 7)

        self.serve(read)
        ok, message = check(self.url(), self.ca, self.token, 5)
        self.assertFalse(ok)
        self.assertIn("signed in", message)

    def test_a_silent_client_does_not_delay_the_others(self):
        self.serve(lambda: (Window(27), Window(64)))
        with socket.create_connection(("127.0.0.1", self.port)):
            started = time.monotonic()
            self.assertEqual(self.fetch("/healthz")[0], 200)
            self.assertLess(time.monotonic() - started, 2)

    def test_doctor_explains_network_problems(self):
        self.serve(lambda: (Window(27), Window(64)))
        self.assertIn("Certificate refused",
                      check(self.url().replace("localhost", "127.0.0.1"), self.ca, self.token, 0)[1])
        self.assertIn("refuses this token", check(self.url(), self.ca, "0" * 64, 0)[1])
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            url = f"https://localhost:{unused.getsockname()[1]}/v1/quotas"
            self.assertIn("cannot be reached", check(url, self.ca, self.token, 0)[1])


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = self.folder / "config"
        install_fake_claude(self.folder)
        self.calls = self.folder / "calls"

    def relay(self, *arguments, **extra):
        return subprocess.run(
            [sys.executable, "relay.py", *map(str, arguments)], cwd=RELAY, timeout=15,
            env=environment(self.folder, FAKE_CALLS=str(self.calls), **extra),
            capture_output=True, text=True,
        )

    def test_init_serve_doctor_and_stop(self):
        result = self.relay("init", "--host", "localhost", "--config", self.config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.relay("init", "--host", "x", "--config", self.config).returncode, 1)

        server = subprocess.Popen(
            [sys.executable, "relay.py", "serve", "--bind", "127.0.0.1", "--port", "0",
             "--config", str(self.config)],
            cwd=RELAY, env=environment(self.folder, FAKE_CALLS=str(self.calls)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            url = re.search(r"https://\S+", server.stdout.readline())[0]
            url = url.replace("127.0.0.1", "localhost")
            for _ in range(2):
                result = self.relay("doctor", "--url", url, "--ca", self.config / "ca.crt",
                                    "--token-file", self.config / "token", "--wait", 5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("live values", result.stdout)
            self.assertEqual(self.calls.read_text(), "read\n")
        finally:
            server.send_signal(signal.SIGTERM)
            output, errors = server.communicate(timeout=6)
        self.assertEqual((server.returncode, errors), (0, ""))
        self.assertIn("5 h: 73% remaining, 27% used | Weekly: 36% remaining, 64% used", output)

    def test_check(self):
        result = self.relay("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("73% remaining", result.stdout)
        self.assertIn("Weekly resets at", result.stdout)
        result = self.relay("check", FAKE_MODE="signed-out")
        self.assertEqual(result.returncode, 1)
        self.assertIn("claude auth login", result.stderr)

    def test_missing_files_are_reported_without_a_traceback(self):
        result = self.relay("serve", "--bind", "127.0.0.1", "--config", self.folder / "none")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.relay("usb", "--interval", "5").returncode, 2)


if __name__ == "__main__":
    unittest.main()
