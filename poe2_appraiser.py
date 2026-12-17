"""The Merchant's Ledger: hover an item in Path of Exile 2, press Ctrl+C, and a pop-up says what it's worth.

    pyw -3 poe2_appraiser.py              run it (tray icon; Ctrl+Space in the game opens the settings)
    py -3 poe2_appraiser.py --check FILE  price one copied item saved in a text file, and print the answer

Nothing is ever sent to the game: the app only reads the clipboard after you copy an item yourself.
"""
import math
import queue
import sys
import threading
import time
from pathlib import Path

from appraiser import APP_NAME, NOTICE, appraise, items, model, store, trade, ui, winapi
from appraiser.scout import Scout
from appraiser.tray import ICON, Tray
from appraiser.updater import Updater

CACHE_FOR = 900            # the same item copied again within 15 minutes reuses its answer
TICK_WAIT_MS = 1500       # after a tick, wait this long for more ticks before searching
HOTKEYS = {"settings": (0x0002, 0x20)}    # Ctrl+Space, only while the game (or our own window) is in front


class App:
    def __init__(self):
        self.settings = store.load("settings.json", {})
        self._stop = threading.Event()
        self.scout = Scout()
        self.leagues, self.league, self.last_link = [], self.settings.get("league"), None
        self.ui = queue.Queue()
        self.jobs = queue.Queue(maxsize=1)
        self.cache = {}
        self.recent = []
        self.job_lock = threading.Lock()
        self.tray = self.updater = self.win = self.root = self.popup = None
        self.last_copy, self.current, self.chosen_now, self.pending = ("", 0.0), None, None, None

    # ---------------------------------------------------------------- data
    def load_data(self):
        try:
            trade.CATALOG.load()
        except Exception as e:
            store.log_error("trade site lists failed", e)
            self.toast("Can't reach the trade site right now; prices will be poe2scout only.")
        self.leagues = trade.CATALOG.leagues
        if self.leagues and self.league not in self.leagues:
            self.league = trade.CATALOG.default_league()
        self.league = self.league or "Standard"      # no lists and nothing saved: for now only, not saved
        self.scout.refresh(self.league)

    def keep_fresh(self):
        """Load the data, then fresh poe2scout prices every hour for as long as the app runs; the price models are
        trained here too, so a price check never waits for one."""
        self.load_data()
        while True:
            self.warm_models()
            if self._stop.wait(3600):
                return
            self.scout.refresh(self.league)

    def set_league(self, league):
        self.league = league
        self.set_setting("league", league)
        threading.Thread(target=self.scout.refresh, args=(league,), daemon=True).start()   # its own hourly cache
        threading.Thread(target=self.warm_models, daemon=True).start()          # that league's price models

    def warm_models(self):
        try:
            model.warm(self.league)
        except Exception as e:                        # a damaged database mustn't stop the app
            store.log_error("training the price models failed", e)

    def set_setting(self, key, value):
        self.settings[key] = value
        store.save("settings.json", self.settings)
        self.cache.clear()

    def starts_with_windows(self):
        return winapi.starts_with_windows()

    def set_start_with_windows(self, on):
        command = winapi.autostart_command(getattr(sys, "frozen", False), sys.executable,
                                           str(Path(__file__).resolve()))
        try:
            winapi.set_start_with_windows(on, command)
        except OSError as e:
            store.log_error("start with Windows failed", e)
            self.toast("Couldn't change Start with Windows: %s" % e)

    # ---------------------------------------------------------------- copies
    def on_copy(self, win):
        text = win.clipboard()
        if text == self.last_copy[0] and time.monotonic() - self.last_copy[1] < 1.5:
            return                       # Windows tells us about one copy several times
        self.last_copy = (text, time.monotonic())
        item = items.parse_item(text)
        if not item:
            return
        self.current, self.chosen_now = (text, item), None
        self.ui.put(("checking", item))   # before the job: a quick cached answer must not be covered by this
        self.queue_job(text, item, None)

    def queue_job(self, text, item, chosen, live=False, bounds=None):
        with self.job_lock:              # two threads queue jobs: the window's and the copy listener's
            try:
                self.jobs.get_nowait()   # a newer request replaces one still waiting
            except queue.Empty:
                pass
            self.jobs.put_nowait((text, item, chosen, live, bounds))

    def search_with(self, chosen, bounds):
        """The pop-up's editor: search with the ticked rows and the values typed in."""
        if self.current:
            self.cancel_pending()
            self.chosen_now = set(chosen)
            self.queue_job(*self.current, chosen, False, bounds)

    def cancel_pending(self):
        """Drop a tick's search still waiting to start (another search replaces it)."""
        if self.pending:
            self.root.after_cancel(self.pending)
            self.pending = None

    def check_listing(self, listing_id, query_id):
        """Is a listing still for sale? Asked off the window's thread; the answer goes back to the pop-up."""
        def ask():
            self.ui.put(("listing", (listing_id, trade.still_listed(listing_id, query_id))))
        threading.Thread(target=ask, daemon=True).start()

    def go_live(self):
        """'Check live listings' on a unique priced by poe2scout."""
        if self.current:
            self.cancel_pending()
            self.chosen_now = None
            self.queue_job(*self.current, None, True)

    def recheck(self, chosen):
        """A mod was ticked or unticked in the pop-up: search again with the new choice after a short pause
        (TICK_WAIT_MS) that each further click restarts, so ticking several boxes costs one search, not several."""
        if not self.current:
            return
        wait = float(self.settings.get("tick_wait", TICK_WAIT_MS / 1000))
        self.popup.busy("Searching in %g s..." % wait, spinning=False)
        self.chosen_now, copy = chosen, self.current
        if self.pending:
            self.root.after_cancel(self.pending)

        def go():
            self.pending = None
            if self.popup.editing:       # the editor opened meanwhile: its Search replaces this one
                return
            if self.current is copy:     # still the same item: a new copy since then cancels this search
                self.popup.busy("Searching...")
                self.queue_job(*copy, self.chosen_now)
        self.pending = self.root.after(int(wait * 1000), go)

    def worker(self):
        while not self._stop.is_set():
            try:
                text, item, chosen, live, bounds = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            try:
                key = (text, None if chosen is None else frozenset(chosen), live, self.league,
                       self.settings.get("roll_percent", 80), tuple(sorted((bounds or {}).items())))
                hit = self.cache.get(key)
                if hit and time.monotonic() - hit[0] < CACHE_FOR:
                    result = dict(hit[1], budget=trade.LIMITER.budget())   # the count moves on; the price doesn't
                else:
                    if not self.scout.items:  # the very first start: nothing saved yet, so wait for it once
                        self.ui.put(("checking", (item, "Loading market prices: first start only, about a minute...")))
                        self.scout.refresh(self.league or "Standard")
                    # while the trade site's limit makes this search wait, the pop-up counts down; a newer request
                    # (another copy, another tick) takes its place instead of spending a search after it
                    def waiting(seconds, it=item):
                        if not self.jobs.empty():
                            raise trade.Superseded()
                        self.ui.put(("wait", (it, seconds)))
                    trade.LIMITER.on_wait = (threading.get_ident(), waiting)
                    result = appraise.appraise(item, self.league, self.scout, self.settings, chosen, live=live,
                                               bounds=bounds)
                    self.cache[key] = (time.monotonic(), result)
                    for old in [k for k, (t, _) in self.cache.items() if time.monotonic() - t > CACHE_FOR]:
                        del self.cache[old]
                self.last_link = result["link"] or self.last_link
                self.ui.put(("result", (text, chosen, result)))
            except trade.Superseded:
                continue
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

    def on_key(self, action):
        # Ctrl+Space in the game, or the app started a second time: the settings window
        self.ui.put(("settings", self.win.foreground()))

    def run(self):
        self.win = win = winapi.Windows()
        win.sharp_text()
        import tkinter as tk
        self.root = root = tk.Tk()
        root.withdraw()
        if ICON.exists():                              # the gem icon on every window (not Tk's feather)
            root.iconbitmap(default=str(ICON))
        # pyw has no console: anything that breaks goes to errors.log instead of vanishing
        root.report_callback_exception = lambda kind, err, tb: store.log_error("window update failed", err)
        threading.excepthook = lambda a: store.log_error(f"{a.thread.name} thread failed", a.exc_value)
        self.popup = ui.Popup(root, win, self.settings)
        self.settings_window = ui.Settings(root, self)
        self.tray = Tray(self)
        self.tray.start()
        self.updater = Updater(self)
        for target in (self.keep_fresh, self.worker, self.updater.run):
            threading.Thread(target=target, daemon=True).start()
        where = lambda hwnd: "game" if win.is_game(hwnd) else "own" if win.is_own(hwnd) else None
        threading.Thread(target=winapi.watch, daemon=True, args=(win, self._stop, lambda: HOTKEYS, where,
                                                                  self.on_key, lambda: self.on_copy(win))).start()
        if not self.settings.get("welcomed"):
            self.set_setting("welcomed", True)
            root.after(1500, self.toast, "Running in the tray. Hover an item in the game and press Ctrl+C "
                                         "(Ctrl+Alt+C for exact mod tiers); Ctrl+Space for settings. " + NOTICE)

        def pump():
            try:
                while True:
                    if not self.handle(*self.ui.get_nowait()):
                        return
            except queue.Empty:
                pass
            root.after(50, pump)

        root.after(50, pump)
        root.mainloop()


    def handle(self, what, data):
        """One message for the window (on its own thread). False means quit."""
        popup = self.popup
        if what == "quit":
            self.tray.stop()
            self.root.quit()
            return False
        if what == "checking":
            popup.show_checking(*(data if isinstance(data, tuple) else (data,)))
        elif what == "failed":
            popup.show_checking(data, "Price check failed (details in errors.log).", failed=True)
        elif what == "result":
            text, chosen, result = data
            stale = self.pending is not None or (self.chosen_now is not None and chosen != self.chosen_now)
            if self.current and text == self.current[0] and not stale:   # an older search's answer: drop it
                popup.show_result(result, self.recheck, self.go_live, self.search_with, self.check_listing)
                self.remember(result)
        elif what == "listing":
            popup.listing_state(*data)
        elif what == "wait":
            item, seconds = data
            popup.waiting(item, "Trade site limit: searching in %d s" % math.ceil(seconds))
        elif what == "settings":
            self.settings_window.toggle(data if self.win.is_game(data) else None)
        return True

    def remember(self, result):
        """The Recent list in the Ctrl+Space window: the last few items checked, newest first."""
        item = result["item"]
        entry = {"name": item["name"] or item["base"], "rarity": item["rarity"], "money": result["money"],
                 "verdict": result["verdict"][0], "link": result["link"]}
        self.recent = [entry] + [e for e in self.recent if e["name"] != entry["name"]][:7]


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
    for line in ([result["model_line"]] if result.get("model_line") else []) + result["lines"] + (
            [result["error"]] if result["error"] else []):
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
