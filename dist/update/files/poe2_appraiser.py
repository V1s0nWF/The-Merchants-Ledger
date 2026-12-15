"""PoE2 Appraiser: hover an item in Path of Exile 2, press Ctrl+C, and a pop-up says what it's worth.

    pyw -3 poe2_appraiser.py              run it (tray icon, no window)
    py -3 poe2_appraiser.py --check FILE  price one copied item saved in a text file, and print the answer

Nothing is ever sent to the game: the app only reads the clipboard after you copy an item yourself.
"""
import queue
import sys
import threading
import time

from appraiser import APP_NAME, NOTICE, appraise, items, store, trade, ui, winapi
from appraiser.scout import Scout
from appraiser.tray import Tray
from appraiser.updater import Updater

CACHE_FOR = 300            # the same item copied again within 5 minutes reuses its answer


class App:
    def __init__(self):
        self.settings = store.load("settings.json", {})
        self._stop = threading.Event()
        self.scout = Scout()
        self.leagues, self.league, self.last_link = [], self.settings.get("league"), None
        self.ui = queue.Queue()
        self.jobs = queue.Queue(maxsize=1)
        self.cache = {}
        self.tray = self.updater = None

    # ---------------------------------------------------------------- data
    def load_data(self):
        try:
            trade.CATALOG.load()
        except Exception as e:
            store.log_error("trade site lists failed", e)
            self.toast("Can't reach the trade site right now; prices will be poe2scout only.")
        self.leagues = trade.CATALOG.leagues
        if self.league not in self.leagues:
            self.league = trade.CATALOG.default_league()
        self.scout.refresh(self.league)

    def set_league(self, league):
        self.league = league
        self.set_setting("league", league)
        self.cache.clear()
        threading.Thread(target=self.scout.refresh, args=(league, True), daemon=True).start()

    def set_setting(self, key, value):
        self.settings[key] = value
        store.save("settings.json", self.settings)
        self.cache.clear()

    # ---------------------------------------------------------------- copies
    def on_copy(self, win):
        text = win.clipboard()
        item = items.parse_item(text)
        if not item:
            return
        try:
            self.jobs.get_nowait()       # a newer copy replaces one still waiting
        except queue.Empty:
            pass
        self.jobs.put((text, item))
        self.ui.put(("checking", item))

    def worker(self):
        while not self._stop.is_set():
            try:
                text, item = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            try:
                hit = self.cache.get(text)
                if hit and time.monotonic() - hit[0] < CACHE_FOR:
                    result = hit[1]
                else:
                    if not self.scout.items:
                        self.scout.refresh(self.league or "Standard")
                    result = appraise.appraise(item, self.league, self.scout, self.settings)
                    self.cache[text] = (time.monotonic(), result)
                self.last_link = result["link"] or self.last_link
                self.ui.put(("result", result))
            except Exception as e:
                store.log_error("price check failed", e)
                self.ui.put(("failed", item))

    # ---------------------------------------------------------------- app plumbing for tray and updater
    def toast(self, text, kind="info", sticky=False):
        if self.tray:
            self.tray.notify(APP_NAME, text)

    def changed(self, what):
        pass

    def stop(self):
        self._stop.set()
        self.ui.put(("quit", None))

    def run(self):
        win = winapi.Windows()
        win.sharp_text()
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        # pyw has no console: anything that breaks goes to errors.log instead of vanishing
        root.report_callback_exception = lambda kind, err, tb: store.log_error("window update failed", err)
        threading.excepthook = lambda a: store.log_error(f"{a.thread.name} thread failed", a.exc_value)
        popup = ui.Popup(root, win)
        self.tray = Tray(self)
        self.tray.start()
        self.updater = Updater(self)
        for target in (self.load_data, self.worker, self.updater.run):
            threading.Thread(target=target, daemon=True).start()
        where = lambda hwnd: "game" if win.is_game(hwnd) else "own" if win.is_own(hwnd) else None
        threading.Thread(target=winapi.watch, daemon=True, args=(win, self._stop, dict, where, self.on_key,
                                                                  lambda: self.on_copy(win))).start()
        if not self.settings.get("welcomed"):
            self.set_setting("welcomed", True)
            root.after(1500, self.toast, "Running in the tray. Hover an item in the game and press Ctrl+C. " + NOTICE)

        def pump():
            try:
                while True:
                    what, data = self.ui.get_nowait()
                    if what == "quit":
                        self.tray.stop()
                        root.quit()
                        return
                    if what == "checking":
                        popup.show(data["name"], data["rarity"], [("Checking prices...", ui.DIM, 10, False)], True)
                    elif what == "failed":
                        popup.show(data["name"], data["rarity"], [("Price check failed (see errors.log).",
                                                                   ui.VERDICT["vendor"], 10, False)])
                    elif what == "result":
                        popup.show(data["item"]["name"], data["item"]["rarity"], ui.rows_for(data))
            except queue.Empty:
                pass
            root.after(50, pump)

        root.after(50, pump)
        root.mainloop()

    def on_key(self, action):
        if action == "open":       # started again while running: nothing to open, so say we're here
            self.toast("Already running: hover an item in the game and press Ctrl+C.")


def check_file(path):
    """Price one item from a text file and print the answer (for testing without the game)."""
    item = items.parse_item(open(path, encoding="utf-8").read())
    if not item:
        sys.exit("That file isn't an item copied from the game.")
    app = App()
    app.load_data()
    result = appraise.appraise(item, app.league, app.scout, app.settings)
    print(f"{item['rarity']} {item['name']} ({item['base']}) in {app.league}")
    print(result["money"] or "no price")
    print(result["verdict"][1])
    for line in result["lines"] + ([result["error"]] if result["error"] else []):
        print("  " + line)
    if result["link"]:
        print(result["link"])


def main():
    if "--check" in sys.argv:
        return check_file(sys.argv[sys.argv.index("--check") + 1])
    if not winapi.single_instance():
        if not winapi.ask_running_to_open():
            winapi.message_box(f"{APP_NAME} is already running (look for its icon in the tray).")
        return
    App().run()


if __name__ == "__main__":
    main()
