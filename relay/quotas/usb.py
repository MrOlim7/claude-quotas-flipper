"""Send readings to the Flipper over its second USB serial port."""
import re
import time

from .protocol import MAX_LINE, READY, REQUEST, WAIT

FLIPPER_USB_ID = (0x0483, 0x5740)
DATA_INTERFACE = 2
RECONNECT_SECONDS = 1.5
# The app asks at least every 30 seconds.
SILENCE_SECONDS = 100


def interface_number(port):
    """USB interface of a serial port, or None where the system does not give it."""
    match = re.search(r":(?:x|\d+)\.(\d+)$", port.location or "")
    return int(match[1]) if match else None


def is_flipper(port):
    return (port.vid, port.pid) == FLIPPER_USB_ID and (
        "Flipper" in (port.manufacturer or "") or (port.serial_number or "").startswith("flip_")
    )


def find_ports(ports):
    """Return (Flipper present, possible data ports)."""
    flippers = [port for port in ports if is_flipper(port)]
    candidates = [
        port.device for port in flippers if interface_number(port) in (None, DATA_INTERFACE)
    ]
    # Without interface numbers, the data port comes after the console port.
    return bool(flippers), sorted(candidates, reverse=True)


def handshake(link):
    link.reset_input_buffer()
    for _ in range(3):
        link.write(REQUEST)
        if link.read_until(READY, 64).endswith(READY):
            return True
    return False


def answer(link, cache):
    if cache.claim():
        if cache.answer() is None:
            link.write(WAIT)
        cache.refresh()
        # Requests received during the reading get this same answer.
        link.reset_input_buffer()
    link.write(cache.answer() or WAIT)


def serve(link, cache, monotonic=time.monotonic):
    """Answer requests until the app goes silent. Unplugging raises an OSError."""
    answer(link, cache)
    heard = monotonic()
    pending = b""
    while monotonic() - heard < SILENCE_SECONDS:
        pending += link.read_until(b"\n", MAX_LINE)
        if not pending.endswith(b"\n"):
            pending = pending[-MAX_LINE:]
            continue
        if pending == REQUEST:
            answer(link, cache)
            heard = monotonic()
        pending = b""


def run(cache, port=None):
    # Imported here so that the Wi-Fi relay needs nothing but Python.
    import serial
    from serial.tools import list_ports

    last = None

    def report(message):
        nonlocal last
        if message != last:
            print(f"USB | {message}", flush=True)
            last = message

    while True:
        if port:
            present, candidates = True, [port]
        else:
            present, candidates = find_ports(list_ports.comports())
        if not present:
            report("No Flipper found. Check that the USB cable carries data.")
        elif not candidates:
            report("Flipper found. Close qFlipper and open Claude Quotas in USB mode.")
        for device in candidates:
            try:
                with serial.Serial(
                    device, 115200, timeout=0.7, write_timeout=2, exclusive=True
                ) as link:
                    if not handshake(link):
                        report(f"{device} is open but Claude Quotas does not answer.")
                        continue
                    report(f"Flipper connected on {device}")
                    serve(link, cache)
                    report("The app stopped asking. Reconnecting.")
            except (serial.SerialException, OSError) as error:
                report(str(error))
        time.sleep(RECONNECT_SECONDS)
