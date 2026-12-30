"""Send the Wi-Fi and relay settings to a Devboard plugged in USB."""
import base64
import time

from .doctor import checked_url
from .server import TOKEN

MAX_CERTIFICATE = 2400
MAX_LINE = 4096  # kConsoleLimit in devboard/src/main.cpp


def settings_line(url, ssid, password, token, ntp, ca):
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError("The Wi-Fi name must have 1 to 32 bytes")
    if password and not 8 <= len(password.encode()) <= 63:
        raise ValueError("The Wi-Fi password must have 8 to 63 characters, or none")
    if not TOKEN.fullmatch(token):
        raise ValueError("The token file does not contain a relay token")
    if not 1 <= len(ntp.encode()) <= 253:
        raise ValueError("The time server name is empty or too long")
    if (
        not ca.startswith("-----BEGIN CERTIFICATE-----\n")
        or not ca.rstrip().endswith("-----END CERTIFICATE-----")
        or len(ca.encode()) > MAX_CERTIFICATE
    ):
        raise ValueError("Use the ca.crt file created by the relay")
    fields = (checked_url(url), ssid, password, token, ntp)
    if any(set(field) & set("\0\r\n") for field in fields):
        raise ValueError("Unexpected control character in the settings")
    line = b"CLCFG " + base64.b64encode("\n".join((*fields, ca)).encode())
    if len(line) > MAX_LINE:
        raise ValueError("These settings are too long for the Devboard")
    return line + b"\n"


def _wait_for(link, expected, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = link.readline().strip()
        if line == expected:
            return True
        if line == b"CLCFG ERROR":
            raise ValueError("The Devboard refused these settings")
    return False


def send(device, line):
    import serial

    with serial.Serial(device, 115200, timeout=0.3, write_timeout=4, exclusive=True) as link:
        for _ in range(6):
            link.write(b"CLPING\n")
            if _wait_for(link, b"CLBOARD 1", 0.6):
                break
        else:
            # Nothing private has been sent yet.
            raise ValueError("No Claude Quotas Devboard on this port")
        link.write(line)
        if not _wait_for(link, b"CLCFG OK", 8):
            raise ValueError("The Devboard did not confirm the settings")
