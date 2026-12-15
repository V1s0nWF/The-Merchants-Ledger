"""The official trade site's search, the way its own web page and Exiled Exchange 2 use it.

One price check is at most a few searches plus one fetch of the 10 cheapest listings. Every answer says how many
requests are allowed (X-Rate-Limit-Ip, e.g. "5:10:60" = 5 searches per 10 s, else a 60 s lockout); the Limiter keeps
under those numbers with one request to spare, and a 429 makes it wait as long as Retry-After says.
"""
import calendar
import http.client
import json
import re
import threading
import time
import urllib.error
from collections import deque
from urllib.parse import quote, urlparse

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
        super().__init__(f"Trade site limit reached: try again in {int(seconds) + 1} s")
        self.seconds = seconds


class Limiter:
    """Keeps this app under the trade site's limits. It counts its own requests, and also reads how much of the limit
    is used by everything on this internet connection (the site's -State headers: a browser tab, a second copy of
    the app), because breaking the limit locks the whole connection out, the player's browser included."""

    def __init__(self):
        self.rules = {k: list(v) for k, v in DEFAULT_RULES.items()}
        self.sent = {k: deque() for k in DEFAULT_RULES}
        self.hold_until = {k: 0.0 for k in DEFAULT_RULES}
        self.state = {}               # policy -> (when, [(hits, period, used)]) from the site's last answer
        self.lock = threading.Lock()

    def wait_turn(self, policy, max_wait=15):   # a short wait beats a failed check
        """Sleep until one more request keeps us under every rule (with one to spare). Raises Busy if that's long."""
        with self.lock:
            now = time.monotonic()
            wait = self.hold_until[policy] - now
            sent = self.sent[policy]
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
        """Use the limits the site states in its answer, and how much of them is already used."""
        text = headers.get("X-Rate-Limit-Ip")
        state = headers.get("X-Rate-Limit-Ip-State")
        if not text:
            return
        rules = [tuple(int(n) for n in r.split(":")) for r in text.split(",")]
        self.rules[policy] = [(h, p) for h, p, _ in rules if p <= 3600]
        if not state:
            return
        used_now = [tuple(int(n) for n in r.split(":")) for r in state.split(",")]
        self.state[policy] = (time.monotonic(), [(h, p, u[0]) for (h, p, _), u in zip(rules, used_now)])
        hold = 0
        for (hits, period, _), (used, _, locked) in zip(rules, (tuple(int(n) for n in r.split(":"))
                                                               for r in state.split(","))):
            if locked:
                hold = max(hold, locked)
            elif used >= hits - 1:
                # shortcut: waits the whole period, not until the oldest request expires (the site doesn't say when)
                hold = max(hold, period)
        if hold:
            self.hold_until[policy] = max(self.hold_until[policy], time.monotonic() + hold)

    def budget(self, policy="search"):
        """(searches left before the limit, the limit, its period in seconds) for the tightest rule right now, from
        the site's last count plus our own requests since; None before the first answer."""
        if policy not in self.state:
            return None
        when, rules = self.state[policy]
        now, best = time.monotonic(), None
        for hits, period, used in rules:
            if now - when >= period:
                used = 0
            used += sum(1 for t in self.sent[policy] if t > when and now - t < period)
            left = max(0, hits - used)
            if best is None or left < best[0]:
                best = (left, hits, period)
        return best

    def penalise(self, policy, seconds):
        self.hold_until[policy] = max(self.hold_until[policy], time.monotonic() + seconds)


LIMITER = Limiter()


_conn, _conn_lock = None, threading.Lock()


