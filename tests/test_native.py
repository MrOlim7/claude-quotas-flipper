"""Build and run the C and C++ tests."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from support import ROOT, build_c, build_flipper


class NativeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_flipper_parser_and_screen_text(self):
        subprocess.run([build_flipper(self.folder)], check=True)

    def test_flipper_app_loop(self):
        subprocess.run([build_c(self.folder, "test_app.c", ROOT / "tests/furi")], check=True)

    def test_devboard_led_and_answers(self):
        program = self.folder / "devboard"
        subprocess.run(
            ["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "devboard/src"),
             str(ROOT / "tests/test_devboard.cpp"), "-o", str(program)],
            check=True,
        )
        subprocess.run([str(program)], check=True)

    def test_devboard_firmware(self):
        program = self.folder / "firmware"
        subprocess.run(
            ["c++", "-std=c++17", "-g", "-Wall", "-Wextra", "-Werror",
             "-I", str(ROOT / "devboard/src"), "-I", str(ROOT / "tests/arduino"),
             str(ROOT / "tests/test_firmware.cpp"), "-o", str(program)],
            check=True,
        )
        subprocess.run([str(program)], check=True)


if __name__ == "__main__":
    unittest.main()
