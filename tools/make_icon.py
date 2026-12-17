"""Draw the app's icon as a multi-size .ico, standard library only: the TML coin (appraiser/mark.py) in the Vaal Gold
theme's colours.

    py -3 tools/make_icon.py
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from appraiser.mark import Coin  # noqa: E402

COLOURS = ((14, 12, 9), (201, 163, 91), (233, 208, 143), (255, 246, 218))   # field, bronze, gold, highlight


def ico(images):
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    return head + entries + blobs


if __name__ == "__main__":
    images = [(s, Coin(s, *COLOURS).png()) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "appraiser.ico").write_bytes(ico(images))
    (ROOT / "build").mkdir(exist_ok=True)
    for s, data in images:                                    # previews to look at (not shipped)
        if s in (16, 24, 32, 48, 256):
            (ROOT / "build" / ("icon%d.png" % s)).write_bytes(data)
    print("wrote assets/appraiser.ico")
