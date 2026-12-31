"""Handshakes between the relay certificates and the Mbed TLS version of the Devboard.

Set MBEDTLS_DIR to a built copy of Mbed TLS 2.28.7, the version of the firmware framework:

    git clone --depth 1 --branch v2.28.7 https://github.com/Mbed-TLS/mbedtls
    make -C mbedtls lib
    MBEDTLS_DIR=mbedtls python -m unittest discover -s tests -p test_certificate.py
"""
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from support import ROOT

from quotas import certificates
from quotas.certificates import generate

MBEDTLS = os.environ.get("MBEDTLS_DIR")


@unittest.skipUnless(MBEDTLS, "needs MBEDTLS_DIR, see the top of this file")
class CertificateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        cls.client = str(cls.folder / "client")
        library = Path(MBEDTLS) / "library"
        subprocess.run(
            ["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror", "-isystem", f"{MBEDTLS}/include",
             "-I", str(ROOT / "devboard/src"), str(ROOT / "tests/test_certificate.cpp"),
             *(str(library / f"libmbed{name}.a") for name in ("tls", "x509", "crypto")),
             "-o", cls.client],
            check=True,
        )
        cls.address = cls.create("address", ["127.0.0.1"])
        cls.name = cls.create("name", ["localhost"])
        # What version 1.0 made for an address: the IP entry alone.
        with patch.object(certificates, "subject_alt_name", lambda hosts: f"IP:{hosts[0]}"):
            cls.old = cls.create("old", ["127.0.0.1"])
            cls.old_other = cls.create("old-other", ["127.0.0.2"])
        openssl = certificates._openssl

        def signed_yesterday(command, *arguments):
            if command == "x509":
                arguments = [-1 if value == certificates.VALID_DAYS else value for value in arguments]
            return openssl(command, *arguments)

        with patch.object(certificates, "_openssl", signed_yesterday):
            cls.expired = cls.create("expired", ["127.0.0.1"])

    @classmethod
    def create(cls, name, hosts):
        generate(cls.folder / name, hosts)
        return cls.folder / name

    def connect(self, config, host, ca=None, plain=False):
        """Return what the Devboard would say about a server that uses this configuration."""
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(config / "server.crt", config / "server.key")
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def serve():
            connection, _ = listener.accept()
            with connection:
                connection.settimeout(5)
                try:
                    if plain:
                        connection.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\n")
                        connection.recv(1024)
                    else:
                        tls.wrap_socket(connection, server_side=True).close()
                except OSError:
                    pass

        thread = Thread(target=serve)
        thread.start()
        result = subprocess.run(
            [self.client, str(listener.getsockname()[1]), host, str((ca or config) / "ca.crt")],
            stdout=subprocess.PIPE, text=True, timeout=10,
        )
        thread.join(5)
        self.assertEqual(result.returncode, 0)
        return result.stdout.strip()

    def test_accepted(self):
        self.assertEqual(self.connect(self.address, "127.0.0.1"), "ok")
        self.assertEqual(self.connect(self.name, "localhost"), "ok")
        # The failure met with version 1.0, fixed in the firmware without a new certificate.
        self.assertEqual(self.connect(self.old, "127.0.0.1"), "ok")

    def test_refused(self):
        self.assertEqual(self.connect(self.old_other, "127.0.0.1"), "error 9 name")
        self.assertEqual(self.connect(self.name, "127.0.0.1"), "error 9 name")
        self.assertEqual(self.connect(self.address, "localhost"), "error 9 name")
        # The address is right, but someone else made the certificate.
        self.assertEqual(self.connect(self.old, "127.0.0.1", ca=self.name), "error 9 untrusted")
        self.assertEqual(self.connect(self.address, "127.0.0.1", ca=self.name), "error 9 untrusted")

    def test_expired(self):
        self.assertEqual(self.connect(self.expired, "127.0.0.1"), "error 9 expired")

    def test_not_a_tls_server(self):
        self.assertEqual(self.connect(self.name, "localhost", plain=True), "error 10 -")


if __name__ == "__main__":
    unittest.main()
