"""Draw the app's icon (a gold hexagon) as a multi-size .ico, standard library only.

    py -3 tools/make_icon.py
"""
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCENT = (214, 170, 82)
BG = (20, 17, 13)


def hexagon(cx, cy, r):
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(-90, 270, 60)]


def inside(px, py, poly):
    hit = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def rounded(px, py, size, radius):
    x = min(px, size - px)
    y = min(py, size - py)
    if x >= radius or y >= radius:
        return x >= 0 and y >= 0
    return (radius - x) ** 2 + (radius - y) ** 2 <= radius ** 2


def draw(size):
    c = size / 2
    outer, outer_in = hexagon(c, c, size * 0.40), hexagon(c, c, size * 0.31)
    core = hexagon(c, c, size * 0.19)
    n = 4  # supersampling per axis
    rows = []
    for y in range(size):
        row = bytearray([0])  # PNG filter byte
        for x in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(n):
                for sx in range(n):
                    px, py = x + (sx + .5) / n, y + (sy + .5) / n
                    if not rounded(px, py, size, size * 0.22):
                        continue
                    ring = inside(px, py, outer) and not inside(px, py, outer_in)
                    col = ACCENT if ring or inside(px, py, core) else BG
                    acc[0] += col[0]; acc[1] += col[1]; acc[2] += col[2]; acc[3] += 255
            k = n * n
            a = acc[3] // k
            row += bytes([acc[0] // max(1, acc[3] // 255), acc[1] // max(1, acc[3] // 255), acc[2] // max(1, acc[3] // 255), a]) if a else b"\0\0\0\0"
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
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [(s, draw(s)) for s in sizes]
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "appraiser.ico").write_bytes(ico(images))
    print("wrote assets/appraiser.ico")