def _send(method, path, data, timeout):
    """One request over a kept-open connection (a new TLS handshake costs ~50 ms a request). A connection the site
    closed while idle is reopened once; nothing reached the site on it, so nothing is counted twice."""
    global _conn
    headers = {"User-Agent": net.UA, "Accept": "application/json", "Content-Type": "application/json"}
    with _conn_lock:
        for attempt in (1, 2):
            if _conn is None:
                _conn = http.client.HTTPSConnection(urlparse(SITE).hostname, timeout=timeout)
            try:
                _conn.request(method, path, body=data, headers=headers)
                r = _conn.getresponse()
                return r.status, r.headers, r.read()
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                _conn.close()
                _conn = None
                if attempt == 2:
                    raise
            except (OSError, http.client.HTTPException):
                _conn.close()
                _conn = None
                raise


def call(policy, url, body=None, timeout=20):
    """GET (or POST JSON) on the trade site within its limits. Returns the decoded JSON answer."""
    LIMITER.wait_turn(policy)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    status, headers, raw = _send("POST" if data else "GET", url[len(SITE):], data, timeout)
    LIMITER.learn(policy, headers)
    if status == 429:
        wait = float(headers.get("Retry-After") or 60)
        LIMITER.penalise(policy, wait)
        raise Busy(wait)
    if status >= 400:                                 # e.g. 400 "Unknown item base type": say what the site said
        try:
            reason = json.loads(raw)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = "HTTP %d" % status
        raise OSError("trade site: %s" % reason)
    return json.loads(raw)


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
                # a band around your roll (80% -> 80-120%), so the listings are items like yours, not better ones
                near, far = round(value * ratio, 1), round(value * (2 - ratio), 1)
                f["value"] = {"min": near, "max": far} if value > 0 else {"min": far, "max": near}
            flt.append(f)
        group = {"type": "count", "value": {"min": count}, "filters": flt} if count else {"type": "and",
                                                                                          "filters": flt}
        q["stats"] = [group]
    return {"query": q, "sort": {"price": "asc"}}


CACHE_FOR = 900               # an identical search within 15 minutes reuses its answer: searches are the scarce part
_cache = {}


def cached(key, make):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_FOR:
        return hit[1]
    value = make()
    _cache[key] = (time.monotonic(), value)
    for k in [k for k, (t, _) in _cache.items() if time.monotonic() - t > CACHE_FOR]:
        del _cache[k]
    return value


def search(league, body):
    return cached(("search", league, json.dumps(body, sort_keys=True)),
                  lambda: call("search", f"{SITE}/api/trade2/search/poe2/{quote(league)}", body))


def fetch(result):
    ids = result.get("result", [])[:10]
    if not ids:
        return []
    data = cached(("fetch", result["id"]),
                  lambda: call("fetch", f"{SITE}/api/trade2/fetch/{','.join(ids)}?query={result['id']}"))
    return [r for r in data.get("result", []) if r]


