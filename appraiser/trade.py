"""The official trade site's search, the way its own web page and Exiled Exchange 2 use it.

One price check is at most a few searches plus one fetch of the 10 cheapest listings. Every answer says how many
requests are allowed (X-Rate-Limit-Ip, e.g. "5:10:60" = 5 searches per 10 s, else a 60 s lockout); the Limiter keeps
under those numbers with one request to spare, and a 429 makes it wait as long as Retry-After says.
"""
import json
import re
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from urllib.parse import quote

from . import net, store

SITE = "https://www.pathofexile.com"
STATUS = "securable"                     # "Instant Buyout" listings: the price you could actually pay now
WEAPON_OR_ARMOUR = re.compile(r"(Bows|Crossbows|Wands|Staves|Quarterstaves|Sceptres|Spears|Flails|Talismans|Maces"
                              r"|Swords|Axes|Daggers|Claws|Helmets|Body Armours|Gloves|Boots|Shields|Bucklers|Foci)$")
KIND_GROUP = {"implicit": "implicit", "rune": "rune", "enchant": "enchant", "fractured": "fractured",
              "desecrated": "desecrated", "crafted": "crafted"}
# Learned from the site's own headers; these are the values it sent on 2026-12-16.
DEFAULT_RULES = {"search": [(5, 10), (15, 60), (30, 300)], "fetch": [(12, 4), (16, 12), (50, 300)],
                 "data": [(10, 10)]}


class Busy(Exception):
    """The trade site asked us to wait (or we would break its limit by asking now)."""

    def __init__(self, seconds):
        super().__init__(f"The trade site asks to wait {int(seconds) + 1} s")
        self.seconds = seconds


class Limiter:
    def __init__(self):
        self.rules = {k: list(v) for k, v in DEFAULT_RULES.items()}
        self.sent = {k: deque() for k in DEFAULT_RULES}
        self.blocked_until = 0.0
        self.lock = threading.Lock()

    def wait_turn(self, policy, max_wait=8):
        """Sleep until one more request keeps us under every rule (with one to spare). Raises Busy if that's long."""
        with self.lock:
            now = time.monotonic()
            if self.blocked_until > now:
                raise Busy(self.blocked_until - now)
            sent = self.sent[policy]
            wait = 0.0
            for hits, period in self.rules[policy]:
                recent = [t for t in sent if now - t < period]
                if len(recent) >= max(hits - 1, 1):
                    wait = max(wait, recent[-(max(hits - 1, 1))] + period - now)
            if wait > max_wait:
                raise Busy(wait)
            if wait > 0:
                time.sleep(wait)
            sent.append(time.monotonic())
            while len(sent) > 50:
                sent.popleft()

    def learn(self, policy, headers):
        """Use the limits the site states in its answer."""
        text = headers.get("X-Rate-Limit-Ip") or headers.get("X-Rate-Limit-Account")
        if text:
            rules = [(int(h), int(p)) for h, p, _ in (r.split(":") for r in text.split(",")) if int(p) <= 3600]
            if rules:
                self.rules[policy] = rules

    def penalise(self, seconds):
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)


LIMITER = Limiter()


def call(policy, url, body=None, timeout=20):
    """GET (or POST JSON) on the trade site within its limits. Returns the decoded JSON answer."""
    LIMITER.wait_turn(policy)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": net.UA, "Accept": "application/json",
                                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            LIMITER.learn(policy, r.headers)
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 429:
            wait = float(e.headers.get("Retry-After") or 60)
            LIMITER.penalise(wait)
            raise Busy(wait) from e
        raise


# ------------------------------------------------------------------ the site's own lists (cached)
class Catalog:
    """Leagues, stat texts and item bases from the site's /api/trade2/data endpoints, cached on disk."""

    def __init__(self):
        self.stats = {}            # "# to maximum life" -> {group: stat id}
        self.bases = []            # every base type name, longest first (for magic item names)
        self.leagues = []
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self.stats:
                return
            leagues, _ = net.cached_json(f"{SITE}/api/trade2/data/leagues", "trade-leagues.json", 6 * 3600)
            self.leagues = [x["id"] for x in leagues.get("result", []) if x.get("realm") == "poe2"]
            stats, _ = net.cached_json(f"{SITE}/api/trade2/data/stats", "trade-stats.json", 24 * 3600)
            for group in stats.get("result", []):
                for e in group.get("entries", []):
                    self.stats.setdefault(e["text"].lower(), {})[group["id"]] = e["id"]
            items, _ = net.cached_json(f"{SITE}/api/trade2/data/items", "trade-items.json", 24 * 3600)
            bases = {e["type"] for g in items.get("result", []) for e in g.get("entries", []) if e.get("type")}
            self.bases = sorted(bases, key=len, reverse=True)

    def default_league(self):
        """The current challenge league (not Hardcore, not Standard), else the first one."""
        for lg in self.leagues:
            if lg not in ("Standard", "Hardcore") and not lg.startswith("HC ") and "SSF" not in lg:
                return lg
        return self.leagues[0] if self.leagues else "Standard"

    def base_of(self, item):
        """The base type: rares and uniques say it on line two; a magic name holds it among its affixes."""
        if item["rarity"] in ("Rare", "Unique") or not self.bases:
            return item["base"]
        return next((b for b in self.bases if b in item["name"]), item["base"])

    def known(self, base):
        """The site rejects a search for a base type it doesn't list (a new or misread one): search without it."""
        return base if not self.bases or base in self.bases else None

    def stat_for(self, mod, cls):
        """(stat id, value) for one mod line, or None. Numbers become #, '+' goes, 'reduced' counts as negative."""
        text = mod["text"]
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
        value = sum(nums) / len(nums) if nums else None     # "Adds 5 to 9" searches on the average, as the site does
        key = re.sub(r"\+?-?\d+(?:\.\d+)?", "#", text).lower().strip()
        tries = [(key, 1)]
        for a, b in (("reduced", "increased"), ("less", "more")):
            if a in key:
                tries.append((key.replace(a, b), -1))
        group = KIND_GROUP.get(mod["kind"], "explicit")
        local = bool(WEAPON_OR_ARMOUR.search(cls))
        for k, sign in tries:
            for cand in ([k + " (local)", k] if local else [k]):
                ids = self.stats.get(cand)
                if ids:
                    sid = ids.get(group) or ids.get("explicit") or next(iter(ids.values()))
                    return sid, (value * sign if value is not None else None)
        return None


