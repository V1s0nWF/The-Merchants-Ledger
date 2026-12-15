"""The price pop-up: a small dark box next to the mouse that never takes focus or clicks from the game."""
import tkinter as tk

BG, BORDER, TEXT, DIM = "#14110d", "#7a6236", "#e8dcc4", "#9b8f7a"
RARITY = {"Unique": "#af6025", "Rare": "#e3d157", "Magic": "#8888ff", "Gem": "#1ba29b", "Currency": "#aa9e82"}
VERDICT = {"market": "#7fd17f", "vendor": "#d98b5f", "keep": "#d9c37f", "unknown": DIM}
SHOW_FOR_MS = 9000


class Popup:
    def __init__(self, root, win):
        self.win = win
        self.top = tk.Toplevel(root, bg=BORDER, padx=1, pady=1)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.body = tk.Frame(self.top, bg=BG, padx=10, pady=8)
        self.body.pack(fill="both", expand=True)
        self._hide_job = None

    def _row(self, text, color=TEXT, size=10, bold=False):
        tk.Label(self.body, text=text, bg=BG, fg=color, font=("Segoe UI", size, "bold" if bold else "normal"),
                 justify="left", anchor="w", wraplength=330).pack(fill="x", anchor="w")

    def show(self, title, rarity, rows, keep_open=False):
        """rows: [(text, color, size, bold)]."""
        for child in self.body.winfo_children():
            child.destroy()
        self._row(title, RARITY.get(rarity, TEXT), 11, True)
        for row in rows:
            self._row(*row)
        self.top.update_idletasks()
        self.top.attributes("-alpha", 0.96)   # a layered window stays invisible until its alpha is set
        self.win.click_through(self.top.winfo_id())   # after alpha: Tk resets the window's style when setting it
        x, y = self.win.cursor() or (100, 100)
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        x = x + 24 if x + 24 + w < sw else x - w - 24   # beside the cursor, not under it (the item tooltip is there)
        y = min(max(y - h // 2, 0), sh - h)
        self.top.deiconify()
        self.win.move(self.top.winfo_id(), x, y)
        if self._hide_job:
            self.top.after_cancel(self._hide_job)
        self._hide_job = None if keep_open else self.top.after(SHOW_FOR_MS, self.hide)

    def hide(self):
        self._hide_job = None
        self.top.withdraw()


def rows_for(result):
    """What the pop-up says for one appraisal (appraise.appraise's answer)."""
    kind, text = result["verdict"]
    rows = []
    if result["money"]:
        rows.append((result["money"], TEXT, 13, True))
    rows.append((text, VERDICT[kind], 10, True))
    rows += [(line, DIM, 9, False) for line in result["lines"]]
    if result["error"]:
        rows.append((result["error"], VERDICT["vendor"], 9, False))
    source = {"trade": "Live trade listings", "poe2scout": "poe2scout market price",
              "history": "poe2scout price history"}.get(result["source"])
    if source:
        rows.append((source, DIM, 8, False))
    return rows
