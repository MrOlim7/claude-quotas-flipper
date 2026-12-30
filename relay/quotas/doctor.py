"""Check a Wi-Fi relay from another computer, the way the Devboard uses it."""
from http.client import HTTPException, HTTPSConnection
import socket
import ssl
import time
from urllib.parse import urlsplit

from .protocol import ERROR_SIGN_IN, MAX_LINE, READING, WAIT, error_line
from .server import QUOTAS_PATH, TOKEN


def checked_url(value):
    url = urlsplit(value)
    if (
        url.scheme != "https" or url.path != QUOTAS_PATH or not url.hostname
        or url.username or url.password or url.query or url.fragment
        or not 1 <= (url.port or 443) <= 65535
        or len(value) > 253 or any(not 32 < ord(char) < 127 for char in value)
    ):
        raise ValueError(f"The address must look like https://quota.home.arpa:8766{QUOTAS_PATH}")
    return value


def describe(status, body):
    if status == 200 and READING.fullmatch(body):
        kind = "sample values" if body.startswith(b"CL1 D") else "live values"
        return True, f"Relay OK: certificate and token accepted, {kind}."
    if status == 401:
        return False, "The relay answers but refuses this token."
    if status == 503 and body == WAIT:
        return False, "The relay answers but is still waiting for Claude Code."
    if status == 503 and body == error_line(ERROR_SIGN_IN):
        return False, "The relay answers but Claude Code is not signed in with a Claude plan."
    if status == 503:
        return False, "The relay answers but Claude Code gives no reading. See the relay log."
    return False, f"Unexpected answer (HTTP {status}). Is this a Claude Quotas relay?"


def fetch(url, ca, token):
    target = urlsplit(url)
    context = ssl.create_default_context(cafile=str(ca))
    connection = HTTPSConnection(target.hostname, target.port, timeout=5, context=context)
    try:
        connection.request("GET", target.path, headers={"Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        return response.status, response.read(MAX_LINE)
    finally:
        connection.close()


def check(url, ca, token, wait):
    """Return (success, message)."""
    checked_url(url)
    if not TOKEN.fullmatch(token):
        raise ValueError("The token file does not contain a relay token")
    deadline = time.monotonic() + wait
    try:
        while True:
            status, body = fetch(url, ca, token)
            if body != WAIT or time.monotonic() >= deadline:
                return describe(status, body)
            time.sleep(1)
    except socket.gaierror:
        return False, "This name is unknown on the network. Check the local DNS."
    except ssl.SSLCertVerificationError as error:
        return False, f"Certificate refused ({error.verify_message}). Check the name, ca.crt and the clock."
    except (HTTPException, OSError) as error:
        return False, f"The relay cannot be reached: {error}"
