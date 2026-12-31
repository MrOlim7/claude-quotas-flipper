"""Devboard set-up over USB, against a simulated board on a virtual serial port."""
import base64
import errno
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from support import RELAY

from quotas import board

try:
    import pty
    import tty
    import serial
except ImportError:
    pty = None

URL = "https://192.168.1.20:8766/v1/quotas"
CA = "-----BEGIN CERTIFICATE-----\nABC\n-----END CERTIFICATE-----\n"
PASSWORD = "private-password"
REPORT_OK = ("CLTEST wifi ok 192.168.1.50 -60 dBm", "CLTEST clock ok", "CLTEST certificate ok",
             "CLTEST reading ok", "CLTEST END ok")


class FakeBoard:
    """Answers like devboard/src/main.cpp. `claude` and `info` are missing on older firmware."""

    def __init__(self, claude=True, codex=True, info="CLINFO 1.1.0 claude=no codex=yes",
                 report=REPORT_OK, accept=True, delay=0):
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.port = os.ttyname(self.slave)
        self.answers = {}
        if claude:
            self.answers[b"CLPING"] = ("CLBOARD 1",)
        if codex:
            self.answers[b"CQPING"] = ("CQBOARD 1",)
        if info:
            self.answers[b"CLINFO"] = (info,)
            self.answers[b"CLTEST"] = report
        self.accept = accept
        self.delay = delay
        self.received = []
        self.stopped = Event()
        self.thread = Thread(target=self.run)
        self.thread.start()

    def run(self):
        pending = b""
        # A board that boots or waits for the network first.
        self.stopped.wait(self.delay)
        while not self.stopped.is_set():
            if not select.select([self.master], [], [], 0.05)[0]:
                continue
            pending += os.read(self.master, 1024)
            *lines, pending = pending.split(b"\n")
            for line in filter(None, lines):
                self.received.append(line)
                answers = self.answers.get(line, ())
                if line.startswith(b"CLCFG "):
                    answers = ("CLCFG OK" if self.accept else "CLCFG ERROR",)
                for answer in answers:
                    os.write(self.master, answer.encode() + b"\r\n")

    def close(self):
        self.stopped.set()
        self.thread.join()
        os.close(self.master)
        os.close(self.slave)


