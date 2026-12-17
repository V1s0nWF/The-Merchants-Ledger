"""The price pop-up and the settings window.

The pop-up is one canvas drawn in a single pass (no stacked widgets, so nothing flickers): the item's name and its
numbers as chips, the price with a verdict badge, the mods, the cheapest listings, a one-line footer. Its colours come
from a theme (THEMES), and the Ornate frame dresses it like PoE2's own screens: a double border with gem studs, a
rarity-tinted header, gem separators, serif titles. It fades and slides in, glides to a new height when its content
changes, and fades out. It never takes focus from the game (clicks land on it, keys stay with the game), and it stays
while the mouse is on it.
"""
import math
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser

from . import APP_NAME, CHANGELOG, NOTICE, VERSION
from .appraise import fmt
from . import values
from .trade import fmt_num, value_band


def fit(text, font, width):
    """The text, cut with '…' so it fits in width pixels on one line."""
    f = tkfont.Font(font=font)
    if f.measure(text) <= width:
        return text
    while text and f.measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def number(text):
    """A typed value: '45', '4.5', '' (no limit) or something unreadable (also no limit)."""
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return None


def item_totals(p):
    """'214.2 DPS  ·  115.6 physical  ·  98.6 elemental' or 'Armour 888  ·  Energy Shield 342', '' for neither."""
    dps = ["%s DPS" % fmt_num(p["dps"])] if p.get("dps") else []
    if p.get("pdps") and p.get("edps"):              # only worth splitting when it has both
        dps += ["%s physical" % fmt_num(p["pdps"]), "%s elemental" % fmt_num(p["edps"])]
    defs = ["%s %s%s" % (label, fmt_num(p[key]), "%" if key == "block" else "") for key, label in
            (("ar", "Armour"), ("ev", "Evasion"), ("es", "Energy Shield"), ("block", "Block"), ("spirit", "Spirit"))
            if p.get(key)]
    defs += ["%s +%d%%" % (label, p[key]) for key, label in (("iir", "Rarity"), ("packsize", "Pack Size"),
                                                             ("bonus", "Drop Chance")) if p.get(key)]
    return "  ·  ".join(dps + defs)


CHIP = {"dps": "%s DPS", "pdps": "%s physical", "edps": "%s elemental", "ar": "Armour %s", "ev": "Evasion %s",
        "es": "Energy Shield %s", "block": "Block %s%%", "spirit": "Spirit %s", "iir": "Rarity +%s%%",
        "packsize": "Pack Size +%s%%", "bonus": "Drop Chance +%s%%", "rare_monsters": "Monster Rarity +%s%%",
        "magic_monsters": "Monster Effect +%s%%"}


def short_name(text):
    """'+12 to Dexterity' -> 'Dexterity', 'Adds 1 to 15 Lightning damage to Attacks' -> 'Lightning damage'."""
    text = text.replace(" to Attacks", "").replace("%", " ")
    words = [w for w in text.split() if not any(ch.isdigit() for ch in w)
             and w.lower() not in ("to", "+", "increased", "reduced", "adds", "of", "maximum")]
    return " ".join(words[:3]) or text


def chip_label(m):
    """'88.5 physical' for the row of an item's own number."""
    key, value = m["stat"][0][5:], m["stat"][1]
    return CHIP.get(key, key + " %s") % fmt_num(value)


# Colour schemes. Each is one family: background, panels, lines and text share the hue, the accent and its brighter
# partner sit in it, and even sell / vendor / keep are toned to match, so nothing fights the background (the old
# accents were laid over one fixed blue). Inspired by PoE2's own screens: warm near-black bodies, bronze and gold
# trim on the stash and tooltips, muted earthy colour with one bright accent.
THEMES = {
    "Vaal Gold": dict(bg="#0e0c09", panel="#16130e", hover="#211b13", fg="#ede4d1", fg2="#bcae93", dim="#7d715d",
                      line="#2e2619", acc="#c9a35b", acc2="#e9d08f", good="#93c06c", warn="#dba548", bad="#cc5a4c"),
    "Kalguur Ember": dict(bg="#100b09", panel="#18110e", hover="#231915", fg="#f1e3d6", fg2="#c5aa99",
                          dim="#83695c", line="#35241d", acc="#d97a3f", acc2="#f2b57d", good="#9cc070",
                          warn="#e2a84c", bad="#d95b4b"),
    "Azmeri Verdant": dict(bg="#0a0e0c", panel="#101612", hover="#18211b", fg="#e4ede5", fg2="#aabdae",
                           dim="#6d8072", line="#202b25", acc="#74c29d", acc2="#cfdca4", good="#84d092",
                           warn="#d9b55c", bad="#d2685c"),
    "Wraeclast Night": dict(bg="#0b0f15", panel="#101722", hover="#18222f", fg="#e8edf3", fg2="#a9b4c2",
                            dim="#6f7c8c", line="#1f2833", acc="#62b6c8", acc2="#cdbd8e", good="#5fc98d",
                            warn="#e2b65a", bad="#e06a7a"),
    "Ezomyte Ash": dict(bg="#0d0d0e", panel="#151517", hover="#1e1e21", fg="#ebebeb", fg2="#b2b2b6", dim="#75757a",
                        line="#2b2b2f", acc="#aab6c9", acc2="#dcd5c6", good="#8ec59c", warn="#d6b066", bad="#d26d6d"),
}
THEME_NOTES = {"Vaal Gold": "Vaal Gold: warm black and bronze, like the stash and tooltips.",
               "Kalguur Ember": "Kalguur Ember: forge-dark umber with ember orange.",
               "Azmeri Verdant": "Azmeri Verdant: deep forest green with jade and moss gold.",
               "Wraeclast Night": "Wraeclast Night: cold slate with muted teal and brass.",
               "Ezomyte Ash": "Ezomyte Ash: plain graphite with steel and bone."}
DEFAULT_THEME = "Vaal Gold"
OLD_THEMES = {"Teal": "Wraeclast Night", "Gold": "Vaal Gold", "Ember": "Kalguur Ember", "Violet": "Wraeclast Night",
              "Azure": "Ezomyte Ash"}                  # names before 0.5: a saved choice keeps a close match
# Item rarities keep the game's own meaning (and close to its colours) in every theme
RARITY = {"Unique": "#d4884b", "Rare": "#e8d36a", "Magic": "#8f9bff", "Gem": "#3cc2b6", "Currency": "#c9b98f"}
VERDICT = {}
BG = PANEL = HOVER = FG = FG2 = DIM = LINE = GOOD = WARN = BAD = ""   # the chosen theme's, set by accent()
HEAD, TEXT, SERIF = "Bahnschrift", "Segoe UI", "Palatino Linotype"   # Palatino: Windows' closest to PoE's Fontin
KEY = "#010203"            # painted in this colour = see-through: the rounded corners
FADE_IN, FADE_OUT, GLIDE = 0.16, 0.28, 0.16   # seconds: appear quickly, leave gently
GRACE = 0.7                # seconds the pop-up stays after the mouse leaves it


def theme_name(settings):
    name = settings.get("theme") or DEFAULT_THEME
    name = OLD_THEMES.get(name, name)
    return name if name in THEMES else DEFAULT_THEME


