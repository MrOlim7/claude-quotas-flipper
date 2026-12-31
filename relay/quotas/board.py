"""Find, set up and test a Devboard plugged in USB."""
import base64
from contextlib import contextmanager
import errno
import time

from .doctor import checked_url
from .server import TOKEN

MAX_CERTIFICATE = 2400
MAX_LINE = 4096  # kConsoleLimit in devboard/src/main.cpp
ESPRESSIF_USB_ID = 0x303A

PING, PONG = b"CLPING", b"CLBOARD 1"
CODEX_PING, CODEX_PONG = b"CQPING", b"CQBOARD 1"
# A Devboard that waits for DNS or for the relay answers when it is done.
ANSWER_SECONDS = 20
# Wi-Fi, network time, DNS, then the relay.
TEST_SECONDS = 75

TEST_TEXTS = {
    "setup": "No Claude Quotas settings on this Devboard. Run `provision`.",
    "wifi": "Wi-Fi: not connected",
    "clock": "Clock: no answer from the time server. Choose another one with `provision --ntp`.",
    "dns": "DNS: the name of the relay is unknown on this Wi-Fi network. Use its IP address, or add "
           "the name to the DNS server given by the router.",
    "network": "Network: the relay does not answer. Check its address, the firewall, and that this "
               "Wi-Fi network can reach the server (guest networks often cannot).",
    "certificate": "Certificate: refused",
    "tls": "TLS: this address does not speak HTTPS as expected. Check the port.",
    "token": "Token: refused by the relay. Run `provision` with its current token.",
    "answer": "The answer does not come from a Claude Quotas relay. Check the address.",
    "claude": "Claude: the relay works but has no reading",
}
TEST_DETAILS = {
    "name": "it is made for another address. Use the address given to `init`, or `renew` it.",
    "untrusted": "it was not issued with this ca.crt. Copy ca.crt again, then run `provision`.",
    "expired": "it is no longer valid. Run `renew` on the server.",
    "future": "it is not valid yet. Check the clock of the server.",
    "password": "wrong password?",
    "7": "Claude Code is not signed in. Run `account login` where the relay runs.",
    "6": "see the relay log.",
    "wait": "Claude Code is slow to answer. Try again in a minute.",
    "absent": "network not found. The Devboard only sees 2.4 GHz networks.",
}


class BoardError(ValueError):
    """The Devboard was not found, or refused something."""


def settings_line(url, ssid, password, token, ntp, ca):
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError("The Wi-Fi name must have 1 to 32 bytes")
    if password and not 8 <= len(password.encode()) <= 63:
        raise ValueError("The Wi-Fi password must have 8 to 63 characters, or none")
    check_relay_settings(url, token, ntp, ca)
    fields = (url, ssid, password, token, ntp)
    if any(set(field) & set("\0\r\n") for field in fields):
        raise ValueError("Unexpected control character in the settings")
    line = b"CLCFG " + base64.b64encode("\n".join((*fields, ca)).encode())
    if len(line) > MAX_LINE:
        raise ValueError("These settings are too long for the Devboard")
    return line + b"\n"


def check_relay_settings(url, token, ntp, ca):
    """Everything that can be checked before asking for the Wi-Fi password."""
    checked_url(url)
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


def _ports():
    from serial.tools import list_ports

    return list(list_ports.comports())


def _port_list(ports):
    usb = [f"{port.device} ({port.description})" for port in ports if port.vid is not None]
    return "USB serial ports now: " + (", ".join(usb) or "none")


def _identify(link):
    """Return "claude", "codex" (its own firmware, without Claude Quotas) or None.

    Our firmware answers both questions in this order. Neither carries anything private.
    """
    link.reset_input_buffer()
    codex_only = 0
    deadline = time.monotonic() + ANSWER_SECONDS
    while time.monotonic() < deadline:
        # The first line ending closes whatever another program left half-written.
        link.write(b"\n" + PING + b"\n" + CODEX_PING + b"\n")
        retry = time.monotonic() + 1
        answers = set()
        while time.monotonic() < retry:
            answers.add(link.readline().strip())
            if PONG in answers:
                return "claude"
        # Twice, in case the first one was a late answer to an earlier program.
        codex_only += CODEX_PONG in answers
        if codex_only == 2:
            return "codex"
    return None


