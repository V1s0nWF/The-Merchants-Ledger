"""poe2scout (api.poe2scout.com): currency rates, unique and currency prices, and price history.

poe2scout invites tools to use its API and asks for a User-Agent naming the tool (net.UA). Its whole item list is
one slow download (~50 s): the saved copy is used at once, however old, while a fresh one downloads in the
background; the app refreshes it every hour.
"""
import json
import threading
import time
import urllib.error
from urllib.parse import quote

from . import net, store

API = "https://api.poe2scout.com/poe2"
MAX_AGE = 3600


class Scout:
    def __init__(self):
        self.items, self.league, self.fetched = [], None, 0
        self._by_name, self._by_unique, self._rates = {}, {}, {"exalted": 1.0}
        self._history = {}            # item id -> (when, rows): past prices change slowly
        self._lock = threading.Lock()

    def _use(self, data, when, league):
        if not isinstance(data, list) or not data:
            return
        self.items, self.fetched, self.league = data, when, league
        self._by_name = {i["Text"]: i for i in data if i.get("Text")}
        self._by_unique = {(i.get("Name"), i.get("Type")): i for i in data if i.get("Name")}
        self._rates = {i["ApiId"]: i["CurrentPrice"] for i in data if i.get("ApiId") and i.get("CurrentPrice")}
        self._rates["exalted"] = 1.0

    def refresh(self, league):
        """Make the league's prices available: the saved copy at once, then a fresh download if it's over an hour
        old. Safe to call from any thread; returns whether there are prices."""
        name = "scout-%s.json" % "".join(c for c in league if c.isalnum())
        if self.league != league:                     # a new start or another league: the saved copy right away
            try:
                path = store.CACHE / name
                self._use(json.loads(path.read_text("utf-8")), path.stat().st_mtime, league)
            except (OSError, ValueError):
                pass
        with self._lock:
            try:
                data, when = net.cached_json(f"{API}/Leagues/{quote(league)}/Items", name, MAX_AGE, timeout=120)
            except (OSError, ValueError, urllib.error.URLError) as e:
                store.log_error(f"poe2scout download failed: {e}")
                return bool(self.items)
            self._use(data, when, league)
            return bool(self.items)

    def rates(self):
        """What one of each currency is worth in Exalted Orbs, keyed by the trade site's currency id."""
        return dict(self._rates)

    def find(self, item):
        """poe2scout's entry for an item (uniques by name and base, everything else by name), or None."""
        if item["rarity"] == "Unique":
            return self._by_unique.get((item["name"], item["base"]))
        return self._by_name.get(item["name"])

    def history(self, league, item_id, count=24):
        """Past prices for an item, newest first: [(ISO time, price in Exalted, how many traded)]. Busy items have
        one an hour, quiet ones one every day or two."""
        hit = self._history.get((league, item_id))
        if hit and time.monotonic() - hit[0] < 900:
            return hit[1]
        try:
            data = net.get_json(f"{API}/Leagues/{quote(league)}/Items/{item_id}/History?logCount={count}", timeout=30)
        except (OSError, ValueError, urllib.error.URLError) as e:
            store.log_error(f"poe2scout history failed: {e}")
            return []
        rows = [(h.get("Time", ""), h.get("Price") or 0, h.get("Quantity") or 0)
                for h in data.get("PriceHistory", []) if h.get("Price")]
        self._history[(league, item_id)] = (time.monotonic(), rows)
        return rows
