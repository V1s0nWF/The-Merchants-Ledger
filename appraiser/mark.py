"""The app's mark: a coin with a milled bronze rim and a TML monogram (The Merchant's Ledger) in Roman capitals
between two ledger rules, drawn as polygons and rasterised to PNG with the standard library. tools/make_icon.py makes
the .ico from it; the settings window draws it in the theme's colours.
"""
import math
import struct
import zlib


def _r(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# Letters of cap height 1, x from 0: (width, convex polygons). Thick stems 0.16, thin strokes 0.075, flat serifs.
LETTERS = {
    "T": (0.80, [_r(0, 0, .80, .075), _r(0, 0, .06, .21), _r(.74, 0, .80, .21), _r(.32, 0, .48, 1),
                 _r(.20, .955, .60, 1)]),
    "M": (1.06, [_r(.07, 0, .145, 1), [(.07, 0), (.23, 0), (.57, 1), (.41, 1)], [(.47, 1), (.55, 1), (.87, 0),
                 (.79, 0)], _r(.84, 0, 1.0, 1), _r(0, .955, .22, 1), _r(.78, .955, 1.06, 1), _r(0, 0, .09, .04),
                 _r(.84, 0, 1.06, .04)]),
    "L": (0.66, [_r(.06, 0, .22, 1), _r(0, 0, .29, .045), _r(.06, .925, .66, 1), _r(.61, .74, .66, 1),
                 _r(0, .955, .06, 1)]),
}


def monogram(cx, cy, h, text="TML", small=0.74, gap=0.07):
    """The letters' polygons in pixels, centred on (cx, cy): the middle letter h tall, the others `small` of it."""
    sizes = [h if i == len(text) // 2 else h * small for i in range(len(text))]
    width = sum(LETTERS[ch][0] * s for ch, s in zip(text, sizes)) + gap * h * (len(text) - 1)
    x, out = cx - width / 2, []
    for ch, s in zip(text, sizes):
        w, polys = LETTERS[ch]
        top = cy - s / 2
        out += [[(x + px * s, top + py * s) for px, py in p] for p in polys]
        x += w * s + gap * h
    return out


def _inside(poly, x, y):
    """Inside a convex polygon, whichever way round its corners go: on the same side of every edge."""
    n, sides = len(poly), set()
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        sides.add((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0) >= 0)
    return len(sides) == 1


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def rgb(colour):
    """'#c9a35b' -> (201, 163, 91); tuples pass through."""
    return colour if isinstance(colour, tuple) else tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


class Coin:
    """The mark at one size. bg: the coin's field, acc: bronze, acc2: gold, light: the letters' highlight."""

    def __init__(self, size, bg, acc, acc2, light):
        self.s, self.bg, self.acc, self.acc2, self.light = size, rgb(bg), rgb(acc), rgb(acc2), rgb(light)
        s = size
        self.tiny = s < 24                                  # tray sizes: a plain rim and a bold M alone
        c = s / 2
        self.letters = monogram(c, c, s * .44, "M", gap=0) if self.tiny else monogram(c, c, s * .30)
        self.boxes = [(min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q))
                      for q in self.letters]
        self.top, self.bottom = c - s * .30, c + s * .30    # the letters' gold runs light at the top

    def colour(self, x, y):
        s, c = self.s, self.s / 2
        r = math.hypot(x - c, y - c) / s                    # distance from the centre, in sizes
        if r > .48:
            return None
        for (x0, y0, x1, y1), q in zip(self.boxes, self.letters):
            if x0 <= x <= x1 and y0 <= y <= y1 and _inside(q, x, y):
                t = min(1, max(0, (y - self.top) / (self.bottom - self.top)))
                return mix(self.light, self.acc2, t ** .7)
        rim = .40 if self.tiny else .415
        if r > rim:
            if s >= 48 and r > .445:                        # milled edge: 60 notches
                a = (math.atan2(y - c, x - c) / (2 * math.pi) * 60) % 1
                return self.acc if a < .5 else mix(self.acc, self.bg, .45)
            return mix(self.acc, self.acc2, .35) if r < rim + .012 * (s >= 48) else self.acc
        if s >= 32 and .375 < r < .375 + max(.012, 1.1 / s):   # the inner ring
            return mix(self.bg, self.acc, .7)
        if not self.tiny and s >= 32:
            for ry in (c - s * .215, c + s * .215):          # the ledger rules, with a gem at each end
                if abs(y - ry) < max(.6, s * .008) and abs(x - c) < s * .2:
                    return mix(self.bg, self.acc, .75)
                for gx in (c - s * .225, c + s * .225):
                    if abs(x - gx) + abs(y - ry) < s * .028:
                        return self.acc2
        return mix(self.bg, self.acc, .13 - .09 * r / rim)  # the field, a little lighter in the middle

    def png(self, samples=4):
        s, rows = self.s, []
        for y in range(s):
            row = bytearray([0])
            for x in range(s):
                r = g = b = a = 0
                for sy in range(samples):
                    for sx in range(samples):
                        col = self.colour(x + (sx + .5) / samples, y + (sy + .5) / samples)
                        if col:
                            r, g, b, a = r + col[0], g + col[1], b + col[2], a + 1
                row += bytes([r // a, g // a, b // a, round(255 * a / samples ** 2)]) if a else b"\0\0\0\0"
            rows.append(bytes(row))
        return png(s, s, b"".join(rows))


def png(w, h, raw):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