def _open(device):
    import serial

    return serial.Serial(device, 115200, timeout=0.3, write_timeout=4, exclusive=True)


def _explain(device, error, ports):
    if device not in [port.device for port in ports]:
        return (f"{device} does not exist. The port often changes when the Devboard restarts: leave "
                f"out --port to find it. {_port_list(ports)}.")
    if getattr(error, "errno", None) == errno.EACCES:
        return (f"You may not use {device}. On Linux: sudo usermod -aG dialout \"$USER\", then log "
                "out and in.")
    return f"{device} cannot be opened. Close the program that uses it. ({error})"


@contextmanager
def connect(device=None):
    """Open the Devboard, found automatically unless `device` is given. Yields (link, device).

    Only harmless requests are sent until a Devboard with this project's firmware has answered.
    """
    import serial

    ports = _ports()
    if device:
        candidates = [device]
    else:
        candidates = sorted(port.device for port in ports if port.vid == ESPRESSIF_USB_ID)
        if not candidates:
            raise BoardError("No Devboard found. Plug it in USB with a data cable, then press RESET. "
                             f"{_port_list(ports)}.")
    problems = []
    for candidate in candidates:
        try:
            link = _open(candidate)
        except (serial.SerialException, OSError) as error:
            problems.append(_explain(candidate, error, ports))
            continue
        with link:
            try:
                kind = _identify(link)
            except (serial.SerialException, OSError) as error:
                problems.append(_explain(candidate, error, _ports()))
                continue
            if kind == "claude":
                yield link, candidate
                return
        if kind == "codex":
            problems.append(f"{candidate} runs the Codex Quotas firmware. Flash the firmware of this "
                            "project: it serves both apps and keeps the Codex settings.")
        else:
            problems.append(f"{candidate} does not answer. Press RESET without BOOT, and check that "
                            "the firmware of this project is installed.")
    raise BoardError("\n".join(problems))


def send(link, line):
    link.write(line)
    deadline = time.monotonic() + ANSWER_SECONDS
    while time.monotonic() < deadline:
        answer = link.readline().strip()
        if answer == b"CLCFG OK":
            return
        if answer == b"CLCFG ERROR":
            raise BoardError("The Devboard refused these settings and kept the previous ones")
    raise BoardError("The Devboard did not confirm the settings. Run `board test` to check them.")


def information(link):
    """Return {"version": ..., "claude": "yes", "codex": "no"...}. Firmware 1.0 only has a version."""
    link.reset_input_buffer()
    link.write(b"\nCLINFO\n")
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        words = link.readline().decode("ascii", "replace").split()
        if words[:1] == ["CLINFO"] and len(words) > 1:
            return {"version": words[1], **dict(w.split("=", 1) for w in words[2:] if "=" in w)}
    return {"version": "1.0"}


def test_text(step, result, detail):
    """Turn a "CLTEST <step> <result> <detail>" line into a sentence."""
    if result == "ok":
        return f"{step:<12} OK {detail}".rstrip()
    text = TEST_TEXTS.get(step, f"{step}: failed")
    known = TEST_DETAILS.get(detail)
    if known:
        return f"{text}: {known}"
    return f"{text} ({detail})" if detail else text


def test(link, output=print):
    """Let the Devboard try the whole way to the relay. Returns True when it gets a reading."""
    link.reset_input_buffer()
    link.write(b"\nCLTEST\n")
    started = False
    deadline = time.monotonic() + TEST_SECONDS
    while time.monotonic() < deadline:
        words = link.readline().decode("ascii", "replace").strip().split(" ", 3)
        if words[0] == "CLTEST" and len(words) >= 2:
            started = True
            if words[1] == "END":
                return words[2:3] == ["ok"]
            if len(words) >= 3:
                output(test_text(words[1], words[2], words[3] if len(words) > 3 else ""))
        elif not started and time.monotonic() > deadline - TEST_SECONDS + 4:
            raise BoardError("This Devboard firmware has no test. Update it to version 1.1.")
    raise BoardError("The Devboard stopped answering during the test. Press RESET and try again.")
