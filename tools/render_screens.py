#!/usr/bin/env python3
"""Draw the app's screens on a computer and check that no text overlaps.

    git clone --depth 1 https://github.com/flipperdevices/flipperzero-firmware
    python tools/render_screens.py flipperzero-firmware <output folder>

The screens come from the app's own drawing code and the firmware's own fonts, with sample values.
They use the exact size and colours of a qFlipper capture, but they are not captures.
Needs a C compiler and Pillow.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

ORANGE, BLACK = (254, 138, 44), (0, 0, 0)
ROOT = Path(__file__).resolve().parents[1]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    fonts = Path(sys.argv[1]).resolve() / "lib/u8g2"
    output = Path(sys.argv[2]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    # The glue files drive the real LCD.
    library = [path for path in fonts.glob("*.c") if path.stem != "u8g2_glue"]
    with tempfile.TemporaryDirectory() as folder:
        program = Path(folder) / "render"
        subprocess.run(
            ["cc", "-std=gnu11", "-O1", "-w", "-ffunction-sections", "-fdata-sections",
             "-Wl,--gc-sections", "-I", ROOT / "flipper", "-I", ROOT / "tools/host", "-I", fonts,
             ROOT / "tools/render_screens.c", ROOT / "flipper/quota_view.c", *library,
             "-o", program],
            check=True,
        )
        subprocess.run([program], cwd=folder, check=True)
        for path in sorted(Path(folder).glob("*.pbm")):
            screen = Image.open(path).convert("L")
            image = Image.new("RGB", screen.size, ORANGE)
            image.paste(BLACK, mask=screen.point(lambda value: 255 if value == 0 else 0))
            image = image.resize((512, 256), Image.NEAREST)
            image.save(output / f"{path.stem}.png", optimize=True)
            print(output / f"{path.stem}.png")


if __name__ == "__main__":
    main()
