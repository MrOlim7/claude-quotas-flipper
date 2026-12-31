"""Create and renew the private configuration of one Wi-Fi relay: certificate, key and token."""
from contextlib import contextmanager
import ipaddress
import os
import re
import secrets
import shutil
import stat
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


PRIVATE_FILES = ("server.key", "token")
FILES = ("ca.crt", "server.crt", *PRIVATE_FILES)


def subject_alt_name(hosts):
    """Return the names a certificate must carry for these addresses and DNS names.

    An IP address is written twice. Computers look for the IP entry. The Mbed TLS 2.28 of the
    Devboard only compares DNS entries, so firmware 1.0 needs the address as one of them.
    """
    entries = []
    for host in hosts:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if len(host) > 253 or not all(LABEL.fullmatch(label) for label in host.split(".")):
                raise ValueError(
                    "Give an IP address or a DNS name, without https:// or port"
                ) from None
            entries.append(f"DNS:{host}")
        else:
            if address.version != 4:
                raise ValueError("The Devboard only connects to IPv4 addresses")
            entries += [f"IP:{address}", f"DNS:{address}"]
    if not entries:
        raise ValueError("Give at least one address or name")
    return ", ".join(dict.fromkeys(entries))


def _openssl(*arguments):
    return subprocess.run(["openssl", *map(str, arguments)], check=True, capture_output=True).stdout


def _create(config, work, hosts):
    """Fill the empty folder `config`. `work` receives the CA key, which is not kept."""
    conf = work / "openssl.cnf"
    conf.write_text(EXTENSIONS.format(alt_name=subject_alt_name(hosts)))
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
             "-days", VALID_DAYS, "-subj", "/CN=Claude Quotas CA",
             "-config", conf, "-extensions", "ca",
             "-keyout", work / "ca.key", "-out", config / "ca.crt")
    _openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-config", conf,
             "-keyout", config / "server.key", "-out", work / "server.csr")
    _openssl("x509", "-req", "-sha256", "-in", work / "server.csr",
             "-CA", config / "ca.crt", "-CAkey", work / "ca.key",
             "-set_serial", secrets.randbits(63) | 1, "-days", VALID_DAYS,
             "-extfile", conf, "-extensions", "server",
             "-out", config / "server.crt")
    _write_token(config)


def _write_token(config):
    (config / "token").write_text(secrets.token_hex(32) + "\n")


@contextmanager
def _workspace(parent):
    """Private temporary folder on the same disk, so that the result can be moved in one step."""
    previous_mask = os.umask(0o077)
    try:
        with TemporaryDirectory(dir=parent, prefix=".claude-quotas-") as temporary:
            work = Path(temporary)
            (work / "config").mkdir()
            yield work
    finally:
        os.umask(previous_mask)


def generate(folder, hosts):
    """Create `folder` in one step."""
    subject_alt_name(hosts)
    if folder.exists():
        raise FileExistsError(
            f"{folder} already exists. Keep it, use `renew`, or choose another folder."
        )
    folder.parent.mkdir(parents=True, exist_ok=True)
    with _workspace(folder.parent) as work:
        _create(work / "config", work, hosts)
        (work / "config").rename(folder)


def previous(folder):
    """Where the configuration replaced by the last `renew` is kept."""
    return folder.with_name(folder.name + ".previous")


def renew(folder, hosts=None, token_only=False):
    """Replace the token, and the certificate unless `token_only`. Other files are kept."""
    for name in FILES:
        if not (folder / name).is_file():
            raise FileNotFoundError(f"{folder / name} is missing. Create the relay with `init`.")
    hosts = hosts or names(folder / "server.crt")
    with _workspace(folder.parent) as work:
        config = work / "config"
        for path in folder.iterdir():
            if path.is_file():
                shutil.copy2(path, config / path.name)
        if token_only:
            _write_token(config)
        else:
            _create(config, work, hosts)
        backup = previous(folder)
        if backup.exists():
            shutil.rmtree(backup)
        folder.rename(backup)
        try:
            config.rename(folder)
        except OSError:
            backup.rename(folder)
            raise


def undo_renew(folder):
    """Swap the configuration with the one replaced by the last `renew`."""
    backup = previous(folder)
    if not backup.is_dir():
        raise FileNotFoundError("There is no previous configuration to restore")
    with _workspace(folder.parent) as work:
        folder.rename(work / "current")
        backup.rename(folder)
        (work / "current").rename(backup)


def names(certificate):
    """Return the addresses and DNS names of a certificate, each once."""
    text = _openssl("x509", "-in", certificate, "-noout", "-text").decode()
    found = re.findall(r"(?:DNS|IP Address):([^,\s]+)", text)
    if not found:
        raise ValueError(f"{certificate} names no address")
    return list(dict.fromkeys(found))


def exposed_files(folder):
    """Return the private files that other users of this computer can read."""
    if os.name != "posix":
        return []
    return [
        folder / name for name in PRIVATE_FILES
        if stat.S_IMODE((folder / name).stat().st_mode) & 0o077
    ]