CATALOG = Catalog()


# ------------------------------------------------------------------ searches
def build_query(item, base, stats=None, count=None, ratio=0.8):
    """The trade search for an item: uniques by name, everything else by base type and mods."""
    q = {"status": {"option": STATUS}, "filters": {}}
    if base:
        q["type"] = base
    if item["rarity"] == "Unique":
        q["name"] = item["name"]
    elif item["rarity"] in ("Rare", "Magic", "Normal") and not item["unid"]:
        q["filters"]["type_filters"] = {"filters": {"rarity": {"option": "nonunique"}}}
    tf = q["filters"].setdefault("type_filters", {"filters": {}})["filters"]
    if item["gem_level"]:
        q["filters"]["misc_filters"] = {"filters": {"gem_level": {"min": item["gem_level"]}}}
    if item["tier"]:
        q["filters"]["map_filters"] = {"filters": {"map_tier": {"min": item["tier"], "max": item["tier"]}}}
    if item["rarity"] in ("Normal", "Magic") and not stats and item["ilvl"]:
        tf["ilvl"] = {"min": item["ilvl"]}                   # a plain base is worth its item level
    if not tf:
        q["filters"].pop("type_filters")
    if stats:
        flt = []
        for sid, value in stats:
            f = {"id": sid}
            if value is not None:
                f["value"] = {"min": round(value * ratio, 1)} if value > 0 else {"max": round(value * ratio, 1)}
            flt.append(f)
        group = {"type": "count", "value": {"min": count}, "filters": flt} if count else {"type": "and",
                                                                                          "filters": flt}
        q["stats"] = [group]
    return {"query": q, "sort": {"price": "asc"}}


def search(league, body):
    return call("search", f"{SITE}/api/trade2/search/poe2/{quote(league)}", body)


def fetch(result):
    ids = result.get("result", [])[:10]
    if not ids:
        return []
    data = call("fetch", f"{SITE}/api/trade2/fetch/{','.join(ids)}?query={result['id']}")
    return [r for r in data.get("result", []) if r]


def listing_prices(listings, rates):
    """Each listing's price in Exalted Orbs (listings in a currency we can't value are left out)."""
    out = []
    for r in listings:
        price = (r.get("listing") or {}).get("price") or {}
        rate = rates.get(price.get("currency"))
        if rate and price.get("amount"):
            out.append(price["amount"] * rate)
    return sorted(out)


def estimate(prices):
    """A fair asking price from the cheapest listings: their median, skipping the single cheapest when there are
    enough of them (one very low listing is often bait or already sold)."""
    if not prices:
        return None
    use = prices[1:] if len(prices) >= 4 else prices
    return statistics.median(use)


def link(league, result):
    return f"{SITE}/trade2/search/poe2/{quote(league)}/{result['id']}"


def price_item(item, league, rates):
    """Search the trade site for an item. Returns a dict with total, prices (Exalted), what was searched and a link,
    or None if nothing could be searched. Rares widen step by step until a few matches turn up."""
    CATALOG.load()
    base = CATALOG.known(CATALOG.base_of(item))
    mods = [] if item["rarity"] == "Unique" or item["unid"] else item["mods"]
    stats = []
    for m in mods:
        hit = CATALOG.stat_for(m, item["cls"])
        if hit and hit[0] not in [s for s, _ in stats]:
            stats.append(hit)
    steps = [(stats, None, 0.8, "all %d mods, rolls at least 80%%" % len(stats))] if stats else []
    if len(stats) >= 3:
        steps.append((stats, len(stats) - 1, 0.7, "any %d of %d mods, rolls at least 70%%" % (len(stats) - 1,
                                                                                             len(stats))))
        steps.append((stats, len(stats) - 2, 0.6, "any %d of %d mods, rolls at least 60%%" % (len(stats) - 2,
                                                                                             len(stats))))
    if not steps and not base and item["rarity"] != "Unique":
        return None                                   # nothing to search on
    if not steps:
        steps = [(None, None, 0.8, "name and base" if item["rarity"] == "Unique" else "base type")]
    result, used = None, ""
    for flt, count, ratio, what in steps:
        result = search(league, build_query(item, base, flt, count, ratio))
        used = what
        if result.get("total", 0) >= 3:
            break
    listings = fetch(result) if result and result.get("total") else []
    return {"total": result.get("total", 0) if result else 0, "prices": listing_prices(listings, rates),
            "searched": used, "link": link(league, result) if result else None,
            "unmatched": len(mods) - len(stats)}


def guarded(fn, *args):
    """Run a trade call, turning network trouble into (None, message)."""
    try:
        return fn(*args), None
    except Busy as e:
        return None, str(e)
    except (OSError, ValueError, urllib.error.URLError) as e:
        store.log_error(f"trade search failed: {e}")
        return None, "Trade site didn't answer: %s" % e
