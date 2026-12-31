"""Claude account commands, against a fake `claude auth`. No real account is involved."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from support import RELAY, environment, install_fake_claude

from quotas.account import SignInWatch, describe, masked


def after(**delay):
    return (datetime.now(timezone.utc) + timedelta(**delay)).isoformat()


class AccountTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.login = self.folder / "login"
        install_fake_claude(self.folder)

    def account(self, step, *options, **extra):
        return subprocess.run(
            [sys.executable, "relay.py", "account", step, *options], cwd=RELAY, timeout=15,
            env=environment(self.folder, FAKE_LOGIN=str(self.login), **extra),
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )

    def test_sign_in_and_out(self):
        result = self.account("status")
        self.assertEqual(result.returncode, 1)
        self.assertIn("account login", result.stdout)
        result = self.account("login")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.account("status")
        self.assertEqual(result.returncode, 0)
        self.assertIn("plan: max", result.stdout)
        self.assertIn("ot***@example.com", result.stdout)
        # Enough to recognise the account, nothing more.
        self.assertNotIn("other@", result.stdout)
        self.assertNotIn("Private name", result.stdout)
        self.assertEqual(self.account("logout").returncode, 1)
        self.assertTrue(self.login.exists())
        self.assertEqual(self.account("logout", "--yes").returncode, 0)
        self.assertFalse(self.login.exists())

    def test_switch_needs_a_confirmation(self):
        self.login.write_text("first@example.com")
        result = self.account("switch")
        self.assertEqual((result.returncode, self.login.read_text()), (1, "first@example.com"))
        result = self.account("switch", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.login.read_text(), "other@example.com")

    def test_cancelled_sign_in(self):
        result = self.account("login", FAKE_MODE="cancel")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not completed", result.stderr)

    def test_end_of_the_sign_in(self):
        self.login.write_text("first@example.com")
        result = self.account("status", FAKE_END=after(days=40))
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Renew", result.stdout)
        result = self.account("status", FAKE_END=after(days=3))
        self.assertEqual(result.returncode, 0)
        self.assertIn("Renew it soon", result.stdout)
        result = self.account("status", FAKE_END=after(days=-1))
        self.assertEqual(result.returncode, 1)
        self.assertIn("ended on", result.stdout)

    def test_other_answers(self):
        self.assertFalse(describe(None, 0)[0])
        self.assertFalse(describe({"loggedIn": True, "authMethod": "api_key"}, 0)[0])
        self.assertEqual(masked("a@b.c"), "a***@b.c")
        self.assertEqual(masked("odd"), "***")


class WatchTests(unittest.TestCase):
    def test_one_warning_a_day(self):
        lines = []
        now = [1_767_225_600.0]
        with tempfile.TemporaryDirectory() as folder:
            claude = Path(folder) / "claude"
            claude.write_text('#!/bin/sh\necho \'{"loggedIn": true, '
                              '"loginExpiresAt": "2026-01-05T12:00:00Z"}\'\n')
            claude.chmod(0o755)
            watch = SignInWatch(str(claude), lambda line, flush: lines.append(line), lambda: now[0])
            for _ in range(3):
                watch.check()
            self.assertEqual(len(lines), 1)
            self.assertIn("2026-01-05", lines[0])
            now[0] += 86_400
            watch.check()
            self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()
