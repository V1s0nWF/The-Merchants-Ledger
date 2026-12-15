"""The price pop-up and the settings window, in The Tenno Collective's look (dark panel, one accent colour).

The pop-up never takes focus from the game (clicks land on it, keys stay with the game). It hides after a few
seconds, but stays while the mouse is on it, so mods can be ticked and listings opened.
"""
import time
import tkinter as tk
import webbrowser

from . import APP_NAME, NOTICE, VERSION

BG, BG2, FG, FG2, DIM, LINE = "#0b0f15", "#111720", "#e8edf3", "#a9b4c2", "#6f7c8c", "#1f2833"
GOOD, WARN, BAD = "#5fd38d", "#f2b84b", "#f2647a"
THEMES = {"Teal": ("#4fd1c5", "#e6c27a"), "Gold": ("#e3b95b", "#f4ecd8"), "Violet": ("#a78bfa", "#f0abfc"),
          "Ember": ("#f06b47", "#d9c27a"), "Azure": ("#43b8ff", "#b6f0ff")}
RARITY = {"Unique": "#d98a4b", "Rare": "#e8d36a", "Magic": "#8f9bff", "Gem": "#3cc2b6", "Currency": "#c9b98f"}
VERDICT = {"market": GOOD, "vendor": BAD, "keep": WARN, "unknown": DIM}
HEAD, TEXT = "Bahnschrift", "Segoe UI"
GRACE = 0.7                 # seconds the pop-up stays after the mouse leaves it


def accent(settings):
    return THEMES.get(settings.get("theme"), THEMES["Teal"])[0]


