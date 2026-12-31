"""Check a Wi-Fi relay from another computer, the way the Devboard uses it."""
from http.client import HTTPException, HTTPSConnection
import ipaddress
import socket
import ssl
import time
from urllib.parse import urlsplit

from .protocol import (
    DETAIL_HEADER, DETAIL_MODELS, ERROR_SIGN_IN, MAX_ANSWER, READING, WAIT, error_line,
)
from .server import QUOTAS_PATH, TOKEN


def checked_url(value):
    url = urlsplit(value)
    if (
        url.scheme != "https" or url.path != QUOTAS_PATH or not url.hostname
        or url.username or url.password or url.query or url.fragment
        or not 1 <= (url.port or 443) <= 65535
        or len(value) > 253 or any(not 32 < ord(char) < 127 for char in value)
    ):
        raise ValueError(f"The address must look like https://192.168.1.20:8766{QUOTAS_PATH}")
    return value


def describe(status, body):
    reading = READING.fullmatch(body)
    if status == 200 and reading:
        kind = "sample values" if reading[1] == b"D" else "live values"
        return True, f"Relay OK: certificate and token accepted, {kind}."
    if status == 401:
        return False, "Token: the relay answers but refuses this token. Copy it again from the server."
    if status == 503 and body == WAIT:
        return False, "Claude: the relay answers but is still waiting for Claude Code."
    if status == 503 and body == error_line(ERROR_SIGN_IN):
        return False, "Claude: the relay answers but Claude Code is not signed in with a Claude plan."
    if status == 503:
        return False, "Claude: the relay answers but Claude Code gives no reading. See the relay log."
    return False, f"Unexpected answer (HTTP {status}). Is this a Claude Quotas relay?"


def advice(host, certificate):
    """Return what could still stop a Devboard although this computer is satisfied."""
    notes = []
    names = [value for kind, value in certificate.get("subjectAltName", ()) if kind == "DNS"]
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if host.lower().endswith(".local"):
            notes.append("Note: a .local name depends on multicast, which many networks filter. "
                         "An address or a name of your DNS server is safer.")
        elif host.lower() == "localhost":
            notes.append("Note: the Devboard cannot use localhost.")
        else:
            notes.append("Note: the Devboard asks the DNS server given by your router (DHCP). "
                         "This name must exist there, not only on this computer.")
    else:
        if address.is_loopback:
            notes.append("Note: the Devboard cannot use this computer's own address.")
        elif host not in names:
            notes.append("Note: this certificate was made by version 1.0. Devboard firmware 1.0 "
                         "refuses it with an IP address. Update the firmware, or run `renew`.")
    return notes


def fetch(url, ca, token):
    """Return (HTTP status, body, server certificate)."""
    target = urlsplit(url)
    context = ssl.create_default_context(cafile=str(ca))
    connection = HTTPSConnection(target.hostname, target.port, timeout=5, context=context)
    try:
        connection.connect()
        certificate = connection.sock.getpeercert()
        connection.request("GET", target.path, headers={
            "Authorization": f"Bearer {token}", DETAIL_HEADER: DETAIL_MODELS,
        })
        response = connection.getresponse()
        return response.status, response.read(MAX_ANSWER + 1), certificate
    finally:
        connection.close()


def check(url, ca, token, wait):
    """Return (success, message). Each message starts with the step that failed."""
    checked_url(url)
    if not TOKEN.fullmatch(token):
        raise ValueError("The token file does not contain a relay token")
    host = urlsplit(url).hostname
    deadline = time.monotonic() + wait
    try:
        while True:
            status, body, certificate = fetch(url, ca, token)
            if body != WAIT or time.monotonic() >= deadline:
                ok, message = describe(status, body)
                return ok, "\n".join([message, *advice(host, certificate)])
            time.sleep(1)
    except socket.gaierror:
        return False, f"DNS: {host} is unknown on this network. Add it to the local DNS server, " \
                      "or use the IP address."
    except ssl.SSLCertVerificationError as error:
        return False, f"Certificate: refused ({error.verify_message}). Check the address, ca.crt " \
                      "and the clock."
    except ssl.SSLError as error:
        return False, f"TLS: this port does not speak HTTPS as expected ({error.reason})."
    except ConnectionRefusedError:
        return False, "Network: the server is there but nothing listens on this port. Is the relay started?"
    except (TimeoutError, socket.timeout):
        return False, "Network: no answer. Check the address, the firewall and the server."
    except (HTTPException, OSError) as error:
        return False, f"Network: the relay cannot be reached ({error})."
