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
from unittest.mock import patch

from support import RELAY, environment, install_fake_claude

from quotas import certificates
from quotas.board import settings_line
from quotas.cache import QuotaCache
from quotas.certificates import generate, names, renew, subject_alt_name, undo_renew
from quotas.claude import SourceError
from quotas.doctor import advice, check, checked_url, describe
from quotas.protocol import Usage, Window
from quotas import server as relay_server
from quotas.server import QuotaServer, load_tls, load_token

URL = "https://quota.home.arpa:8766/v1/quotas"


class ConfigurationTests(unittest.TestCase):
    def test_host_names(self):
        self.assertEqual(subject_alt_name(["192.168.1.20"]),
                         "IP:192.168.1.20, DNS:192.168.1.20")
        self.assertEqual(subject_alt_name(["quota.home.arpa", "10.0.0.2", "10.0.0.2"]),
                         "DNS:quota.home.arpa, IP:10.0.0.2, DNS:10.0.0.2")
        with self.assertRaises(ValueError):
            subject_alt_name([])
        for host in ("", "https://x", "x:8766", "a b", "x\nDNS:evil", "-x", "a" * 64, "x..", "::1"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                subject_alt_name([host])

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
            (401, b"", "Token"), (503, b"CL1 W\n", "waiting"), (503, b"CL1 E 7\n", "signed in"),
            (503, b"CL1 E 6\n", "log"), (200, b"<html>", "Unexpected"), (404, b"", "Unexpected"),
        ):
            with self.subTest(status=status, body=body):
                ok, message = describe(status, body)
                self.assertFalse(ok)
                self.assertIn(text, message)


    def test_doctor_warns_about_what_only_stops_a_devboard(self):
        def notes(host, *entries):
            return " ".join(advice(host, {"subjectAltName": entries}))

        both = (("IP Address", "192.168.1.20"), ("DNS", "192.168.1.20"))
        self.assertEqual(notes("192.168.1.20", *both), "")
        self.assertIn("version 1.0", notes("192.168.1.20", *both[:1]))
        self.assertIn("own address", notes("127.0.0.1"))
        self.assertIn("multicast", notes("server.local"))
        self.assertIn("DHCP", notes("quota.home.arpa"))


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.config = Path(folder.name) / "nested" / "config"
        generate(cls.config, ["localhost"])
        cls.ca = cls.config / "ca.crt"
        cls.token = load_token(cls.config)

    def serve(self, read):
        self.log = []
        server = QuotaServer(("127.0.0.1", 0), load_tls(self.config), self.token, QuotaCache(read),
                             self.log.append)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def fetch(self, path="/v1/quotas", token=None, host="localhost", ca=None, **headers):
        context = ssl.create_default_context(cafile=str(ca or self.ca)) if ca != "system" else \
            ssl.create_default_context()
        connection = HTTPSConnection(host, self.port, timeout=3, context=context)
        try:
            if token:
                headers["Authorization"] = f"Bearer {token}"
            connection.request("GET", path, headers={
                name.replace("_", "-"): value for name, value in headers.items()
            })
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
            generate(self.config, ["localhost"])

    def test_access(self):
        self.serve(lambda: Usage(Window(27), Window(64)))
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
        self.serve(lambda: reads.append(1) or Usage(Window(27), Window(64)))
        self.fetch("/healthz")
        self.fetch()
        self.assertEqual(reads, [])
        self.assertTrue(check(self.url(), self.ca, self.token, 5)[0])
        self.assertEqual(self.fetch(token=self.token), (200, b"CL1 R 27 -1 64 -1 0\n"))
        self.assertEqual(reads, [1])

    def test_models_only_for_the_devboards_that_know_them(self):
        self.serve(lambda: Usage(Window(27), Window(64), (("Opus", Window(82)),)))
        check(self.url(), self.ca, self.token, 5)
        self.assertEqual(self.fetch(token=self.token)[1], b"CL1 R 27 -1 64 -1 0\n")
        self.assertEqual(self.fetch(token=self.token, Quota_Detail="models")[1],
                         b"CL1 M 82 -1 Opus\nCL1 R 27 -1 64 -1 0\n")

    def test_the_log_names_problems_once_and_no_secret(self):
        self.serve(lambda: Usage(Window(27), Window(64)))
        for _ in range(3):
            self.fetch(token="wrong-secret")
            with self.assertRaises(ssl.SSLCertVerificationError):
                self.fetch(token=self.token, host="127.0.0.1")
        deadline = time.monotonic() + 3
        while len(self.log) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(self.log), 2, self.log)
        self.assertIn("Client 127.0.0.1 sent a wrong token", self.log)
        self.assertTrue(any("refused the certificate" in line for line in self.log))
        self.assertNotIn("secret", "".join(self.log))
        self.assertNotIn(self.token, "".join(self.log))

    def test_too_many_connections(self):
        self.serve(lambda: Usage(Window(27), Window(64)))
        opened = []
        self.addCleanup(lambda: [connection.close() for connection in opened])
        for _ in range(relay_server.MAX_CONNECTIONS_PER_ADDRESS):
            opened.append(socket.create_connection(("127.0.0.1", self.port)))
        with self.assertRaises(OSError):
            self.fetch("/healthz")
        self.assertIn("Client 127.0.0.1 opened too many connections", self.log)
        # The place is free again as soon as a client leaves.
        opened.pop().close()
        deadline = time.monotonic() + 3
        while True:
            try:
                self.assertEqual(self.fetch("/healthz")[0], 200)
                break
            except OSError:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)

    def test_a_client_that_drips_is_cut(self):
        with patch.object(relay_server, "CLIENT_DEADLINE_SECONDS", 1):
            self.serve(lambda: Usage(Window(27), Window(64)))
            context = ssl.create_default_context(cafile=str(self.ca))
            started = time.monotonic()
            with socket.create_connection(("127.0.0.1", self.port)) as plain, \
                    context.wrap_socket(plain, server_hostname="localhost") as client:
                with self.assertRaises(OSError):
                    while time.monotonic() - started < 6:
                        # Each byte is in time, the request never ends.
                        client.sendall(b"G")
                        time.sleep(0.1)
            self.assertLess(time.monotonic() - started, 4)
            self.assertEqual(self.fetch("/healthz")[0], 200)

    def test_health_checks_the_certificate(self):
        self.serve(lambda: Usage(Window(27), Window(64)))
        self.assertTrue(relay_server.healthy(self.config, self.port))
        with tempfile.TemporaryDirectory() as folder:
            generate(Path(folder) / "other", ["localhost"])
            self.assertFalse(relay_server.healthy(Path(folder) / "other", self.port))
        with socket.create_server(("127.0.0.1", 0)) as closed:
            port = closed.getsockname()[1]
        self.assertFalse(relay_server.healthy(self.config, port))

    def test_first_reading_does_not_block_the_devboard(self):
        self.serve(lambda: time.sleep(1.5) or Usage(Window(27), Window(64)))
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
        self.serve(lambda: Usage(Window(27), Window(64)))
        with socket.create_connection(("127.0.0.1", self.port)):
            started = time.monotonic()
            self.assertEqual(self.fetch("/healthz")[0], 200)
            self.assertLess(time.monotonic() - started, 2)

    def test_doctor_explains_network_problems(self):
        self.serve(lambda: Usage(Window(27), Window(64)))
        self.assertIn("Certificate: refused",
                      check(self.url().replace("localhost", "127.0.0.1"), self.ca, self.token, 0)[1])
        self.assertIn("refuses this token", check(self.url(), self.ca, "0" * 64, 0)[1])
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            url = f"https://localhost:{unused.getsockname()[1]}/v1/quotas"
            self.assertIn("nothing listens", check(url, self.ca, self.token, 0)[1])
        url = self.url().replace("localhost", "unknown.invalid")
        self.assertIn("DNS: unknown.invalid", check(url, self.ca, self.token, 0)[1])
        # A plain HTTP server on this port.
        with socket.create_server(("127.0.0.1", 0)) as other:
            def answer():
                connection, _ = other.accept()
                with connection:
                    connection.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\n")
                    connection.recv(1024)

            Thread(target=answer).start()
            url = f"https://localhost:{other.getsockname()[1]}/v1/quotas"
            self.assertIn("TLS:", check(url, self.ca, self.token, 0)[1])



class RenewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "config"
        generate(self.config, ["192.168.1.20", "quota.home.arpa"])
        (self.config / "notes.txt").write_text("kept")

    def files(self):
        return {path.name: path.read_text() for path in self.config.iterdir()}

    def test_everything(self):
        before = self.files()
        self.assertEqual(names(self.config / "server.crt"), ["quota.home.arpa", "192.168.1.20"][::-1])
        renew(self.config)
        after = self.files()
        self.assertEqual(after["notes.txt"], "kept")
        self.assertFalse([name for name in certificates.FILES if before[name] == after[name]])
        self.assertEqual(names(self.config / "server.crt"), ["192.168.1.20", "quota.home.arpa"])
        for path in self.config.iterdir():
            if path.name in certificates.FILES:
                self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.assertEqual({path.name for path in self.config.parent.iterdir()},
                         {"config", "config.previous"})
        undo_renew(self.config)
        self.assertEqual(self.files(), before)
        undo_renew(self.config)  # And back.
        self.assertEqual(self.files(), after)

    def test_token_only_and_new_address(self):
        before = self.files()
        renew(self.config, token_only=True)
        after = self.files()
        self.assertEqual([name for name in before if before[name] != after[name]], ["token"])
        renew(self.config, ["10.0.0.5"])
        self.assertEqual(names(self.config / "server.crt"), ["10.0.0.5"])

    def test_a_failure_changes_nothing(self):
        before = self.files()
        with self.assertRaises(ValueError):
            renew(self.config, ["not valid"])
        with patch.object(certificates, "_openssl", side_effect=OSError("disk full")), \
                self.assertRaises(OSError):
            renew(self.config, ["10.0.0.5"])
        self.assertEqual(self.files(), before)
        self.assertEqual([path.name for path in self.config.parent.iterdir()], ["config"])
        with self.assertRaises(FileNotFoundError):
            undo_renew(self.config)
        (self.config / "server.key").unlink()
        with self.assertRaises(FileNotFoundError):
            renew(self.config)

    def test_a_file_open_to_others_is_reported(self):
        self.assertEqual(certificates.exposed_files(self.config), [])
        (self.config / "token").chmod(0o644)
        self.assertEqual(certificates.exposed_files(self.config), [self.config / "token"])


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
        self.assertIn("5 h: 73% remaining, 27% used | Weekly: 36% remaining, 64% used | Opus: 18% remaining", output)

    def test_check(self):
        result = self.relay("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("73% remaining", result.stdout)
        self.assertIn("Weekly resets at", result.stdout)
        result = self.relay("check", FAKE_MODE="signed-out")
        self.assertEqual(result.returncode, 1)
        self.assertIn("account login", result.stderr)

    def test_renew_asks_first(self):
        self.relay("init", "--host", "localhost", "--host", "10.0.0.2", "--config", self.config)
        token = (self.config / "token").read_text()
        result = self.relay("renew", "--config", self.config)
        self.assertEqual((result.returncode, (self.config / "token").read_text()), (1, token))
        result = self.relay("renew", "--yes", "--config", self.config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual((self.config / "token").read_text(), token)
        self.assertEqual(self.relay("renew", "--undo", "--yes", "--config", self.config).returncode, 0)
        self.assertEqual((self.config / "token").read_text(), token)
        self.assertNotIn(token.strip(), result.stdout)

    def test_doctor_with_the_exported_folder(self):
        folder = self.folder / "devboard-setup"
        folder.mkdir()
        (folder / "relay.url").write_text(URL + "\n")
        (folder / "ca.crt").write_text("x")
        result = self.relay("doctor", "--setup", folder)
        self.assertEqual(result.returncode, 1)
        self.assertIn("token is missing", result.stderr)
        self.assertIn("--setup, or --url", self.relay("doctor", "--url", URL).stderr)

    def test_missing_files_are_reported_without_a_traceback(self):
        result = self.relay("serve", "--bind", "127.0.0.1", "--config", self.folder / "none")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.relay("usb", "--interval", "5").returncode, 2)


if __name__ == "__main__":
    unittest.main()