def accent(settings):
    """Switch every colour to the chosen scheme (module-wide: the pop-up and settings draw from these), and return
    its (accent, bright accent)."""
    t = THEMES[theme_name(settings)]
    globals().update(BG=t["bg"], PANEL=t["panel"], HOVER=t["hover"], FG=t["fg"], FG2=t["fg2"], DIM=t["dim"],
                     LINE=t["line"], GOOD=t["good"], WARN=t["warn"], BAD=t["bad"])
    VERDICT.update(market=t["good"], vendor=t["bad"], keep=t["warn"], unknown=t["dim"])
    return t["acc"], t["acc2"]


def ornate(settings):
    return settings.get("frame", "Ornate") == "Ornate"


def place(cursor, W, H, area):
    """Where a W x H pop-up goes: right of the cursor (the game's own tooltip is on it), or left when there's no room,
    a little above it, and always inside the monitor's work area (left, top, right, bottom)."""
    (cx, cy), (left, top, right, bottom) = cursor, area
    x = cx + 28 if cx + 28 + W < right else max(left, cx - W - 28)
    return x, max(top, min(cy - 60, bottom - H - 10))


def diamond(cx, cy, r):
    return [cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy]


accent({})                 # the default scheme until settings say otherwise


def smooth(p):
    return p * p * (3 - 2 * p)  # smoothstep: gentle start and end


def blend(a, b, t):
    """Mix two '#rrggbb' colours: t=0 gives a, t=1 gives b."""
    ca, cb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


def rounded(x0, y0, x1, y1, r):
    """Points for a rounded rectangle drawn as a smoothed polygon (each straight edge's ends doubled)."""
    return [x0 + r, y0, x0 + r, y0, x1 - r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1 - r,
            x1, y1, x1 - r, y1, x1 - r, y1, x0 + r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y1 - r, x0, y0 + r,
            x0, y0 + r, x0, y0]


def hexagon(cx, cy, r):
    return [v for a in range(-90, 270, 60) for v in (cx + r * math.cos(math.radians(a)),
                                                     cy + r * math.sin(math.radians(a)))]


