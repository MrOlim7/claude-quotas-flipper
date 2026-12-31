"""USB relay, from the command line to a virtual serial port."""
import os
import select
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

from support import RELAY, build_flipper, environment, flipper_reads, install_fake_claude

from quotas.usb import find_ports

try:
    import pty
    import serial  # noqa: F401
except ImportError:
    pty = None


def port(device, location, vid=0x0483, pid=0x5740, manufacturer="Flipper Devices Inc.", serial=None):
    return SimpleNamespace(device=device, location=location, vid=vid, pid=pid,
                           manufacturer=manufacturer, serial_number=serial)


class DetectionTests(unittest.TestCase):
    def test_data_port(self):
        linux = [port("/dev/ttyACM4", "3-2:1.0"), port("/dev/ttyACM9", "3-2:1.2")]
        self.assertEqual(find_ports(linux), (True, ["/dev/ttyACM9"]))
        self.assertEqual(find_ports(linux[:1]), (True, []))
        windows = [port("COM4", "1-3:x.0", manufacturer="Microsoft", serial="flip_Test"),
                   port("COM5", "1-3:x.2", manufacturer="Microsoft", serial="flip_Test")]
        self.assertEqual(find_ports(windows), (True, ["COM5"]))
        mac = [port("/dev/cu.usbmodemflip_Test1", "20-1"), port("/dev/cu.usbmodemflip_Test3", "20-1")]
        self.assertEqual(find_ports(mac)[1][0], "/dev/cu.usbmodemflip_Test3")

    def test_other_devices_are_left_alone(self):
        others = [port("/dev/ttyACM0", "1-1:1.2", vid=0x2341),
                  port("/dev/ttyACM1", "1-2:1.2", manufacturer="STMicroelectronics", serial="1234"),
                  port("/dev/ttyS0", None, vid=None, pid=None, manufacturer=None)]
        self.assertEqual(find_ports(others), (False, []))


@unittest.skipUnless(pty, "needs a Unix system and pyserial")
class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = folder.name
        install_fake_claude(cls.folder)
        cls.flipper = build_flipper(cls.folder)

    def start(self, *options, mode=""):
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, slave)
        relay = subprocess.Popen(
            [sys.executable, "relay.py", "usb", "--port", os.ttyname(slave), *options],
            cwd=RELAY, env=environment(self.folder, FAKE_MODE=mode),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.addCleanup(relay.communicate, timeout=5)
        self.addCleanup(relay.terminate)

    def next_line(self, timeout=8):
        line = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.2)[0]:
                line += os.read(self.master, 1)
                if line.endswith(b"\n") and not line.splitlines()[-1].startswith(b"CL1 M"):
                    return flipper_reads(self.flipper, line)[0]
        self.fail(f"No line received, only {line!r}")

    def connect(self):
        self.assertEqual(self.next_line(), "probe")
        os.write(self.master, b"CL1 READY\n")
        line = self.next_line()
        while line == "probe":  # A slow computer may probe twice before reading the answer.
            line = self.next_line()
        return line

    def test_reading_then_request(self):
        self.start()
        self.assertEqual(self.connect(), "wait")
        self.assertRegex(self.next_line(), r"^reading 27 73[12]\d 64 172\d{3} 0 \| Opus 82 172\d{3}$")
        os.write(self.master, b"noise\nCL")
        time.sleep(1)  # Longer than the serial timeout: the request arrives in two parts.
        os.write(self.master, b"1?\n")
        self.assertRegex(self.next_line(), r"^reading 27 73[12]\d 64 172\d{3} \d \| Opus 82 172\d{3}$")

    def test_demo(self):
        self.start("--demo")
        self.connect()
        self.assertRegex(self.next_line(), r"^demo 27 73[12]\d 64 192\d{3} 0 \| Opus 82 192\d{3} \| Sonnet 35 192\d{3}$")

    def test_error_has_no_value(self):
        self.start(mode="signed-out")
        self.connect()
        self.assertEqual(self.next_line(), "error 7")


if __name__ == "__main__":
    unittest.main()
