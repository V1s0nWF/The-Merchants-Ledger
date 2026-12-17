"""Draw the app's icon as a multi-size .ico, standard library only: the pop-up's cut-gem mark on a dark tile with
bronze trim, in the Vaal Gold theme (from 32 px a double frame, from 48 px gem studs on the corners, like the Ornate
pop-up).

    py -3 tools/make_icon.py
"""
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BG, ACC, ACC2, LIGHT = (14, 12, 9), (201, 163, 91), (233, 208, 143), (250, 238, 200)
SAMPLES = 4                                     # per axis, per pixel: smooth edges


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def in_tile(x, y, s):
    """Inside the tile: a square with rounded corners."""
    r = s * 0.2
    dx, dy = min(x, s - x), min(y, s - y)
    if dx < 0 or dy < 0:
        return False
    return dx >= r or dy >= r or (r - dx) ** 2 + (r - dy) ** 2 <= r * r


def gem(x, y, cx, cy, r):
    """Distance inside a diamond (rotated square) of radius r, negative outside."""
    return r - (abs(x - cx) + abs(y - cy))


def colour(x, y, s):
    """The colour at a point of an s-pixel icon, or None outside it."""
    if not in_tile(x, y, s):
        return None
    c = s / 2
    line = max(1.0, s * 0.032)                  # stroke width
    edge = min(x, y, s - x, s - y)
    small = s < 24                              # the tray's 16-20 px: no frame, a bigger gem
    if s >= 32 and line * 1.9 < edge < line * 2.5:            # the double frame's thin inner line
        return mix(BG, ACC, 0.5)
    if not small and edge < line:                             # the outer frame
        return ACC
    if s >= 48:                                               # cut-gem studs on the corners
        for sx, sy in ((s * .2, s * .2), (s * .8, s * .2), (s * .2, s * .8), (s * .8, s * .8)):
            d = gem(x, y, sx, sy, s * 0.07)
            if d >= 0:
                return ACC2 if d > s * 0.03 else ACC
    d = gem(x, y, c, c, s * (0.46 if small else 0.36))       # the gem: outline, dark body, bright core
    if 0 <= d < line * 1.4:
        return ACC
    if d >= 0:
        core = gem(x, y, c, c, s * (0.22 if small else 0.17))
        if core >= 0:
            return LIGHT if (x < c and y < c) else ACC2      # one facet catches the light
        return mix(BG, ACC, 0.16)
    return BG


def draw(size):
    rows = []
    for y in range(size):
        row = bytearray([0])                                  # PNG filter byte: none
        for x in range(size):
            r = g = b = a = 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    col = colour(x + (sx + .5) / SAMPLES, y + (sy + .5) / SAMPLES, size)
                    if col:
                        r, g, b, a = r + col[0], g + col[1], b + col[2], a + 1
            row += bytes([r // a, g // a, b // a, round(255 * a / SAMPLES ** 2)]) if a else b"\0\0\0\0"
        rows.append(bytes(row))
    return png(size, b"".join(rows))


def png(size, raw):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(images):
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    return head + entries + blobs


if __name__ == "__main__":
    images = [(s, draw(s)) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "appraiser.ico").write_bytes(ico(images))
    for s, data in images:                                    # previews to look at (not shipped)
        if s in (16, 32, 256):
            (ROOT / "build").mkdir(exist_ok=True)
            (ROOT / "build" / ("icon%d.png" % s)).write_bytes(data)
    print("wrote assets/appraiser.ico")
