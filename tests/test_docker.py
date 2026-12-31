"""The real image and install.sh, with sample values and no Claude account.

    DOCKER_TESTS=1 python -m unittest discover -s tests -p test_docker.py

Works on a copy of the project, under its own Compose project name. It builds and removes images of
the relay, so it refuses to run on a computer where the relay is installed.
"""
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import time
import unittest

from support import ROOT

from quotas.protocol import READING

PROJECT = "claude-quotas-test"
PORT = 18766
CONFIG = "/data/.config/claude-quotas"


def run(*command, check=True, **options):
    result = subprocess.run(list(map(str, command)), stdin=subprocess.DEVNULL, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options)
    if check and result.returncode != 0:
        raise AssertionError(f"{command} failed:\n{result.stdout}")
    return result


@unittest.skipUnless(os.environ.get("DOCKER_TESTS"), "needs DOCKER_TESTS=1, see the top of this file")
class DockerTests(unittest.TestCase):
    """One installation, followed from its creation to an update. The order matters."""

    @classmethod
    def setUpClass(cls):
        installed = run("docker", "ps", "-aq", "--filter",
                        "label=com.docker.compose.project=claude-quotas").stdout.strip()
        if installed:
            raise RuntimeError("The relay is installed on this computer")
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name) / "project"
        cls.relay = cls.root / "relay"
        source = Path(os.environ.get("DOCKER_TESTS_SOURCE", ROOT))
        shutil.copytree(source / "relay", cls.relay, ignore=shutil.ignore_patterns(
            ".env", "devboard-setup", "backups", ".venv", "__pycache__"))
        shutil.copy2(source / "install.sh", cls.root)
        cls.setup_folder = cls.relay / "devboard-setup"
        cls.environment = {**os.environ, "COMPOSE_PROJECT_NAME": PROJECT, "LANG": "C.UTF-8", "LC_ALL": ""}
        cls.address = os.environ.get("DOCKER_TESTS_ADDRESS") or run("hostname", "-I").stdout.split()[0]
        cls.addClassCleanup(lambda: cls.compose("down", "--volumes", check=False))
        cls.output = cls.install("install", "--demo", "--yes", "--address", cls.address,
                                 "--port", PORT).stdout

    @classmethod
    def install(cls, *arguments, check=True):
        return run(cls.root / "install.sh", *arguments, check=check, env=cls.environment)

    @classmethod
    def compose(cls, *arguments, check=True):
        return run("docker", "compose", *arguments, check=check, cwd=cls.relay, env=cls.environment)

    def inside(self, *command, check=True):
        return self.compose("exec", "-T", "relay", *command, check=check)

    def container(self):
        identifier = self.compose("ps", "-q", "relay").stdout.strip()
        return json.loads(run("docker", "inspect", identifier).stdout)[0]

    def token(self):
        return (self.setup_folder / "token").read_text().strip()

    def fetch(self, path="/v1/quotas", token=None, **headers):
        context = ssl.create_default_context(cafile=str(self.setup_folder / "ca.crt"))
        connection = HTTPSConnection(self.address, PORT, timeout=5, context=context)
        try:
            if token:
                headers["Authorization"] = f"Bearer {token}"
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_01_installation(self):
        self.assertIn("Relay OK: certificate and token accepted, sample values", self.output)
        self.assertNotIn(self.token(), self.output)
        self.assertEqual({path.name for path in self.setup_folder.iterdir()},
                         {"ca.crt", "token", "relay.url"})
        for path in (self.setup_folder, *self.setup_folder.iterdir(), self.relay / ".env"):
            self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.assertEqual((self.setup_folder / "relay.url").read_text().strip(),
                         f"https://{self.address}:{PORT}/v1/quotas")

    def test_02_answers(self):
        self.assertEqual(self.fetch("/healthz"), (200, b"ok\n"))
        status, body = self.fetch(token=self.token())
        self.assertEqual((status, body[:6], body.count(b"\n")), (200, b"CL1 D ", 1))
        status, body = self.fetch(token=self.token(), **{"Quota-Detail": "models"})
        self.assertRegex(body, READING)
        self.assertIn(b" Opus\n", body)
        self.assertEqual(self.fetch()[0], 401)
        self.assertEqual(self.fetch(token="0" * 64)[0], 401)
        with self.assertRaises(ssl.SSLCertVerificationError):
            HTTPSConnection(self.address, PORT, timeout=5).request("GET", "/healthz")

    def test_03_restrictions(self):
        self.assertEqual(self.inside("id", "-u").stdout.strip(), "10001")
        host = self.container()["HostConfig"]
        self.assertTrue(host["ReadonlyRootfs"])
        self.assertEqual(host["CapDrop"], ["ALL"])
        self.assertIn("no-new-privileges:true", host["SecurityOpt"])
        self.assertEqual(host["Memory"], 512 * 1024 ** 2)
        self.assertEqual(host["PidsLimit"], 128)
        self.assertNotEqual(self.inside("touch", "/app/x", check=False).returncode, 0)
        modes = self.inside("stat", "-c", "%a", CONFIG, f"{CONFIG}/token", f"{CONFIG}/server.key")
        self.assertEqual(modes.stdout.split(), ["700", "600", "600"])

    def test_04_health(self):
        self.assertEqual(self.inside("python3", "/app/relay.py", "health").returncode, 0)
        deadline = time.monotonic() + 75  # One check a minute on older Docker versions.
        while self.container()["State"]["Health"]["Status"] != "healthy":
            self.assertLess(time.monotonic(), deadline)
            time.sleep(1)

    def test_05_restart_keeps_everything(self):
        token = self.token()
        self.compose("down")
        self.compose("up", "-d")
        self.wait()
        self.assertEqual(self.fetch(token=token)[0], 200)

    def wait(self):
        deadline = time.monotonic() + 20
        while True:
            try:
                return self.assertEqual(self.fetch("/healthz")[0], 200)
            except OSError:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.3)

    def test_06_a_second_installation_changes_nothing(self):
        before = self.container()["Id"], self.token(), (self.relay / ".env").read_text()
        result = self.install("install", "--yes", "--address", self.address, "--port", PORT + 1)
        self.assertIn("already installed", result.stdout)
        self.assertEqual((self.container()["Id"], self.token(), (self.relay / ".env").read_text()), before)
        # Nothing destructive without a confirmation.
        for command in ("update", "renew", "rollback"):
            self.assertNotEqual(self.install(command, check=False).returncode, 0, command)
        self.assertEqual(self.container()["Id"], before[0])

    def test_07_renew_backup_and_restore(self):
        first = self.token()
        self.install("backup")
        backup, = (self.relay / "backups").glob("*.tar.gz")
        self.assertEqual(backup.stat().st_mode & 0o077, 0)
        self.install("renew", "--yes")
        second = self.token()
        self.assertNotEqual(first, second)
        self.assertEqual(self.fetch(token=second)[0], 200)
        self.assertEqual(self.fetch(token=first)[0], 401)
        self.install("renew", "--undo", "--yes")
        self.assertEqual(self.fetch(token=first)[0], 200)
        self.install("renew", "--token-only", "--yes")
        self.install("restore", backup, "--yes")
        self.assertEqual(self.token(), first)
        self.assertEqual(self.fetch(token=first)[0], 200)
        # The Devboard goes back from the address to a name.
        self.install("renew", "--name", "quota.home.arpa", "--yes", check=False)
        self.assertEqual((self.setup_folder / "relay.url").read_text().strip(),
                         f"https://quota.home.arpa:{PORT}/v1/quotas")
        self.assertEqual(self.fetch(token=self.token())[0], 200)  # The address still works.
        self.install("restore", backup, "--yes")
        damaged = self.relay / "backups/damaged.tar.gz"
        damaged.write_bytes(b"x")
        self.assertNotEqual(self.install("restore", damaged, "--yes", check=False).returncode, 0)
        self.assertEqual(self.fetch(token=first)[0], 200)

    def test_08_update_and_rollback(self):
        token = self.token()
        old = self.container()["Image"]
        relay = self.relay / "relay.py"
        good = relay.read_text()
        self.addCleanup(relay.write_text, good)
        relay.write_text(good + "\n# next version\n")
        self.install("update", "--yes")
        new = self.container()["Image"]
        self.assertNotEqual(old, new)
        self.assertEqual(self.fetch(token=token)[0], 200)
        self.install("rollback", "--yes")
        self.assertEqual(self.container()["Image"], old)
        self.assertEqual(self.fetch(token=token)[0], 200)
        # A version that does not start is replaced by the one that worked.
        relay.write_text("raise SystemExit('broken')\n")
        result = self.install("update", "--yes", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.container()["Image"], old)
        self.assertEqual(self.fetch(token=token)[0], 200)

    def test_09_real_claude_code_without_an_account(self):
        environment = self.relay / ".env"
        environment.write_text(environment.read_text().replace("RELAY_EXTRA=--demo\n", ""))
        self.compose("up", "-d")
        self.wait()
        deadline = time.monotonic() + 40
        while True:
            answer = self.fetch(token=self.token())
            if answer != (503, b"CL1 W\n"):
                break
            self.assertLess(time.monotonic(), deadline)
            time.sleep(1)
        # Never a made-up value.
        self.assertEqual(answer, (503, b"CL1 E 7\n"))
        result = self.install("account", "status", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Not signed in", result.stdout)

    def test_10_no_secret_in_the_logs(self):
        self.fetch(token="private-attempt")
        time.sleep(0.5)
        logs = self.compose("logs").stdout
        self.assertIn("sent a wrong token", logs)
        self.assertNotIn("private-attempt", logs)
        self.assertNotIn(self.token(), logs)
        self.assertNotIn("PRIVATE KEY", logs)


if __name__ == "__main__":
    unittest.main()
