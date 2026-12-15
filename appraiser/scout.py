"""poe2scout (api.poe2scout.com): currency rates, unique and currency prices, and price history.

poe2scout invites tools to use its API and asks for a User-Agent naming the tool (net.UA). Its whole item list is
one slow download (~50 s), so it's cached for an hour and refreshed in the background.
"""
import threading
import time
import urllib.error
from urllib.parse import quote

from . import net, store

API = "https://api.poe2scout.com/poe2"
MAX_AGE = 3600


class Scout:
    def __init__(self):
        self.items = []
        self.fetched = 0
        self._lock = threading.Lock()

    def refresh(self, league, force=False):
        """Load the item list for a league (cached an hour). Safe to call from any thread."""
        with self._lock:
            age = 0 if force else MAX_AGE
            name = "scout-%s.json" % "".join(c for c in league if c.isalnum())
            try:
                data, when = net.cached_json(f"{API}/Leagues/{quote(league)}/Items", name, age, timeout=120)
            except (OSError, ValueError, urllib.error.URLError) as e:
                store.log_error(f"poe2scout download failed: {e}")
                return False
            if isinstance(data, list):
                self.items, self.fetched = data, when
            return bool(self.items)

    def rates(self):
        """What one of each currency is worth in Exalted Orbs, keyed by the trade site's currency id."""
        out = {i["ApiId"]: i["CurrentPrice"] for i in self.items if i.get("ApiId") and i.get("CurrentPrice")}
        out["exalted"] = 1.0
        return out

    def find(self, item):
        """poe2scout's entry for an item (uniques by name and base, everything else by name), or None."""
        if item["rarity"] == "Unique":
            return next((i for i in self.items if i.get("Name") == item["name"] and i.get("Type") == item["base"]),
                        None)
        return next((i for i in self.items if i.get("Text") == item["name"]), None)

    def history(self, league, item_id, count=10):
        """Past prices for an item, newest first: [(time text, price in Exalted, how many traded)]."""
        try:
            data = net.get_json(f"{API}/Leagues/{quote(league)}/Items/{item_id}/History?logCount={count}", timeout=30)
        except (OSError, ValueError, urllib.error.URLError) as e:
            store.log_error(f"poe2scout history failed: {e}")
            return []
        return [(h.get("Time", "")[:10], h.get("Price") or 0, h.get("Quantity") or 0)
                for h in data.get("PriceHistory", []) if h.get("Price")]

    def age_minutes(self):
        return int((time.time() - self.fetched) // 60) if self.fetched else None