class Popup:
    def __init__(self, root, win, settings):
        self.win, self.settings = win, settings
        self.top = tk.Toplevel(root, bg=LINE, padx=1, pady=1)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.body = tk.Frame(self.top, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.hide_at, self.visible = 0.0, False
        self.status = None
        self.on_toggle = None
        self._tick()

    # ------------------------------------------------------------ building blocks
    def font(self, size, family=TEXT, bold=False):
        k = float(self.settings.get("scale", 100)) / 100
        return (family, max(7, round(size * k)), "bold" if bold else "normal")

    def label(self, parent, text, color=FG, size=10, family=TEXT, bold=False, **pack):
        w = tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=self.font(size, family, bold), anchor="w",
                     justify="left")
        w.pack(**({"fill": "x", "anchor": "w"} | pack))
        return w

    def section(self, title, extra=""):
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", padx=14, pady=(10, 3))
        self.label(row, title.upper(), DIM, 7, HEAD, True, side="left", fill=None)
        if extra:
            self.label(row, extra, DIM, 7, HEAD, side="right", fill=None)
        tk.Frame(self.body, bg=LINE, height=1).pack(fill="x", padx=14, pady=(0, 3))

    def clickable(self, widget, action, hover_bg=BG2):
        def paint(bg):
            widget.configure(bg=bg)
            for child in widget.winfo_children():
                child.configure(bg=bg)
        widget.bind("<Enter>", lambda e: paint(hover_bg))
        widget.bind("<Leave>", lambda e: paint(BG))
        for w in [widget, *widget.winfo_children()]:
            w.bind("<Button-1>", lambda e: action())
            w.configure(cursor="hand2")

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.status = None

    def header(self, item):
        head = tk.Frame(self.body, bg=BG)
        head.pack(fill="x")
        tk.Frame(head, bg=accent(self.settings), width=3).pack(side="left", fill="y")
        close = self.label(head, "✕", DIM, 10, side="right", fill=None, anchor="ne", padx=8, pady=6)
        close.bind("<Button-1>", lambda e: self.hide())
        close.configure(cursor="hand2")
        box = tk.Frame(head, bg=BG, padx=11, pady=8)
        box.pack(side="left", fill="x", expand=True)
        self.label(box, item["name"] or item["base"], RARITY.get(item["rarity"], FG), 12, HEAD, True)
        bits = [item["base"]] if item["base"] != item["name"] else []
        bits += ["item level %d" % item["ilvl"]] if item["ilvl"] else []
        bits += ["stack of %d" % item["stack"]] if item["stack"] else []
        bits += ["corrupted"] if item["corrupted"] else []
        if bits:
            self.label(box, " · ".join(bits), DIM, 8)
        return box

    # ------------------------------------------------------------ what it shows
    def show_checking(self, item, text="Checking prices..."):
        self.clear()
        box = self.header(item)
        self.status = self.label(box, text, FG2, 10, pady=(6, 0))
        self.place(keep_open=True)

    def busy(self, text="Checking the market..."):
        """A mod was ticked: keep everything, just say a new search is running."""
        if self.status is not None:
            self.status.configure(text=text, fg=FG2)
            self.hide_at = time.monotonic() + 30

    def show_result(self, r, on_toggle):
        self.on_toggle = on_toggle
        self.clear()
        item, acc = r["item"], accent(self.settings)
        box = self.header(item)
        kind, text = r["verdict"]
        if r["money"]:
            value = tk.Frame(box, bg=BG)
            value.pack(fill="x", pady=(6, 0))
            ex, _, rest = r["money"].partition(" · ")
            self.label(value, ex, FG, 17, HEAD, True, side="left", fill=None)
            self.label(value, "   " + rest.replace(" · ", "   "), FG2, 9, side="left", fill=None, pady=(7, 0))
        self.status = self.label(box, "● " + text, VERDICT[kind], 9, HEAD, True, pady=(2, 0))
        for line in r["lines"]:
            self.label(box, line, DIM, 8)
        if r["error"]:
            self.label(box, r["error"], WARN, 8)
        if r["mods"]:
            self.section("Mods searched", "click to tick or untick")
            for i, m in enumerate(r["mods"]):
                self.mod_row(i, m, i in r["chosen"], set(r["chosen"]), acc)
        rows = r["rows"][:int(self.settings.get("listings", 5))]
        if rows:
            self.section("Cheapest listed", "%d for sale" % r["total"])
            for x in rows:
                self.listing_row(x, r["link"])
        foot = tk.Frame(self.body, bg=BG, padx=14, pady=8)
        foot.pack(fill="x")
        if r["link"]:
            go = self.label(foot, "Open on trade site ↗", acc, 9, HEAD, True, side="left", fill=None)
            go.bind("<Button-1>", lambda e: webbrowser.open(r["link"]))
            go.configure(cursor="hand2")
        source = {"trade": "live listings", "poe2scout": "poe2scout", "history": "poe2scout history"}.get(r["source"])
        self.label(foot, "   " + r["league"] + (" · " + source if source else ""), DIM, 7, side="right", fill=None)
        self.place()

    def mod_row(self, i, mod, on, chosen, acc):
        row = tk.Frame(self.body, bg=BG, padx=12, pady=1)
        row.pack(fill="x")
        text = mod["text"] if len(mod["text"]) <= 52 else mod["text"][:50] + "…"
        if not mod["stat"]:
            self.label(row, "–   " + text + "  (can't be searched)", DIM, 9)
            return
        self.label(row, "☑" if on else "☐", acc if on else DIM, 11, side="left", fill=None)
        self.label(row, " " + text, FG if on else DIM, 9, side="left", fill=None)
        if mod.get("kind", "explicit") != "explicit":
            self.label(row, "  " + mod["kind"], DIM, 7, HEAD, side="left", fill=None, pady=(2, 0))
        self.clickable(row, lambda: self.on_toggle and self.on_toggle(chosen ^ {i}))

    def listing_row(self, x, link):
        row = tk.Frame(self.body, bg=BG, padx=14, pady=2)
        row.pack(fill="x")
        if x["ex"] is None:
            price = x["price"]
        else:
            price = "%.1f ex" % x["ex"] if x["ex"] < 100 else "%d ex" % x["ex"]
        self.label(row, price, FG, 9, HEAD, True, side="left", fill=None)
        if x["ex"] is not None and not x["price"].endswith("exalted"):
            self.label(row, "  " + x["price"], DIM, 8, side="left", fill=None)
        self.label(row, x["seller"][:18] + ("   " + x["when"] if x["when"] else ""), DIM, 8, side="right", fill=None)
        if link:
            self.clickable(row, lambda: webbrowser.open(link))

    # ------------------------------------------------------------ placing, hiding
    def place(self, keep_open=False):
        self.top.update_idletasks()
        self.top.attributes("-alpha", float(self.settings.get("opacity", 96)) / 100)  # layered windows need it
        self.win.catch_clicks(self.top.winfo_id())     # after alpha: Tk resets the style when setting it
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        if not self.visible:                           # first showing: beside the cursor (the game's tooltip is on it)
            x, y = self.win.cursor() or (100, 100)
            x = x + 28 if x + 28 + w < sw else x - w - 28
            y = y - 60
            self.top.deiconify()
            self.visible = True
        else:                                          # already up (a mod was ticked): stay put
            x, y = self.top.winfo_rootx(), self.top.winfo_rooty()
        self.win.move(self.top.winfo_id(), x, min(max(y, 0), sh - h - 40))
        stay = 30 if keep_open else float(self.settings.get("popup_seconds", 3))
        self.hide_at = time.monotonic() + stay

    def hide(self):
        self.visible = False
        self.top.withdraw()

    def _tick(self):
        """Hide when the time is up, unless the mouse is on the pop-up."""
        if self.visible:
            pos = self.win.cursor()
            x0, y0 = self.top.winfo_rootx(), self.top.winfo_rooty()
            inside = bool(pos) and x0 <= pos[0] < x0 + self.top.winfo_width() and \
                y0 <= pos[1] < y0 + self.top.winfo_height()
            if inside:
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
            self.top.update_idletasks()
            self.app.win.dark_title(self.top.winfo_id())
        self.draw()
        self.top.deiconify()
        self.top.update_idletasks()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        self.top.geometry("+%d+%d" % ((self.top.winfo_screenwidth() - w) // 2,
                                      (self.top.winfo_screenheight() - h) // 3))
        self.top.lift()
        self.top.focus_force()

    def close(self):
        if self.top:
            self.top.withdraw()
        self.app.win.focus(self.game)                  # back to the game

    def draw(self):
        for child in self.top.winfo_children():
            child.destroy()
        s, acc = self.app.settings, accent(self.app.settings)
        head = tk.Frame(self.top, bg=BG, padx=20, pady=14)
        head.pack(fill="x")
        tk.Label(head, text=APP_NAME, bg=BG, fg=FG, font=(HEAD, 15, "bold")).pack(anchor="w")
        tk.Label(head, text="Changes apply at once. Esc or Ctrl+Space closes this window.", bg=BG, fg=DIM,
                 font=(TEXT, 9)).pack(anchor="w")
        tk.Frame(self.top, bg=acc, height=2).pack(fill="x")
        body = tk.Frame(self.top, bg=BG, padx=20, pady=6)
        body.pack(fill="both")
        leagues = self.app.leagues or [self.app.league or "Standard"]
        self.choice(body, "League", "Prices are checked in this league's market.",
                    [(lg, lg) for lg in leagues], self.app.league, self.app.set_league)
        self.choice(body, "Worth selling from", "Below this the verdict says vendor it.",
                    [(v, "%g ex" % v) for v in (1, 3, 5, 10, 25, 50)], float(s.get("sell_threshold_ex", 3)),
                    lambda v: self.app.set_setting("sell_threshold_ex", v))
        self.choice(body, "Match rolls", "How close a listing's mod rolls must be to yours.",
                    [(v, "%d%%" % v) for v in (60, 70, 80, 90, 100)], int(s.get("roll_percent", 80)),
                    lambda v: self.app.set_setting("roll_percent", v))
        self.choice(body, "Listings shown", "The cheapest listings under the price.",
                    [(v, "Off" if v == 0 else str(v)) for v in (0, 3, 5, 8)], int(s.get("listings", 5)),
                    lambda v: self.app.set_setting("listings", v))
        self.choice(body, "Pop-up stays", "It stays longer while the mouse is on it.",
                    [(v, "%g s" % v) for v in (2, 3, 5, 8)], float(s.get("popup_seconds", 3)),
                    lambda v: self.app.set_setting("popup_seconds", v))
        self.choice(body, "Colour", None, [(n, n) for n in THEMES], s.get("theme", "Teal"),
                    lambda v: self.app.set_setting("theme", v), colours=True)
        self.choice(body, "Size", None, [(v, "%d%%" % v) for v in (90, 100, 115, 130)], int(s.get("scale", 100)),
                    lambda v: self.app.set_setting("scale", v))
        self.choice(body, "Opacity", None, [(v, "%d%%" % v) for v in (85, 92, 96, 100)], int(s.get("opacity", 96)),
                    lambda v: self.app.set_setting("opacity", v))
        foot = tk.Frame(self.top, bg=BG, padx=20, pady=12)
        foot.pack(fill="x")
        tk.Label(foot, text=f"Version {VERSION}. {NOTICE}", bg=BG, fg=DIM, font=(TEXT, 8), wraplength=460,
                 justify="left").pack(anchor="w")

    def choice(self, parent, title, hint, options, current, apply, colours=False):
        box = tk.Frame(parent, bg=BG, pady=7)
        box.pack(fill="x")
        tk.Label(box, text=title.upper(), bg=BG, fg=FG2, font=(HEAD, 8, "bold")).pack(anchor="w")
        if hint:
            tk.Label(box, text=hint, bg=BG, fg=DIM, font=(TEXT, 8)).pack(anchor="w")
        row = tk.Frame(box, bg=BG, pady=4)
        row.pack(anchor="w")
        acc = accent(self.app.settings)
        for value, text in options:
            on = value == current
            colour = THEMES[value][0] if colours else acc
            chip = tk.Label(row, text=text, bg=colour if on else BG2, fg=BG if on else (colour if colours else FG2),
                            font=(HEAD, 9, "bold" if on else "normal"), padx=10, pady=4, cursor="hand2")
            chip.pack(side="left", padx=(0, 6))

            def pick(e, v=value):
                apply(v)
                self.draw()
            chip.bind("<Button-1>", pick)