class Popup:
    def __init__(self, root, win, settings):
        self.win, self.settings = win, settings
        self.top = tk.Toplevel(root, bg=KEY)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.c = tk.Canvas(self.top, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack()
        self.alpha, self.visible, self.mapped = 0.0, False, False
        self.fade = self.glide = None
        self.size = (0, 0)
        self.pos = (0, 0)
        self.hide_at = 0.0
        self.r = self.item = None
        self.on_toggle = self.on_live = self.on_search = self.on_listing = None
        self.editing, self.entries, self.typed, self.notes, self.game = False, {}, {}, {}, None
        self.spin = None
        self.animating = self.ticking = self.compact = self.show_all = False
        self.k = 1.0                                   # the size setting, as last drawn (the frame redraws with it)
        self.area = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())   # the monitor it shows on

    # ------------------------------------------------------------------ what it shows
    def show_checking(self, item, text="Checking prices...", failed=False):
        self.end_edit(refocus=False)
        self.r, self.item = None, item
        self.draw(item, None, text, spinning=not failed)
        self.appear(keep_open=not failed)

    def busy(self, text="Searching...", spinning=True):
        """A mod was ticked: the same pop-up, the verdict box saying a search is coming or running."""
        if self.r:
            self.draw(self.r["item"], self.r, text, spinning)
            self.hide_at = time.monotonic() + 30

    def waiting(self, item, text):
        """A search held back by the trade site's limit: say how long, in place, if this item is still shown."""
        if self.item is item and not self.editing and self.visible:
            self.draw(item, self.r, text, spinning=False)
            if self.r:
                self.hide_at = time.monotonic() + 30

    def show_result(self, r, on_toggle, on_live=None, on_search=None, on_listing=None):
        was_editing = self.editing
        self.end_edit(refocus=was_editing)             # a search from the editor: back to the game
        if self.r and self.r["item"] is r["item"] and self.r.get("trend") and not r.get("trend"):
            r = dict(r, trend=self.r["trend"])        # the item's price trend outlives a re-search: keep its line
        if not (self.r and self.r["item"] is r["item"]):
            self.show_all = False                     # a new item starts with its weak mods folded
        self.r, self.item, self.on_toggle, self.on_live = dict(r), r["item"], on_toggle, on_live
        self.on_search, self.on_listing, self.notes = on_search, on_listing, {}
        self.draw(r["item"], self.r)
        self.appear()

    # ------------------------------------------------------------------ editing values (like EE2's filters)
    def start_edit(self):
        """Type your own min and max for each row. The pop-up takes the keyboard until you search or cancel."""
        if not self.r or self.editing:
            return
        self.game = self.win.foreground()
        self.editing = True
        self.win.allow_focus(self.top.winfo_id())
        self.draw(self.r["item"], self.r)
        self.hide_at = time.monotonic() + 600
        self.top.focus_force()
        first = next(iter(self.entries.values()), None)
        if first:
            first[0].focus_set()
            first[0].select_range(0, "end")

    def end_edit(self, refocus=True):
        if not self.editing:
            return
        self.editing = False
        for child in [e for pair in self.entries.values() for e in pair]:
            child.destroy()
        self.entries, self.typed = {}, {}
        self.win.catch_clicks(self.top.winfo_id())     # clicks only again: the keyboard goes back to the game
        if refocus:
            self.win.focus(self.game)

    def cancel_edit(self):
        self.end_edit()
        if self.r:
            self.draw(self.r["item"], self.r)
            self.hide_at = time.monotonic() + float(self.settings.get("popup_seconds", 3))

    def run_edit(self):
        """Search with the ticked rows and the values typed in."""
        if not (self.r and self.on_search):
            return
        bounds = {}
        for i, (lo, hi) in self.entries.items():
            if i in self.r["chosen"]:
                bounds[i] = (number(lo.get()), number(hi.get()))
        self.busy("Searching with your values...")
        self.on_search(set(self.r["chosen"]), bounds)

    def show_folded(self):
        """'+N more': show every mod (until the next item)."""
        self.show_all = True
        if self.r:
            self.draw(self.r["item"], self.r)

    def listing_state(self, listing_id, state):
        """The answer to 'is this listing still up?': open the search, or say it's gone."""
        if not self.r or listing_id not in [x.get("id") for x in self.r["rows"]]:
            return                                     # an answer about an item that's no longer showing
        if state is False:
            self.notes[listing_id] = "SOLD"
        else:
            self.notes.pop(listing_id, None)
            webbrowser.open(self.r["link"])
        self.draw(self.r["item"], self.r)

    def flip(self, i):
        """Tick or untick a mod: show it at once, then search again."""
        if not self.r:
            return
        self.r["chosen"] = set(self.r["chosen"]) ^ {i}
        if self.editing:                               # editing: just tick it; Search uses it with the values typed
            self.draw(self.r["item"], self.r)
            return
        if self.on_toggle:
            self.on_toggle(set(self.r["chosen"]))

    # ------------------------------------------------------------------ drawing
    def fonts(self):
        k = float(self.settings.get("scale", 100)) / 100

        def f(family, size, bold=False):
            return (family, max(7, round(size * k)), "bold" if bold else "normal")
        if ornate(self.settings):                      # the game's look: serif names, price and headings
            return k, {"name": f(SERIF, 14, True), "value": f(SERIF, 21, True), "head": f(SERIF, 8, True),
                       "text": f(TEXT, 9), "tiny": f(TEXT, 8), "row": f(TEXT, 9), "rowb": f(HEAD, 10, True),
                       "tag": f(HEAD, 7, True)}
        return k, {"name": f(HEAD, 13, True), "value": f(HEAD, 20, True), "head": f(HEAD, 8, True),
                   "text": f(TEXT, 9), "tiny": f(TEXT, 8), "row": f(TEXT, 9), "rowb": f(HEAD, 10, True),
                   "tag": f(HEAD, 7, True)}

    def draw(self, item, r, status=None, spinning=True, cap=None, compact=False):
        """Draw the whole pop-up. If it would be taller than the screen, draw it again more compactly: mods on one
        line each, then fewer listings (they're all on the trade site anyway)."""
        self.compact = compact
        if not self.mapped:                            # about to show: on the monitor the cursor is on
            cx, cy = self.win.cursor() or (100, 100)
            self.area = (self.win.work_area(cx, cy) if hasattr(self.win, "work_area") else None) or (
                0, 0, self.top.winfo_screenwidth(), self.top.winfo_screenheight())
        c = self.c
        c.delete("all")
        self.spin = None
        k, F = self.fonts()
        acc, acc2 = accent(self.settings)
        W, pad = int(350 * k), int(16 * k)
        inner = W - 2 * pad
        y = pad

        # header: a mark (a cut gem when ornate, else a hexagon), the name in its rarity colour, close
        fancy = ornate(self.settings)
        hx, hy = pad + 7 * k, y + 10 * k
        if fancy:
            c.create_polygon(diamond(hx, hy, 8 * k), outline=acc, fill=blend(BG, acc, 0.12),
                             width=max(1, round(1.3 * k)))
            c.create_polygon(diamond(hx, hy, 3.6 * k), outline="", fill=acc2)
        else:
            c.create_polygon(hexagon(hx, hy, 7 * k), outline=acc, fill="", width=max(1, round(1.6 * k)))
            c.create_polygon(hexagon(hx, hy, 2.6 * k), outline="", fill=acc)
        tx = pad + 24 * k
        name = c.create_text(tx, y, anchor="nw", text=item["name"] or item["base"], font=F["name"],
                             fill=RARITY.get(item["rarity"], FG), width=inner - 50 * k)
        close = c.create_text(W - pad + 2 * k, y - 2 * k, anchor="ne", text="✕", font=F["text"], fill=DIM,
                              tags=("close",))
        self.hover(close, DIM, FG)
        c.tag_bind("close", "<Button-1>", lambda e: self.hide())
        y = c.bbox(name)[3] + 1 * k
        bits = [item["base"]] if item["base"] != item["name"] else []
        bits += ["item level %d" % item["ilvl"]] if item["ilvl"] else []
        bits += ["stack of %d" % item["stack"]] if item["stack"] else []
        if bits:
            t = c.create_text(tx, y, anchor="nw", text="  ·  ".join(bits), font=F["tiny"], fill=DIM, width=inner)
            y = c.bbox(t)[3]
        # the item's own DPS / defences: chips to tick for the search once there's a result, else plain text
        chips = [(i, m) for i, m in enumerate(r["mods"]) if m.get("kind") == "property" and m["stat"]] if r else []
        if chips and not self.editing:
            y = self.prop_chips(tx, y + 5 * k, chips, r["chosen"], F, k, W - pad)
        elif item_totals(item["props"]):
            t = c.create_text(tx, y + 3 * k, anchor="nw", text=item_totals(item["props"]), font=F["rowb"], fill=FG,
                              width=inner)
            y = c.bbox(t)[3]
        flags = (("corrupted", "TWICE CORRUPTED" if item.get("twice_corrupted") else "CORRUPTED", BAD),
                 ("sanctified", "SANCTIFIED", acc2), ("mutated", "VAAL", BAD), ("fractured", "FRACTURED", acc2),
                 ("mirrored", "MIRRORED", FG2), ("unid", "UNIDENTIFIED", WARN))
        badges = [(label, col) for flag, label, col in flags if item.get(flag)]
        badges += [("%d UNREVEALED" % item["veiled"], WARN)] if item.get("veiled") else []
        badges += [("%d%% QUALITY" % item["quality"], FG2)] if item["quality"] else []
        if badges:
            y = self.badges(tx, y + 5 * k, badges, F, k)
        y += 12 * k
        if fancy:            # the header as a plate faintly tinted by rarity, closed by a separator with a gem
            sy = y - 3 * k
            band = c.create_rectangle(5 * k, 5 * k, W - 5 * k, sy, outline="",
                                      fill=blend(BG, RARITY.get(item["rarity"], acc), 0.07))
            c.tag_lower(band)
            self.separator(sy, W, pad, k, acc, acc2)
            y += 9 * k

        # the price, big, the other currencies beside it, the verdict as a small badge at the right ("—" without a
        # price). Under it one line of fixed height: a search running or waiting, else what items like it ask (the
        # market model) or where the price is heading. It never changes size, so the mods below never move.
        if r:
            kind, text = r["verdict"]
            ex, _, rest = r["money"].partition(" · ") if r.get("money") else ("—", "", "")
            v = c.create_text(pad, y, anchor="nw", text=ex, font=F["value"], fill=FG2 if status else FG)
            b = c.bbox(v)
            c.create_text(b[2] + 12 * k, b[3] - 6 * k, anchor="sw", text=rest.replace(" · ", "   "),
                          font=F["text"], fill=acc2)
            label = {"market": "SELL", "vendor": "VENDOR", "keep": "KEEP"}.get(kind)
            if label:
                col = DIM if status else VERDICT[kind]
                t = c.create_text(W - pad - 8 * k, b[3] - 8 * k, anchor="se", text=label, font=F["head"], fill=col)
                x0, y0, x1, y1 = c.bbox(t)
                c.create_polygon(rounded(x0 - 8 * k, y0 - 4 * k, x1 + 8 * k, y1 + 4 * k, 6 * k), smooth=True,
                                 fill=blend(BG, col, 0.14), outline=blend(BG, col, 0.5))
                c.tag_raise(t)
            y = b[3] + 3 * k
            if status:
                x0 = pad
                if spinning:
                    self.spin = (c.create_arc(pad, y + 2 * k, pad + 10 * k, y + 12 * k, start=0, extent=270,
                                              style="arc", outline=acc, width=max(2, round(1.6 * k))), 0)
                    self.animate()
                    x0 += 16 * k
                c.create_text(x0, y, anchor="nw", text=fit(status, F["tiny"], inner - 16 * k), font=F["tiny"],
                              fill=FG2 if spinning else WARN)
            elif r.get("model_line"):                  # what items like it ask, next to what the cheapest one asks
                c.create_text(pad, y, anchor="nw", text=fit(r["model_line"], F["tiny"], inner), font=F["tiny"],
                              fill=FG2)
            elif r.get("trend"):                       # where poe2scout's price has been heading
                pct, span = r["trend"]
                mark, col = ("▲", GOOD) if pct >= 3 else ("▼", BAD) if pct <= -3 else ("●", FG2)
                words = "steady" if mark == "●" else "%s %d%%" % (mark, abs(pct))
                c.create_text(pad, y, anchor="nw", text="%s over the last %s" % (words, span), font=F["tiny"],
                              fill=col)
            y += 16 * k
            if kind in ("keep", "unknown"):            # no price, or currency: say what to do with it
                detail = text.partition(": ")[2] or text
                t = c.create_text(pad, y, anchor="nw", text=fit(detail[:1].upper() + detail[1:], F["tiny"], inner),
                                  font=F["tiny"], fill=DIM)
                y = c.bbox(t)[3] + 2 * k
            y += 6 * k
        elif status:                                   # the first check of an item: no price yet
            if spinning:
                self.spin = (c.create_arc(pad, y, pad + 14 * k, y + 14 * k, start=0, extent=270, style="arc",
                                          outline=acc, width=max(2, round(2 * k))), 0)
                self.animate()
            t = c.create_text(pad + (22 * k if spinning else 0), y + 7 * k, anchor="w", text=status, font=F["text"],
                              fill=FG2 if spinning else WARN)
            y = max(c.bbox(t)[3], y + 14 * k) + 8 * k

        # mods: tick to search again. The item's own numbers are the chips up top (rows only in the editor, for their
        # min and max); junk and low-tier mods that aren't ticked fold into one "+N more" row.
        shown = [i for i, m in enumerate(r["mods"]) if self.editing or m.get("kind") != "property"] if r else []
        folded = [] if self.editing or self.show_all else [
            i for i in shown if i not in r["chosen"] and (not r["mods"][i]["stat"] or r["mods"][i].get("weight", 0) < 0
                                                          or values.grade(r["mods"][i].get("tier")) == "low")]
        folded = folded if len(folded) >= 2 else []
        if shown or (chips and self.on_search):         # a plain base: only its numbers, still editable
            if self.editing:                           # keep what was typed across a redraw
                self.typed.update({i: (lo.get(), hi.get()) for i, (lo, hi) in self.entries.items()})
            for child in [e for pair in self.entries.values() for e in pair]:
                child.destroy()
            self.entries = {}
            title = "Filters" if self.editing else "Mods"
            y = self.section(y + 8 * k, title, "", F, W, pad, k)
            if not self.editing and self.on_search and any(m["stat"] for m in r["mods"]):
                e = c.create_text(W - pad - 2 * k, y - 6 * k, anchor="se", text="EDIT VALUES", font=F["head"],
                                  fill=acc, tags=("edit",))
                self.hover(e, acc, acc2)
                c.tag_bind("edit", "<Button-1>", lambda e: self.start_edit())
            top = y
            y += 4 * k
            if not shown:
                t = c.create_text(pad + 14 * k, y + 3 * k, anchor="nw", font=F["row"], fill=DIM,
                                  text="No mods: tick its numbers above, or edit their values")
                y = c.bbox(t)[3] + 4 * k
            for i in shown:
                if i not in folded:
                    y = self.mod_row(i, r["mods"][i], i in r["chosen"], y, F, W, pad, k, acc, acc2,
                                     r.get("filters", {}).get(i))
            if folded:                                 # the rest, one click away
                names = ", ".join(dict.fromkeys(short_name(r["mods"][i]["text"]) for i in folded))
                t = c.create_text(pad + 14 * k, y + 3 * k, anchor="nw", font=F["row"], fill=DIM, tags=("more",),
                                  text=fit("+%d more  ·  %s" % (len(folded), names), F["row"], inner - 24 * k))
                y1 = c.bbox(t)[3] + 4 * k
                self.row_box("more", y, y1, W, pad, k, self.show_folded)
                y = y1
            if self.editing:
                y = self.edit_buttons(y + 6 * k, F, W, pad, k, acc)
            y += 4 * k
            self.panel(pad, top, W - pad, y, k)

        # the cheapest listings
        rows = r["rows"][:int(self.settings.get("listings", 3)) if cap is None else cap] if r else []
        if rows:
            y = self.section(y + 10 * k, "Cheapest of %d listed" % r["total"], "", F, W, pad, k)
            top = y
            y += 4 * k
            for n, x in enumerate(rows):
                y = self.listing_row(n, x, r["link"], y, F, W, pad, k, acc2)
            y += 4 * k
            self.panel(pad, top, W - pad, y, k)

        # notes about this search (they change with each one, so they sit down here); how it searched and the
        # listed range are for the --check output: the listings above say it
        notes = ([(l, DIM) for l in r["lines"] if not l.startswith(("Searched:", "Listed from"))] +
                 ([(r["error"], WARN)] if r["error"] else [])) if r else []
        if notes:
            y += 10 * k
            for line, col in notes:
                t = c.create_text(pad + 2 * k, y, anchor="nw", text=line, font=F["tiny"], fill=col, width=inner)
                y = c.bbox(t)[3] + 2 * k

        # footer, one line: the trade site (or live listings) on the left; where the price came from when it isn't
        # live listings, and the searches left, on the right
        if r:
            y += 12 * k
            bottom = y
            if r["link"]:
                go = c.create_text(pad, y, anchor="nw", text="OPEN ON TRADE SITE  ↗", font=F["head"], fill=acc,
                                   tags=("go",))
                self.hover(go, acc, acc2)
                c.tag_bind("go", "<Button-1>", lambda e: webbrowser.open(r["link"]))
                bottom = c.bbox(go)[3]
            elif r.get("can_go_live") and self.on_live:
                live = c.create_text(pad, y, anchor="nw", text="CHECK LIVE LISTINGS  ↻", font=F["head"], fill=acc,
                                     tags=("live",))
                self.hover(live, acc, acc2)
                c.tag_bind("live", "<Button-1>", lambda e: (self.busy("Checking live listings..."), self.on_live()))
                bottom = c.bbox(live)[3]
            right = [{"poe2scout": "poe2scout", "history": "poe2scout history", "model": "market model"}.get(
                r["source"], "")]
            b = r.get("budget")
            if b:
                right.append("%d/%d searches" % (b[0], b[1]))
            text = "  ·  ".join(x for x in right if x)
            if text:
                t = c.create_text(W - pad, y + 1 * k, anchor="ne", text=text, font=F["tiny"],
                                  fill=WARN if b and b[0] <= 2 else DIM)
                bottom = max(bottom, c.bbox(t)[3])
            y = bottom
        H = int(y + pad)
        if H > self.area[3] - self.area[1] - 40:
            if not compact:
                return self.draw(item, r, status, spinning, cap, compact=True)
            if rows:
                return self.draw(item, r, status, spinning, len(rows) - 1, compact=True)
        self.k = k
        self.frame(W, H)
        self.resize(W, H)

    def frame(self, W, H):
        """The outline at height H (redrawn as the height glides): a rounded panel with a 1-pixel accent border, or
        (ornate) a nearly square double border, accent outside and a faint line inside, with a cut-gem stud on each
        corner, like the trim on the game's stash and tooltips."""
        c, k = self.c, self.k
        acc, acc2 = accent(self.settings)
        c.delete("frame")
        if ornate(self.settings):
            shape = c.create_polygon(rounded(0.5, 0.5, W - 1.5, H - 1.5, 4 * k), smooth=True, fill=BG, outline=acc,
                                     tags=("frame",))
            # drawn on top but "disabled": Tk would otherwise count the inner border as under the mouse anywhere
            # inside it, and no click (close, ticks, chips, listings) would reach what's beneath (0.5.0's bug)
            c.create_polygon(rounded(4 * k, 4 * k, W - 4 * k, H - 4 * k, 2 * k), smooth=True, fill="",
                             outline=blend(BG, acc, 0.3), tags=("frame",), state="disabled")
            for x, y in ((5 * k, 5 * k), (W - 5 * k, 5 * k), (5 * k, H - 5 * k), (W - 5 * k, H - 5 * k)):
                c.create_polygon(diamond(x, y, 4.5 * k), fill=BG, outline=acc, tags=("frame",), state="disabled")
                c.create_polygon(diamond(x, y, 1.8 * k), fill=acc2, outline="", tags=("frame",), state="disabled")
        else:
            shape = c.create_polygon(rounded(0.5, 0.5, W - 1.5, H - 1.5, 12 * k), smooth=True, fill=BG, outline=acc,
                                     tags=("frame",))
        c.tag_lower(shape)

    def prop_chips(self, x, y, chips, chosen, F, k, right):
        """The item's DPS / armour... as chips: lit when the search uses them, click to tick or untick. Returns the
        y under them."""
        c, acc, bottom, x0 = self.c, accent(self.settings)[0], y, x
        for i, m in chips:
            on = i in chosen
            tag = "chip%d" % i
            t = c.create_text(x + 7 * k, y + 3 * k, anchor="nw", text=chip_label(m), font=F["rowb"],
                              fill=FG if on else FG2, tags=(tag,))
            a, b, x1, y1 = c.bbox(t)
            if x1 + 7 * k > right and x > x0:          # no room: next line
                x, y = x0, bottom + 4 * k
                c.coords(t, x + 7 * k, y + 3 * k)
                a, b, x1, y1 = c.bbox(t)
            box = c.create_polygon(rounded(a - 7 * k, b - 3 * k, x1 + 7 * k, y1 + 3 * k, 5 * k), smooth=True,
                                   fill=blend(BG, acc, 0.18) if on else BG, outline=acc if on else LINE, tags=(tag,))
            c.tag_raise(t)
            c.tag_bind(tag, "<Button-1>", lambda e, i=i: self.flip(i))
            c.tag_bind(tag, "<Enter>", lambda e, b=box: (c.configure(cursor="hand2"), c.itemconfigure(b, width=2)))
            c.tag_bind(tag, "<Leave>", lambda e, b=box: (c.configure(cursor=""), c.itemconfigure(b, width=1)))
            x, bottom = x1 + 14 * k, max(bottom, y1 + 3 * k)
        return bottom

    def badges(self, x, y, badges, F, k):
        """Small outlined tags (CORRUPTED, 20% QUALITY...) in a row; returns the y under them."""
        c, bottom = self.c, y
        for label, col in badges:
            t = c.create_text(x + 6 * k, y + 2 * k, anchor="nw", text=label, font=F["tag"], fill=col)
            x0, y0, x1, y1 = c.bbox(t)
            c.create_polygon(rounded(x0 - 6 * k, y0 - 2 * k, x1 + 6 * k, y1 + 2 * k, 4 * k), smooth=True,
                             fill=blend(BG, col, 0.12), outline=blend(BG, col, 0.5))
            c.tag_raise(t)
            x, bottom = x1 + 12 * k, max(bottom, y1 + 2 * k)
        return bottom

    def separator(self, y, W, pad, k, acc, acc2):
        """A thin rule across the pop-up with a cut gem in the middle and a stud at each end."""
        c, mid = self.c, W / 2
        c.create_line(pad, y, mid - 7 * k, y, fill=blend(BG, acc, 0.45))
        c.create_line(mid + 7 * k, y, W - pad, y, fill=blend(BG, acc, 0.45))
        for x in (pad, W - pad):
            c.create_polygon(diamond(x, y, 1.8 * k), fill=blend(BG, acc, 0.7), outline="")
        c.create_polygon(diamond(mid, y, 4.2 * k), fill=BG, outline=acc)
        c.create_polygon(diamond(mid, y, 1.8 * k), fill=acc2, outline="")

    def section(self, y, title, right, F, W, pad, k):
        """A section title: plain small caps, or (ornate) a gem bullet and a rule running to the right edge."""
        c = self.c
        if ornate(self.settings):
            acc, _ = accent(self.settings)
            c.create_polygon(diamond(pad + 4 * k, y + 6 * k, 3 * k), fill=acc, outline="")
            t = c.create_text(pad + 12 * k, y, anchor="nw", text=title.upper(), font=F["head"], fill=FG2)
            x0, y0, x1, y1 = c.bbox(t)
            r = c.create_text(W - pad - 2 * k, y + 1 * k, anchor="ne", text=right, font=F["tiny"], fill=DIM)
            end = (c.bbox(r)[0] - 8 * k) if right else W - pad
            c.create_line(x1 + 8 * k, (y0 + y1) / 2, end, (y0 + y1) / 2, fill=LINE)
            return y1 + 6 * k
        t = c.create_text(pad + 2 * k, y, anchor="nw", text=title.upper(), font=F["head"], fill=FG2)
        c.create_text(W - pad - 2 * k, y + 1 * k, anchor="ne", text=right, font=F["tiny"], fill=DIM)
        return c.bbox(t)[3] + 6 * k

    def panel(self, x0, y0, x1, y1, k):
        p = self.c.create_polygon(rounded(x0, y0, x1, y1, 8 * k), smooth=True, fill=PANEL, outline=LINE)
        self.c.tag_lower(p)

    def hover(self, item, normal, lit):
        self.c.tag_bind(item, "<Enter>", lambda e: (self.c.itemconfigure(item, fill=lit),
                                                    self.c.configure(cursor="hand2")))
        self.c.tag_bind(item, "<Leave>", lambda e: (self.c.itemconfigure(item, fill=normal),
                                                    self.c.configure(cursor="")))

    def row_box(self, tag, y0, y1, W, pad, k, action):
        """A row that lights up under the mouse and does something when clicked. Items tagged <tag>_hover show only
        while the mouse is on the row, in place of those tagged <tag>_rest."""
        c = self.c
        box = c.create_polygon(rounded(pad + 4 * k, y0, W - pad - 4 * k, y1, 5 * k), smooth=True, fill=PANEL,
                               outline="", tags=(tag,))
        c.tag_lower(box)

        def lit(on):
            c.itemconfigure(box, fill=HOVER if on else PANEL)
            c.configure(cursor="hand2" if on else "")
            c.itemconfigure(tag + "_hover", state="normal" if on else "hidden")
            c.itemconfigure(tag + "_rest", state="hidden" if on else "normal")
        c.tag_bind(tag, "<Enter>", lambda e: lit(True))
        c.tag_bind(tag, "<Leave>", lambda e: lit(False))
        c.tag_bind(tag, "<Button-1>", lambda e: action())

    def edit_buttons(self, y, F, W, pad, k, acc):
        c = self.c
        for tag, text, x1, fill, colour, action in (
                ("search", "SEARCH  ⏎", W - pad - 12 * k, acc, BG, self.run_edit),
                ("cancel", "CANCEL", None, PANEL, FG2, self.cancel_edit)):
            right = x1 if x1 else self.edit_left - 10 * k
            t = c.create_text(right - 12 * k, y + 5 * k, anchor="ne", text=text, font=F["head"], fill=colour,
                              tags=(tag,))
            x0, y0, xx1, y1 = c.bbox(t)
            c.create_polygon(rounded(x0 - 12 * k, y0 - 5 * k, xx1 + 12 * k, y1 + 5 * k, 6 * k), smooth=True,
                             fill=fill, outline=acc, tags=(tag,))
            c.tag_raise(t)
            c.tag_bind(tag, "<Button-1>", lambda e, a=action: a())
            c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))
            self.edit_left = x0 - 12 * k
        return y1 + 9 * k

    def mod_row(self, i, m, on, y, F, W, pad, k, acc, acc2, used=None):
        """[tick] [tier] mod text ........ searched range. A gold dot marks the slot's key mods."""
        c = self.c
        tag = "mod%d" % i
        x = pad + 14 * k
        tx = x + 46 * k                                # the text starts after the tick box and the tier column
        room = 150 * k if self.editing else 58 * k
        text = m["text"] if len(m["text"]) <= 54 else m["text"][:52] + "…"
        if self.compact:                               # one line each, cut to fit beside the values
            text = fit(text, F["row"], W - pad - tx - room)
        if not m["stat"]:
            t = c.create_text(tx, y + 3 * k, anchor="nw", text=text, font=F["row"], fill=DIM,
                              width=W - pad - tx - 12 * k)
            c.create_text(x, y + 4 * k, anchor="nw", text="–", font=F["row"], fill=DIM)
            return c.bbox(t)[3] + 4 * k
        if m.get("weight", 0) >= 3 and m["kind"] != "property":   # the mod that sets the price on this item
            c.create_oval(pad + 4 * k, y + 8 * k, pad + 8 * k, y + 12 * k, fill=WARN, outline="", tags=(tag,))
        s_ = 12 * k
        c.create_polygon(rounded(x, y + 4 * k, x + s_, y + 4 * k + s_, 3 * k), smooth=True, tags=(tag,),
                         fill=acc if on else PANEL, outline=acc if on else DIM)
        if on:
            c.create_line(x + 3 * k, y + 4 * k + s_ * .55, x + s_ * .42, y + 4 * k + s_ * .8, x + s_ - 2.5 * k,
                          y + 4 * k + s_ * .25, fill=BG, width=max(2, round(1.8 * k)), tags=(tag,))
        tier = m.get("tier")
        if tier and tier[0] and tier[1] != 1:          # the tier as a small chip (not for single-tier mods)
            grade = values.grade(tier)
            colour = {"top": WARN, "good": FG2}.get(grade, DIM)
            chip = c.create_text(x + 20 * k + 10 * k, y + 5 * k, anchor="n", text="T%d" % tier[0], font=F["tag"],
                                 fill=colour, tags=(tag,))
            x0, y0, x1, y1 = c.bbox(chip)
            c.create_polygon(rounded(x0 - 4 * k, y0 - 1 * k, x1 + 4 * k, y1 + 1 * k, 3 * k), smooth=True,
                             fill=blend(PANEL, colour, 0.15), outline=blend(PANEL, colour, 0.5), tags=(tag,))
            c.tag_raise(chip)
        weak = m.get("weight", 0) < 0 or values.grade(tier) == "low"
        t = c.create_text(tx, y + 3 * k, anchor="nw", text=text, font=F["row"],
                          fill=FG if on else (DIM if weak else FG2), width=W - pad - tx - room, tags=(tag,))
        right = W - pad - 12 * k
        if self.editing:                               # min and max boxes, filled with what was searched
            lo, hi = used if used else value_band(m["stat"][1], float(self.settings.get("roll_percent", 80)) / 100,
                                                  m.get("kind") == "property")
            shown = self.typed.get(i) or tuple("" if v is None else "%g" % v for v in (lo, hi))
            boxes = []
            for value in (shown[1], shown[0]):
                e = tk.Entry(c, width=6, font=F["row"], bg=BG, fg=FG, insertbackground=FG, relief="flat",
                             justify="right", highlightthickness=1, highlightbackground=LINE, highlightcolor=acc)
                e.insert(0, value)
                e.bind("<Return>", lambda ev: self.run_edit())
                e.bind("<Escape>", lambda ev: self.cancel_edit())
                c.create_window(right, y + 2 * k, anchor="ne", window=e)
                c.update_idletasks()
                right -= e.winfo_reqwidth() + 6 * k
                boxes.append(e)
            self.entries[i] = (boxes[1], boxes[0])
        else:
            if on and used and any(v is not None for v in used):
                shown = "–".join("" if v is None else "%g" % v for v in used)
                c.create_text(right, y + 5 * k, anchor="ne", text=shown, font=F["tiny"], fill=acc2,
                              tags=(tag, tag + "_rest"))
            elif m.get("kind", "explicit") not in ("explicit", "property"):
                c.create_text(right, y + 5 * k, anchor="ne", text=m["kind"], font=F["tiny"], fill=DIM,
                              tags=(tag, tag + "_rest"))
            if tier and tier[0] and tier[1] and tier[1] > 1:   # on hover: the tier out of how many
                c.create_text(right, y + 5 * k, anchor="ne", text="tier %d of %d" % tier, font=F["tiny"], fill=FG2,
                              state="hidden", tags=(tag, tag + "_hover"))
        y1 = max(c.bbox(t)[3] + 4 * k, y + (26 * k if self.editing else 0))
        self.row_box(tag, y, y1, W, pad, k, lambda: self.flip(i))
        return y1

    def listing_row(self, n, x, link, y, F, W, pad, k, acc2):
        c = self.c
        tag = "listing%d" % n
        price = x["price"] if x["ex"] is None else fmt(x["ex"]) + " ex"
        p = c.create_text(pad + 12 * k, y + 3 * k, anchor="nw", text=price, font=F["rowb"], fill=FG, tags=(tag,))
        if x["ex"] is not None and not x["price"].endswith("exalted"):
            c.create_text(c.bbox(p)[2] + 8 * k, y + 4 * k, anchor="nw", text=x["price"], font=F["tiny"], fill=DIM,
                          tags=(tag,))
        right = W - pad - 12 * k
        note = self.notes.get(x.get("id"))
        if note:                                       # sold, or being checked
            a = c.create_text(right, y + 4 * k, anchor="ne", text=note, font=F["tag"], tags=(tag,),
                              fill=BAD if note == "SOLD" else FG2)
            right = c.bbox(a)[0] - 10 * k
        elif x["when"]:                                # listed in the last hour: likely still there
            fresh = x["when"] == "now" or x["when"].endswith("m")
            a = c.create_text(right, y + 4 * k, anchor="ne", text=x["when"], font=F["tiny"], tags=(tag,),
                              fill=GOOD if fresh else DIM)
            right = c.bbox(a)[0] - 10 * k
        c.create_text(right, y + 4 * k, anchor="ne", tags=(tag,), font=F["tiny"], fill=DIM, text=x["seller"][:18])
        y1 = c.bbox(p)[3] + 4 * k
        if link:
            self.row_box(tag, y, y1, W, pad, k, lambda: self.open_listing(x))
        return y1

    def open_listing(self, x):
        """Check the listing is still up before sending you to it (one quick fetch, no search)."""
        if self.notes.get(x.get("id")) == "SOLD":
            return
        if self.on_listing and x.get("id") and self.r.get("query_id"):
            self.notes[x["id"]] = "checking..."
            self.draw(self.r["item"], self.r)
            self.on_listing(x["id"], self.r["query_id"])
        else:
            webbrowser.open(self.r["link"])

    # ------------------------------------------------------------------ motion
    def resize(self, W, H):
        """New content: glide to the new height (or take it at once while hidden)."""
        self.c.configure(width=W, height=H)
        if not self.mapped:
            self.size = (W, H)
            self.top.geometry("%dx%d" % (W, H))
            return
        x, y = self.pos
        y1 = max(self.area[1], min(y, self.area[3] - H - 10))    # stays inside its monitor as it grows
        self.glide = (time.perf_counter(), self.size[1], H, y, y1, W, GLIDE)
        self.animate()

    def appear(self, keep_open=False):
        stay = 30 if keep_open else float(self.settings.get("popup_seconds", 3))
        self.hide_at = time.monotonic() + stay
        if not self.mapped:                        # first showing: beside the cursor (the game's tooltip is on it),
            W, H = self.size                       # inside the monitor the cursor is on (draw() found it)
            x, y = place(self.win.cursor() or (100, 100), W, H, self.area)
            self.top.update_idletasks()
            self.win.catch_clicks(self.top.winfo_id())   # clicks land, focus stays with the game
            self.win.set_layered(self.top.winfo_id(), 0, KEY)
            self.top.deiconify()
            self.mapped = True
            self.pos = (x, y + 10)
            self.top.geometry("%dx%d+%d+%d" % (W, H, x, y + 10))
            self.glide = (time.perf_counter(), H, H, y + 10, y, W, FADE_IN * 1.4)   # a short slide up
        self.visible = True
        self.fade_to(float(self.settings.get("opacity", 96)) / 100)
        if not self.ticking:
            self.ticking = True
            self.top.after(120, self._tick)

    def hide(self):
        self.end_edit()                                # closing while editing: the keyboard goes back to the game
        self.visible = False
        self.fade_to(0.0)

    def fade_to(self, target):
        secs = FADE_IN if target > self.alpha else FADE_OUT
        self.fade = (time.perf_counter(), self.alpha, target, secs)
        self.animate()

    def animate(self):
        if not self.animating:
            self.animating = True
            self.top.after(15, self._frame)

    def _frame(self):
        """One frame (about 60 a second) of whatever is moving: fade, slide/height glide, spinner."""
        now, busy = time.perf_counter(), False
        hwnd = self.top.winfo_id()
        if self.fade:
            t0, a0, a1, secs = self.fade
            p = min(1.0, (now - t0) / secs)
            self.alpha = a1 if p >= 1 else a0 + (a1 - a0) * smooth(p)
            self.win.set_layered(hwnd, self.alpha, KEY)
            if p >= 1:
                self.fade = None
                if self.alpha <= 0.001 and not self.visible:
                    self.top.withdraw()
                    self.mapped = False
            busy = busy or p < 1
        if self.glide:
            t0, h0, h1, y0, y1, W, secs = self.glide
            p = min(1.0, (now - t0) / secs)
            e = smooth(p)
            h, y = round(h0 + (h1 - h0) * e), round(y0 + (y1 - y0) * e)
            self.top.geometry("%dx%d+%d+%d" % (W, h, self.pos[0], y))
            self.frame(W, h)
            self.size, self.pos = (W, h), (self.pos[0], y)
            if p >= 1:
                self.glide = None
                self.frame(W, h1)
            busy = busy or p < 1
        if self.spin and self.mapped:
            item, angle = self.spin
            angle = (angle - 9) % 360
            self.c.itemconfigure(item, start=angle)
            self.spin = (item, angle)
            busy = True
        if busy:
            self.top.after(15, self._frame)
        else:
            self.animating = False

    def _tick(self):
        """Hide when the time is up, unless the mouse is on the pop-up. Runs only while it's showing."""
        if not (self.visible and self.mapped):
            self.ticking = False
            return
        if self.editing:
            self.top.after(120, self._tick)
            return
        pos = self.win.cursor()
        (x0, y0), (w, h) = self.pos, self.size
        if pos and x0 <= pos[0] < x0 + w and y0 <= pos[1] < y0 + h:
            self.hide_at = max(self.hide_at, time.monotonic() + GRACE)
        elif time.monotonic() > self.hide_at:
            self.hide()
        self.top.after(120, self._tick)