@unittest.skipUnless(pty, "needs a Unix system and pyserial")
class BoardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.setup = Path(folder.name)
        (self.setup / "relay.url").write_text(URL + "\n")
        (self.setup / "ca.crt").write_text(CA)
        (self.setup / "token").write_text("a" * 64 + "\n")

    def board(self, **options):
        fake = FakeBoard(**options)
        self.addCleanup(fake.close)
        return fake

    def relay(self, *arguments):
        # A new session has no terminal: getpass() reads the standard input too.
        return subprocess.run(
            [sys.executable, "relay.py", *map(str, arguments)], cwd=RELAY, timeout=40,
            input=f"Home Wi-Fi\n{PASSWORD}\n", capture_output=True, text=True,
            start_new_session=True,
        )

    def provision(self, fake, *options):
        return self.relay("provision", "--setup", self.setup, "--port", fake.port, *options)

    def test_set_up_and_test(self):
        fake = self.board()
        result = self.provision(fake)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("firmware 1.1.0", result.stdout)
        self.assertIn("Devboard ready.", result.stdout)
        settings = [line for line in fake.received if line.startswith(b"CLCFG ")]
        self.assertEqual(len(settings), 1)
        self.assertEqual(
            base64.b64decode(settings[0][6:]).decode(),
            "\n".join((URL, "Home Wi-Fi", PASSWORD, "a" * 64, "pool.ntp.org", CA)),
        )
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)
        self.assertNotIn("a" * 64, result.stdout + result.stderr)
        # The other app keeps its settings: nothing but its ping was ever sent for it.
        self.assertEqual({line for line in fake.received if line.startswith(b"CQ")}, {b"CQPING"})

    def test_firmware_1_0(self):
        fake = self.board(info=None)
        result = self.provision(fake)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("firmware 1.0", result.stdout)
        self.assertNotIn(b"CLTEST", fake.received)
        with board.connect(fake.port) as (link, _), self.assertRaisesRegex(ValueError, "Update"):
            board.test(link)

    def test_nothing_private_without_the_right_firmware(self):
        fake = self.board(claude=False, info=None)
        result = self.provision(fake)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Codex Quotas firmware", result.stderr)
        self.assertNotIn("Wi-Fi name", result.stdout)
        self.assertEqual(set(fake.received), {b"CLPING", b"CQPING"})

    def test_silent_port(self):
        fake = self.board(claude=False, codex=False)
        with patch.object(board, "ANSWER_SECONDS", 1), \
                self.assertRaisesRegex(board.BoardError, "RESET without BOOT"):
            with board.connect(fake.port):
                pass

    def test_a_busy_board_answers_late(self):
        fake = self.board(delay=2.5)
        with board.connect(fake.port) as (link, _):
            self.assertEqual(board.information(link),
                             {"version": "1.1.0", "claude": "no", "codex": "yes"})

    def test_refused_settings(self):
        result = self.provision(self.board(accept=False))
        self.assertEqual(result.returncode, 1)
        self.assertIn("kept the previous ones", result.stderr)

    def test_failed_step_is_explained(self):
        for report, text in (
            (("CLTEST wifi fail password",), "wrong password?"),
            (("CLTEST wifi ok 10.0.0.9", "CLTEST clock fail"), "--ntp"),
            (("CLTEST dns fail",), "unknown on this Wi-Fi"),
            (("CLTEST network fail -1",), "firewall"),
            (("CLTEST certificate fail name",), "another address"),
            (("CLTEST certificate fail untrusted",), "Copy ca.crt again"),
            (("CLTEST token fail 401",), "refused by the relay"),
            (("CLTEST claude fail 7",), "not signed in"),
            (("CLTEST future fail",), "future: failed"),
        ):
            with self.subTest(report=report):
                fake = self.board(report=(*report, "CLTEST END fail"))
                lines = []
                with board.connect(fake.port) as (link, _):
                    self.assertFalse(board.test(link, lines.append))
                self.assertIn(text, lines[-1])

    def test_status_command(self):
        result = self.relay("board", "status", "--port", self.board().port)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Claude Quotas: not set up", result.stdout)
        self.assertIn("Codex Quotas: set up", result.stdout)

    def test_the_board_is_found_among_the_ports(self):
        def port(device, vid):
            return SimpleNamespace(device=device, vid=vid, description="x")

        silent, fake = self.board(claude=False, codex=False), self.board()
        flipper = port("/dev/flipper", 0x0483)
        ports = [flipper, port(silent.port, 0x303A), port(fake.port, 0x303A)]
        with patch.object(board, "_ports", lambda: ports), \
                patch.object(board, "ANSWER_SECONDS", 2):
            with board.connect() as (_, device):
                self.assertEqual(device, fake.port)
        with patch.object(board, "_ports", lambda: [flipper]), \
                self.assertRaisesRegex(board.BoardError, "No Devboard found.*/dev/flipper"):
            with board.connect():
                pass

    def test_port_problems(self):
        ports = [SimpleNamespace(device="/dev/new", vid=0x303A, description="x")]
        with patch.object(board, "_ports", lambda: ports):
            # The usual one: the number of the port has changed since the last time.
            with self.assertRaisesRegex(board.BoardError, "does not exist.*--port.*/dev/new"):
                with board.connect("/dev/old"):
                    pass
            for error, text in (
                (serial.SerialException(errno.EACCES, "no"), "dialout"),
                (serial.SerialException(errno.EBUSY, "busy"), "Close the program"),
            ):
                with self.subTest(text=text), patch.object(board, "_open", side_effect=error), \
                        self.assertRaisesRegex(board.BoardError, text):
                    with board.connect():
                        pass

    def test_unplugged_while_searching(self):
        fake = self.board()
        with patch.object(board, "_identify", side_effect=serial.SerialException("gone")), \
                self.assertRaisesRegex(board.BoardError, "does not exist"):
            with board.connect(fake.port):
                pass


if __name__ == "__main__":
    unittest.main()
