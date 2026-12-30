"""Create the private configuration of one Wi-Fi relay: certificate, key and token."""
import ipaddress
import os
import re
import secrets
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

# The Devboard trusts this certificate only, so a short life would just stop the display.
VALID_DAYS = 3650
LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")

EXTENSIONS = """\
[req]
distinguished_name = name
prompt = no
[name]
CN = Claude Quotas relay
[ca]
basicConstraints = critical, CA:TRUE
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
[server]
subjectAltName = {alt_name}
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
"""


def subject_alt_name(host):
    try:
        return f"IP:{ipaddress.ip_address(host)}"
    except ValueError:
        pass
    if len(host) > 253 or not all(LABEL.fullmatch(label) for label in host.split(".")):
        raise ValueError("Give an IP address or a DNS name, without https:// or port")
    return f"DNS:{host}"


def generate(folder, host):
    """Create `folder` in one step. The CA key is not kept."""
    settings = EXTENSIONS.format(alt_name=subject_alt_name(host))
    if folder.exists():
        raise FileExistsError(f"{folder} already exists. Keep it, or choose another folder.")
    folder.parent.mkdir(parents=True, exist_ok=True)

    def openssl(*arguments):
        subprocess.run(["openssl", *map(str, arguments)], check=True, capture_output=True)

    previous_mask = os.umask(0o077)
    try:
        with TemporaryDirectory(dir=folder.parent, prefix=".claude-quotas-") as temporary:
            work = Path(temporary)
            config = work / "config"
            config.mkdir()
            conf = work / "openssl.cnf"
            conf.write_text(settings)
            openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
                    "-days", VALID_DAYS, "-subj", "/CN=Claude Quotas CA",
                    "-config", conf, "-extensions", "ca",
                    "-keyout", work / "ca.key", "-out", config / "ca.crt")
            openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-config", conf,
                    "-keyout", config / "server.key", "-out", work / "server.csr")
            openssl("x509", "-req", "-sha256", "-in", work / "server.csr",
                    "-CA", config / "ca.crt", "-CAkey", work / "ca.key",
                    "-set_serial", secrets.randbits(63) | 1, "-days", VALID_DAYS,
                    "-extfile", conf, "-extensions", "server",
                    "-out", config / "server.crt")
            (config / "token").write_text(secrets.token_hex(32) + "\n")
            config.rename(folder)
    finally:
        os.umask(previous_mask)