class Settings:
    """Ctrl+Space (or the tray menu): league, prices, how the pop-up looks and behaves. Changes apply at once."""

    def __init__(self, root, app):
        self.app, self.root, self.top, self.game = app, root, None, None

    def toggle(self, game_hwnd=None):
        if self.top and self.top.winfo_exists() and self.top.state() != "withdrawn":
            return self.close()
        self.game = game_hwnd
        if not self.top or not self.top.winfo_exists():
            self.top = tk.Toplevel(self.root, bg=BG)
            self.top.title(f"{APP_NAME} settings")
            self.top.attributes("-topmost", True)
            self.top.resizable(False, False)
            self.top.protocol("WM_DELETE_WINDOW", self.close)
            self.top.bind("<Escape>", lambda e: self.close())
            self.top.withdraw()
            self.top.update_idletasks()
            self.app.win.dark_title(self.top.winfo_id())
        self.draw()
        self.top.update_idletasks()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        self.top.geometry("+%d+%d" % ((self.top.winfo_screenwidth() - w) // 2,
                                      (self.top.winfo_screenheight() - h) // 3))
        self.top.deiconify()
        self.top.lift()
        self.top.focus_force()

    def close(self):
        if self.top:
            self.top.withdraw()
        self.app.win.focus(self.game)                  # back to the game

    def draw(self):
        for child in self.top.winfo_children():
            child.destroy()
        s = self.app.settings
        acc, acc2 = accent(s)
        self.app.win.window_colors(self.top.winfo_id(), BG, acc)
        self.top.configure(bg=BG)                      # the window itself follows the theme too
        head = tk.Frame(self.top, bg=BG, padx=22, pady=16)
        head.pack(fill="x")
        fancy = ornate(s)
        logo = tk.Canvas(head, width=34, height=34, bg=BG, highlightthickness=0)
        if fancy:                                      # the same cut gem as the pop-up's mark
            logo.create_polygon(diamond(17, 17, 15), outline=acc, fill=blend(BG, acc, 0.12), width=2)
            logo.create_polygon(diamond(17, 17, 6.5), outline="", fill=acc2)
        else:
            logo.create_polygon(hexagon(17, 17, 15), outline=acc, fill="", width=2)
            logo.create_polygon(hexagon(17, 17, 5.5), outline="", fill=acc)
        logo.pack(side="left", padx=(0, 12))
        titles = tk.Frame(head, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text=APP_NAME.upper(), bg=BG, fg=acc2 if fancy else FG,
                 font=(SERIF if fancy else HEAD, 15 if fancy else 14, "bold")).pack(anchor="w")
        tk.Label(titles, text="Changes apply at once  ·  Esc or Ctrl+Space closes", bg=BG, fg=DIM,
                 font=(TEXT, 9)).pack(anchor="w")
        body = tk.Frame(self.top, bg=BG, padx=22)
        body.pack(fill="both")
        left, right = tk.Frame(body, bg=BG), tk.Frame(body, bg=BG)
        left.pack(side="left", fill="y", anchor="n", padx=(0, 18))
        right.pack(side="left", fill="y", anchor="n")
        self.recent(left, acc)
        self.group(left, "Look", [
            ("Theme", THEME_NOTES[theme_name(s)], [(n, n.split()[0]) for n in THEMES], theme_name(s),
             self.set_theme, True),
            ("Frame", "Ornate: gold-trim borders and serif titles, like the game. Clean: plain.",
             [("Ornate", "Ornate"), ("Clean", "Clean")], s.get("frame", "Ornate"), self.set_frame, True),
            ("Size", None, [(v, "%d%%" % v) for v in (90, 100, 115, 130)], int(s.get("scale", 100)),
             lambda v: self.app.set_setting("scale", v)),
            ("Opacity", None, [(v, "%d%%" % v) for v in (85, 92, 96, 100)], int(s.get("opacity", 96)),
             lambda v: self.app.set_setting("opacity", v)),
        ], acc)
        self.changelog(left, acc, acc2)
        leagues = self.app.leagues or [self.app.league or "Standard"]
        self.group(right, "Market", [
            ("League", "Prices are checked in this league's market.", [(lg, lg) for lg in leagues],
             self.app.league, self.app.set_league),
            ("Worth selling from", "Below this the verdict says vendor it.",
             [(v, "%g ex" % v) for v in (1, 3, 5, 10, 25, 50)], float(s.get("sell_threshold_ex", 3)),
             lambda v: self.app.set_setting("sell_threshold_ex", v)),
            ("Match rolls", "How close a listing's mod rolls must be to yours (80% = 80-120% of each roll).",
             [(v, "%d%%" % v) for v in (60, 70, 80, 90, 100)], int(s.get("roll_percent", 80)),
             lambda v: self.app.set_setting("roll_percent", v)),
        ], acc)
        self.group(right, "Pop-up", [
            ("Listings shown", None, [(v, "Off" if v == 0 else str(v)) for v in (0, 3, 5, 8)],
             int(s.get("listings", 3)), lambda v: self.app.set_setting("listings", v)),
            ("Stays for", "Longer while the mouse is on it.", [(v, "%g s" % v) for v in (2, 3, 5, 8)],
             float(s.get("popup_seconds", 3)), lambda v: self.app.set_setting("popup_seconds", v)),
            ("Wait after a tick", "Before searching again, so several ticks cost one search.",
             [(v, "%g s" % v) for v in (1, 1.5, 2, 3)], float(s.get("tick_wait", 1.5)),
             lambda v: self.app.set_setting("tick_wait", v)),
        ], acc)
        self.group(right, "App", [("Start with Windows", "Starts in the tray when you sign in.",
                                   [(True, "On"), (False, "Off")], self.app.starts_with_windows(),
                                   self.app.set_start_with_windows)], acc)
        foot = tk.Frame(self.top, bg=BG, padx=22, pady=14)
        foot.pack(fill="x")
        tk.Label(foot, text=f"Version {VERSION}  ·  {NOTICE}", bg=BG, fg=DIM, font=(TEXT, 8), wraplength=900,
                 justify="left").pack(anchor="w")

    def recent(self, parent, acc):
        """The last items checked, newest first: their value and verdict; click one to open its search."""
        self.title(parent, "Recent checks", acc)
        box = tk.Frame(parent, bg=PANEL, padx=10, pady=6, highlightthickness=1, highlightbackground=LINE)
        box.pack(fill="x")
        if not self.app.recent:
            tk.Label(box, text="Nothing yet: copy an item in the game (Ctrl+C).", bg=PANEL, fg=DIM,
                     font=(TEXT, 9), width=40, anchor="w").pack(anchor="w", pady=4)
        for e in self.app.recent:
            row = tk.Frame(box, bg=PANEL, pady=3, padx=4)
            row.pack(fill="x")
            mark = {"market": "▲", "vendor": "▼", "keep": "◆"}.get(e["verdict"], "?")
            tk.Label(row, text=mark, bg=PANEL, fg=VERDICT.get(e["verdict"], DIM), font=(HEAD, 9, "bold"),
                     width=2).pack(side="left")
            tk.Label(row, text=e["name"][:30], bg=PANEL, fg=RARITY.get(e["rarity"], FG), font=(HEAD, 10, "bold"),
                     anchor="w").pack(side="left")
            tk.Label(row, text=e["money"].split(" · ")[0] if e["money"] else "no price", bg=PANEL, fg=FG2,
                     font=(TEXT, 9)).pack(side="right")
            if e["link"]:
                widgets = [row, *row.winfo_children()]
                for w in widgets:
                    w.configure(cursor="hand2")
                    w.bind("<Button-1>", lambda ev, url=e["link"]: webbrowser.open(url))
                    w.bind("<Enter>", lambda ev, ws=widgets: [x.configure(bg=HOVER) for x in ws])
                    w.bind("<Leave>", lambda ev, ws=widgets: [x.configure(bg=PANEL) for x in ws])

    def set_theme(self, name):
        self.app.set_setting("theme", name)
        self.draw()                                    # every colour changes: draw it all again

    def set_frame(self, name):
        self.app.set_setting("frame", name)
        self.draw()

    def title(self, parent, text, acc):
        """A group's title: small caps, with a gem in front when the frame is ornate."""
        fancy = ornate(self.app.settings)
        tk.Label(parent, text=("◆  " if fancy else "") + text.upper(), bg=BG, fg=acc,
                 font=(SERIF if fancy else HEAD, 9 if fancy else 8, "bold")).pack(anchor="w", pady=(10, 4))

    def changelog(self, parent, acc, acc2):
        """Every version and what it changed, newest first (scroll for older ones)."""
        self.title(parent, "Update log", acc)
        box = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        box.pack(fill="x")
        text = tk.Text(box, height=9, width=50, bg=PANEL, fg=FG2, bd=0, highlightthickness=0, wrap="word",
                       padx=14, pady=8, font=(TEXT, 9), cursor="arrow", spacing1=2, spacing3=2)
        text.tag_configure("version", foreground=acc, font=(SERIF if ornate(self.app.settings) else HEAD, 10, "bold"),
                           spacing1=8)
        text.tag_configure("date", foreground=DIM, font=(TEXT, 8))
        text.tag_configure("note", lmargin1=8, lmargin2=20)
        for version, date, notes in CHANGELOG:
            text.insert("end", version + ("  ·  this version" if version == VERSION else ""), "version")
            text.insert("end", "   " + date + "\n", "date")
            for note in notes:
                text.insert("end", "◆  " + note + "\n", "note")
        text.configure(state="disabled")
        text.pack(fill="both")

    def group(self, parent, title, rows, acc, colours=False):
        self.title(parent, title, acc)
        box = tk.Frame(parent, bg=PANEL, padx=14, pady=6, highlightthickness=1, highlightbackground=LINE)
        box.pack(fill="x")
        for name, hint, options, current, apply, *own in rows:   # a 6th item: this row's chips are colours
            self.choice(box, name, hint, options, current, apply, acc, own[0] if own else colours)

    def choice(self, parent, title, hint, options, current, apply, acc, colours=False):
        box = tk.Frame(parent, bg=PANEL, pady=6)
        box.pack(fill="x")
        tk.Label(box, text=title, bg=PANEL, fg=FG, font=(HEAD, 10, "bold")).pack(anchor="w")
        if hint:
            tk.Label(box, text=hint, bg=PANEL, fg=DIM, font=(TEXT, 8)).pack(anchor="w")
        row = tk.Frame(box, bg=PANEL, pady=5)
        row.pack(anchor="w")
        chips, chosen = [], [current]

        def paint(selected):
            for value, chip in chips:
                on = value == selected
                t = THEMES.get(value) if colours else None
                if t:                                  # a theme's chip wears that theme's own colours
                    chip.configure(bg=t["acc"] if on else t["panel"], fg=t["bg"] if on else t["acc"],
                                   highlightbackground=t["acc2"] if on else t["line"],
                                   font=(HEAD, 9, "bold" if on else "normal"))
                else:
                    chip.configure(bg=acc if on else BG, fg=BG if on else FG2,
                                   font=(HEAD, 9, "bold" if on else "normal"))

        for value, text in options:
            chip = tk.Label(row, text=text, padx=11, pady=4, cursor="hand2", highlightthickness=1,
                            highlightbackground=LINE)
            chip.pack(side="left", padx=(0, 6))
            chips.append((value, chip))
            chip.bind("<Enter>", lambda e, ch=chip: ch.configure(highlightbackground=acc))
            chip.bind("<Leave>", lambda e: paint(chosen[0]))   # back to its own outline (a theme chip's is its own)

            def pick(e, v=value):
                chosen[0] = v
                apply(v)
                if not colours:
                    paint(v)                           # only this row changes: repaint it in place
            chip.bind("<Button-1>", pick)
        paint(current)