def ago(iso):
    """'2026-12-16T05:10:00Z' -> '3h' (how long a listing has been up)."""
    try:
        secs = time.time() - calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return ""
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if secs >= size:
            return "%d%s" % (secs // size, unit)
    return "now"


def listing_rows(listings, rates):
    """The fetched listings, cheapest first: price in Exalted (None if we can't value its currency), the price as
    listed, the seller and how long ago it was listed."""
    rows = []
    for r in listings:
        lst = r.get("listing") or {}
        price = lst.get("price") or {}
        rate, amount = rates.get(price.get("currency")), price.get("amount")
        rows.append({"ex": amount * rate if rate and amount else None,
                     "price": "%g %s" % (amount, price.get("currency", "")) if amount else "?",
                     "seller": (lst.get("account") or {}).get("name", ""), "when": ago(lst.get("indexed"))})
    return sorted(rows, key=lambda x: (x["ex"] is None, x["ex"] or 0))


def estimate(prices):
    """What the item can sell for: the cheapest listing found. The search finds items like yours (each mod within a
    band around your roll), and Instant Buyout prices are real (anyone can pay them now), so nobody pays more for
    yours than for the cheapest of those. Pricier listings are wishful asking prices."""
    return min(prices) if prices else None


def link(league, result):
    return f"{SITE}/trade2/search/poe2/{quote(league)}/{result['id']}"


def mod_list(item):
    """Every mod the search could use: [{text, stat: (id, value) or None}]. Two mods with the same stat (say two life
    mods) become one line with their total, the way the trade site counts them."""
    out, first = [], {}
    for m in [] if item["unid"] else item["mods"]:
        hit = CATALOG.stat_for(m, item["cls"])
        if hit and hit[0] in first and hit[1] is not None:
            earlier = out[first[hit[0]]]
            total = earlier["stat"][1] + hit[1]
            earlier["stat"] = (hit[0], total)
            if len(re.findall(r"\d+(?:\.\d+)?", earlier["text"])) == 1:
                earlier["text"] = re.sub(r"\d+(?:\.\d+)?", "%g" % total, earlier["text"])
            continue
        if hit:
            first[hit[0]] = len(out)
        out.append({"text": m["text"], "stat": hit, "kind": m["kind"]})
    return out


BUILT_IN = {"implicit", "rune", "enchant"}     # come with the base or a socket, not what makes the item special


def default_choice(item, mods):
    """Which mods are ticked at first: a rare's or magic item's own mods; none of a unique's (its name says enough)."""
    if item["rarity"] == "Unique":
        return set()
    return {i for i, m in enumerate(mods) if m["stat"] and m["kind"] not in BUILT_IN}


def band(ratio):
    return "%d-%d%%" % (round(ratio * 100), round((2 - ratio) * 100)) if ratio < 1 else "100%"


def price_item(item, league, rates, chosen=None, ratio=0.8):
    """Search the trade site for an item. chosen = the mod indexes the player ticked (all must match); None =
    automatic: a rare with 3+ mods searches for any n-1 of its n mods (one search finds most), and only if nothing
    at all turns up, any n-2 with rolls 10% lower. Returns a dict, or None if there is nothing to search on."""
    CATALOG.load()
    base = CATALOG.known(CATALOG.base_of(item))
    mods = mod_list(item)
    auto = chosen is None
    chosen = default_choice(item, mods) if auto else {i for i in chosen if i < len(mods) and mods[i]["stat"]}
    stats = [mods[i]["stat"] for i in sorted(chosen)]
    n = len(stats)
    if auto and n >= 3:
        steps = [(stats, n - drop, r, "any %d of %d mods, rolls %s of yours" % (n - drop, n, band(r)))
                 for drop, r in ((1, ratio), (2, ratio - 0.1))]
    else:
        steps = [(stats, None, ratio, "%d mod%s, rolls %s of yours" % (n, "" if n == 1 else "s", band(ratio)))
                 ] if stats else []
    if not steps and not base and item["rarity"] != "Unique":
        return None                                   # nothing to search on
    if not steps:
        steps = [(None, None, ratio, "name and base" if item["rarity"] == "Unique" else "base type only")]
    result, used = None, ""
    for flt, count, r, what in steps:
        result = search(league, build_query(item, base, flt, count, r))
        used = what
        if result.get("total"):              # any listing will do: each costs a search from the shared limit
            break
    rows = listing_rows(fetch(result) if result.get("total") else [], rates)
    return {"total": result.get("total", 0), "rows": rows, "prices": [x["ex"] for x in rows if x["ex"] is not None],
            "searched": used, "link": link(league, result), "mods": mods, "chosen": chosen}


def guarded(fn, *args):
    """Run a trade call, turning network trouble into (None, message)."""
    try:
        return fn(*args), None
    except Busy as e:
        return None, str(e)
    except (OSError, ValueError, urllib.error.URLError) as e:
        store.log_error(f"trade search failed: {e}")
        text = str(e)
        if text.startswith("trade site:"):           # the site said what was wrong: show that
            return None, "T" + text[1:]
        return None, "Trade site didn't answer: " + text
