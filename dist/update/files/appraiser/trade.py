"""The official trade site's search, the way its own web page and Exiled Exchange 2 use it.

One price check is at most a few searches plus one fetch of the 10 cheapest listings. Every answer says how many
requests are allowed (X-Rate-Limit-Ip, e.g. "5:10:60" = 5 searches per 10 s, else a 60 s lockout); the Limiter keeps
under those numbers with one request to spare, and a 429 makes it wait as long as Retry-After says.
"""
import calendar
import math
import http.client
import json
import re
import sqlite3
import threading
import time
import urllib.error
from collections import deque
from urllib.parse import quote, urlparse

from . import market, net, store, values

SITE = "https://www.pathofexile.com"
STATUS = "securable"                     # "Instant Buyout" listings: the price you could actually pay now
WEAPON = re.compile(r"(Bows|Crossbows|Wands|Staves|Quarterstaves|Sceptres|Spears|Flails|Talismans|Maces"
                    r"|Swords|Axes|Daggers|Claws)$")
ARMOUR = re.compile(r"(Helmets|Body Armours|Gloves|Boots|Shields|Bucklers|Foci)$")
DEFENCE = re.compile(r"armour|evasion|energy shield|block")     # the only local stats armour has
KIND_GROUP = {"implicit": "implicit", "rune": "rune", "enchant": "enchant", "fractured": "fractured",
              "desecrated": "desecrated", "crafted": "crafted"}
# Learned from the site's own headers; these are the values it sent on 2026-12-16.
DEFAULT_RULES = {"search": [(5, 10), (15, 60), (30, 300)], "fetch": [(12, 4), (16, 12), (50, 300)],
                 "data": [(10, 10)]}
# A rule the site doesn't publish: on 2026-12-16/17 the 11th search within 5-7 minutes was refused for 600 s three
# times, while the published counts (X-Rate-Limit-Ip-State) said 7 of 30 per 5 minutes. Probably a bot filter in front
# of the site for non-browser clients. shortcut: (10, 600) is the guess from those refusals; Limiter.learn_hidden()
# tightens it from any further refusal and remembers that.
HIDDEN = {"search": (10, 600)}
TELLING = ("server", "retry-after", "cf-ray", "cf-mitigated")   # headers that say who refused a request


class Busy(Exception):
    """The trade site asked us to wait (or we would break its limit by asking now)."""

    def __init__(self, seconds):
        super().__init__(f"Trade site limit reached: try again in {int(seconds) + 1} s")
        self.seconds = seconds


class Superseded(Exception):
    """A search waiting its turn gave way to a newer request (raised from Limiter.on_wait)."""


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
        self.on_wait = None           # (thread id, fn(seconds)): told each second while that thread waits its turn
        saved = store.load("trade-limits.json", {})
        self.hidden = dict(HIDDEN, **{k: tuple(v) for k, v in saved.items() if isinstance(v, list) and len(v) == 2})

    def learn_hidden(self, policy, wait, headers):
        """The site refused a request although its published counts allowed it: a rule it doesn't publish. Take the
        number of our requests in that window as its limit (one fewer was allowed), keep the tighter rule, save it."""
        period = max(600, int(wait))
        now = time.monotonic()
        n = sum(1 for t in self.sent[policy] if now - t < period)
        # another program on this connection (a second copy, a seed run, the browser) counts too: the site's own
        # count for its longest window, if it's more than ours
        when, rules = self.state.get(policy, (None, []))
        if when is not None and now - when < period:
            n = max([n] + [used + sum(1 for t in self.sent[policy] if t > when) for _, p, used in rules
                           if p <= period])
        old = self.hidden.get(policy)
        hits = n - 1
        # fewer than 5 sent: not something we did, but a block already running (the first request after a start
        # gets it too) or someone else's; never learn below 5 per 10 min, one odd refusal mustn't cripple the app
        if hits >= 5 and (old is None or hits < old[0]):
            self.hidden[policy] = (hits, period)
            store.save("trade-limits.json", {k: list(v) for k, v in self.hidden.items() if HIDDEN.get(k) != v})
        store.log_error(f"trade site refused a {policy} request it didn't count against its published limits: "
                        f"{n} in {period} s, retry after {wait:.0f} s; headers "
                        f"{ {k: v for k, v in headers.items() if 'rate' in k.lower() or k.lower() in TELLING} }")

    def wait_turn(self, policy, max_wait=120):
        """Sleep until one more request is safe, then count it. Raises Busy if that would take over max_wait."""
        with self.lock:
            while True:
                wait = self.wait_for(policy, time.monotonic())
                if wait <= 0:
                    break
                if wait > max_wait:
                    raise Busy(wait)
                if self.on_wait and self.on_wait[0] == threading.get_ident():
                    self.on_wait[1](wait)
                time.sleep(min(wait, 1))
            sent = self.sent[policy]
            sent.append(time.monotonic())
            while len(sent) > 60:
                sent.popleft()

    def wait_for(self, policy, now):
        """Seconds until one more request is safe. Two parts, for each of the site's rules (say 30 per 300 s):
        - never past one under the limit, counting what others on this connection used (breaking it locks the whole
          connection out for minutes);
        - pace before that: free while under half of it, then the searches left are spread out until the oldest one
          drops out of the window. Searching non-stop then costs about 10 s a search (the site's own average) and
          never more than ~15 s, instead of reaching the limit and waiting minutes (simulated: 15 min of searches
          every half second)."""
        wait = self.hold_until[policy] - now
        for hits, period in self.rules[policy] + ([self.hidden[policy]] if policy in self.hidden else []):
            own = sorted(t for t in self.sent[policy] if now - t < period)
            foreign, until = self.foreign(policy, hits, period, now)
            n, cap = len(own) + foreign, max(hits - 1, 1)
            if n >= cap:            # wait until enough of the counted ones fall out of the window
                drops = sorted([t + period for t in own] + [until] * foreign)
                wait = max(wait, drops[n - cap] + 1 - now)     # + 1: the site's clock isn't ours to the second
            if own and hits / 2 <= n < cap:   # past half: spread what's left until the oldest one drops out
                drop = min([own[0] + period] + ([until] if foreign else []))
                wait = max(wait, own[-1] + (drop - own[-1]) / (cap - n + 1) - now)
        return wait

    def foreign(self, policy, hits, period, now):
        """(requests others made on this connection that the site still counts for this rule, when they drop out),
        from its last answer: its count minus ours. shortcut: assumes they all drop out a whole period after that
        answer (the site doesn't say when they were made)."""
        when, rules = self.state.get(policy, (None, []))
        used = next((u for h, p, u in rules if (h, p) == (hits, period)), 0)
        if when is None or now - when >= period:
            return 0, now
        ours = sum(1 for t in self.sent[policy] if when - period < t <= when)
        return max(0, used - ours), when + period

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
        hold = max((locked for _, _, locked in used_now), default=0)   # the site locked us out: as long as it says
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
        state = headers.get("X-Rate-Limit-Ip-State") or ""
        rules = headers.get("X-Rate-Limit-Ip") or ""
        published = any(int(u.split(":")[2]) or int(u.split(":")[0]) > int(r.split(":")[0])
                        for u, r in zip(state.split(","), rules.split(",")) if u.count(":") == 2 and r.count(":") == 2)
        if not published:
            LIMITER.learn_hidden(policy, wait, headers)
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
            stats, _ = net.cached_json(f"{SITE}/api/trade2/data/stats", "trade-stats.json", 24 * 3600)
            items, _ = net.cached_json(f"{SITE}/api/trade2/data/items", "trade-items.json", 24 * 3600)
            index = {}
            for group in stats.get("result", []):
                for e in group.get("entries", []):
                    ids = index.setdefault(e["text"].lower(), {})
                    if group["id"] not in ids:
                        ids[group["id"]] = e["id"]
                    elif "#" in e["text"]:      # a second stat with the same text is the weapon's own (local) one
                        index.setdefault(e["text"].lower() + " (local)", {}).setdefault(group["id"], e["id"])
            bases = {e["type"] for g in items.get("result", []) for e in g.get("entries", []) if e.get("type")}
            # all three or none: half-loaded lists would stick until a restart
            self.leagues = [x["id"] for x in leagues.get("result", []) if x.get("realm") == "poe2"]
            self.bases = sorted(bases, key=len, reverse=True)
            self.stats = index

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
        tries = [(key, 1)] + ([(key[:-1], 1)] if key.endswith("s") else [])   # "Has 2 Charm Slots": site says Slot
        for a, b in (("reduced", "increased"), ("less", "more")):
            if a in key:
                tries.append((key.replace(a, b), -1))
        group = KIND_GROUP.get(mod["kind"], "explicit")
        local = bool(WEAPON.search(cls) or ARMOUR.search(cls) and DEFENCE.search(key))
        for k, sign in tries:
            for cand in ([k + " (local)", k] if local else [k]):
                ids = self.stats.get(cand)
                if ids:
                    sid = ids.get(group) or ids.get("explicit") or next(iter(ids.values()))
                    return sid, (value * sign if value is not None else None)
        return None


CATALOG = Catalog()


# ------------------------------------------------------------------ searches
def build_query(item, base, filters=(), count=None):
    """The trade search for an item: uniques by name, everything else by base type; filters = [(id, min, max)] or
    [(id, min, max, must)] where an id 'prop.pdps' is one of the item's own numbers (DPS, armour...) and anything else
    a mod's stat. With count, any `count` of the mods not marked must have to match; the rest always must."""
    q = {"status": {"option": STATUS}, "filters": {}}
    if base:
        q["type"] = base
    if item["rarity"] == "Unique" and not item["unid"]:   # unidentified: the copy shows only the base
        q["name"] = item["name"]
    tf, misc = {}, {}
    if item["rarity"] in ("Rare", "Magic", "Normal") and not item["unid"]:
        tf["rarity"] = {"option": "nonunique"}
    filters = [tuple(f) + (True,) * (4 - len(f)) for f in filters]
    mods = [f for f in filters if not f[0].startswith("prop.")]
    if item["rarity"] in ("Normal", "Magic") and not mods and item["ilvl"]:
        tf["ilvl"] = {"min": item["ilvl"]}                   # a plain base is worth its item level
    if item["unid"]:
        misc["identified"] = {"option": "false"}
        if item["ilvl"]:
            tf["ilvl"] = {"min": item["ilvl"]}
    if item["gem_level"]:
        misc["gem_level"] = {"min": item["gem_level"]}
    if item["mods"] and item["stack"] is None:               # corruption changes what an item is worth
        misc["corrupted"] = {"option": "true" if item["corrupted"] else "false"}
        # like for like (as Exiled Exchange 2 does): a sanctified item (rolls x0.78-1.22, locked) only with
        # sanctified ones, twice corrupted with twice corrupted, and an ordinary item never with those or mirrored
        if item["rarity"] != "Unique":
            for key in ("sanctified", "mirrored") + (("twice_corrupted",) if item["corrupted"] else ()):
                misc[key] = {"option": "true" if item.get(key) else "false"}
            if item.get("veiled"):                           # unrevealed desecrated mods: priced by how many
                misc["veiled"] = {"option": "true"}
        else:                                                # a Vaal-cultivated unique is a market of its own
            misc["mutated"] = {"option": "true" if item.get("mutated") else "false"}
    maps = {"map_tier": {"min": item["tier"], "max": item["tier"]}} if item["tier"] else {}
    eq = {}
    for f in filters:
        key = f[0][5:]
        if f[0].startswith("prop.") and key in MAP_PROPS:
            maps["map_" + key] = limits(f[1], f[2])
        elif f[0].startswith("prop."):
            m = at_full_quality(item, key)
            eq[key] = limits(*(None if v is None else rnd(v * m) for v, rnd in ((f[1], math.floor),
                                                                                  (f[2], math.ceil))))
    for key, part in (("type_filters", tf), ("misc_filters", misc), ("equipment_filters", eq), ("map_filters", maps)):
        if part:
            q["filters"][key] = {"filters": part}
    if mods:
        def flt(rows):
            return [{"id": sid, **({"value": limits(lo, hi)} if limits(lo, hi) else {})} for sid, lo, hi, _ in rows]
        must = [f for f in mods if f[3] or not count]
        maybe = [(plain(f[0]),) + tuple(f[1:]) for f in mods if not (f[3] or not count)]
        # a fractured, crafted or desecrated mod is wanted for its stat, not its origin (a fractured +24 Strength
        # searched as fractured found only crafting bases, 2-18 div): the stat either way
        either = [f for f in must if plain(f[0]) != f[0]]
        must = [f for f in must if plain(f[0]) == f[0]]
        q["stats"] = ([{"type": "and", "filters": flt(must)}] if must else []) + [
            {"type": "count", "value": {"min": 1}, "filters": flt([(plain(f[0]),) + tuple(f[1:]), f])}
            for f in either] + ([{"type": "count", "value": {"min": count}, "filters": flt(maybe)}] if maybe else [])
    return {"query": q, "sort": {"price": "asc"}}


ORIGINS = ("fractured.", "crafted.", "desecrated.")


def plain(sid):
    """'fractured.stat_123' -> 'explicit.stat_123': the same stat as an ordinary mod."""
    return "explicit." + sid.split(".", 1)[1] if sid.startswith(ORIGINS) else sid


def at_full_quality(item, key):
    """The site files armour, evasion, energy shield and physical DPS as if at 20% quality (checked on 82 listings):
    the factor that turns the item's shown number into the site's."""
    f = (100 + max(item["quality"], 20)) / (100 + item["quality"])
    p = item["props"]
    if key in ("ar", "ev", "es", "pdps"):
        return f
    if key == "dps" and p.get("dps"):
        return (p.get("pdps", 0) * f + p.get("edps", 0)) / p["dps"]
    return 1


def limits(lo, hi):
    return {k: v for k, v in (("min", lo), ("max", hi)) if v is not None}


def value_band(value, ratio, own=False):
    """(min, max) around a roll: 80% -> 80-120% of it, so the listings are items like yours, not better ones.
    own: one of the item's own numbers (DPS, armour...), most of a weapon's or armour's worth: 80% -> 95-125%,
    items at least about as good, since the cheapest matches always sit at the bottom of the band (a 336 pDPS
    sword's cheapest 'similar' ones were 268-276 pDPS swords at 3-5 ex)."""
    if value is None:
        return None, None
    near, far = value * ratio, value * (2 - ratio)
    if own:
        near, far = value * (1 - (1 - ratio) / 4), value * (1 + (1 - ratio) * 1.25)
    lo, hi = (near, far) if value > 0 else (far, near)
    step = 1 if abs(value) >= 20 else 0.1                # rounded outwards, so your own roll is always inside
    return round(math.floor(lo / step + 1e-9) * step, 1), round(math.ceil(hi / step - 1e-9) * step, 1)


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
        rows.append({"id": r.get("id"), "ex": amount * rate if rate and amount else None,
                     "price": "%g %s" % (amount, price.get("currency", "")) if amount else "?",
                     "seller": (lst.get("account") or {}).get("name", ""), "when": ago(lst.get("indexed"))})
    return sorted(rows, key=lambda x: (x["ex"] is None, x["ex"] or 0))


def estimate(prices):
    """What the item can sell for: the cheapest listing found, where the market is. The search finds items like
    yours, and Instant Buyout prices are real, so nobody pays more for yours than for the cheapest of those; pricier
    listings are wishful asking prices. But a lone bargain isn't the market: with 4+ listings, a cheapest one under
    half the next is skipped (a sword's comparable listings: one at 7.4 ex, then eight at 22 ex); two or more at the
    bottom are a real floor (leveling gloves: 2, 2, then 12+)."""
    p = sorted(prices)
    if len(p) >= 4 and p[0] < p[1] / 2:
        p = p[1:]
    return p[0] if p else None


def link(league, body):
    """A trade site link that carries the search itself, so it never expires: the site runs it when opened."""
    return "%s/trade2/search/poe2/%s?q=%s" % (SITE, quote(league), quote(json.dumps(body, separators=(",", ":"))))


def still_listed(listing_id, query_id):
    """Is a listing still up? True, False (sold or removed), or None (couldn't tell). One fetch, no search."""
    try:
        data = call("fetch", f"{SITE}/api/trade2/fetch/{listing_id}?query={query_id}")
    except (Busy, OSError, ValueError):
        return None
    return bool([r for r in data.get("result", []) if r])


PROPS = (("dps", "Total DPS"), ("pdps", "Physical DPS"), ("edps", "Elemental DPS"), ("ar", "Armour"),
         ("ev", "Evasion"), ("es", "Energy Shield"), ("block", "Block chance"), ("spirit", "Spirit"),
         ("iir", "Item Rarity"), ("packsize", "Pack Size"), ("bonus", "Waystone Drop Chance"),
         ("rare_monsters", "Monster Rarity"), ("magic_monsters", "Monster Effectiveness"))
PERCENT = {"block", "iir", "packsize", "bonus", "rare_monsters", "magic_monsters"}
MAP_PROPS = PERCENT - {"block"}                # searched with the site's map filters (map_iir...), not equipment ones
# mods the item's own numbers already include: searching both would count them twice
COVERED = {"dps": re.compile(r"^Adds \d+ to \d+ (Physical|Fire|Cold|Lightning) Damage$|"
                             r"^\d+% increased (Physical Damage|Attack Speed)$"),
           "def": re.compile(r"^(\+?\d+%? (increased|to) (maximum )?)(Armour|Evasion Rating|Energy Shield)"
                             r"( and (Armour|Evasion|Energy Shield))?$"),
           "spirit": re.compile(r"^(\+\d+ to|\d+% increased) Spirit$")}


def mod_list(item):
    """Everything the search could use: the item's own numbers (DPS, armour...) and its mods, as
    [{text, stat: (id, value) or None, kind}]. Two mods with the same stat (say two life mods) become one line with
    their total, the way the trade site counts them."""
    out = [{"text": "%s %s%s" % (label, fmt_num(v), "%" if key in PERCENT else ""), "stat": ("prop." + key, v),
            "kind": "property", "tier": None, "weight": 3}
           for key, label in PROPS for v in [item["props"].get(key)] if v]
    base = CATALOG.base_of(item)
    lines = [m["text"] for m in item["mods"]]
    first = {}
    for m in [] if item["unid"] else item["mods"]:
        hit = CATALOG.stat_for(m, item["cls"])
        tier = values.tier(base, m["text"], m.get("tier"), lines) if m["kind"] not in BUILT_IN else None
        if hit and hit[0] in first and hit[1] is not None:
            earlier = out[first[hit[0]]]
            total = earlier["stat"][1] + hit[1]
            earlier["stat"] = (hit[0], total)
            if len(re.findall(r"\d+(?:\.\d+)?", earlier["text"])) == 1:
                earlier["text"] = re.sub(r"\d+(?:\.\d+)?", "%g" % total, earlier["text"])
            if tier and (not earlier["tier"] or tier[0] < earlier["tier"][0]):
                earlier["tier"] = tier                 # two mods added up: the better of their tiers
            continue
        if hit:
            first[hit[0]] = len(out)
        out.append({"text": m["text"], "stat": hit, "kind": m["kind"], "tier": tier,
                    "weight": values.weight(item, m["text"])})
    return total_resistance(out)


ELEMENTAL = re.compile(r"^\+?\d+% to (Fire|Cold|Lightning|all Elemental) Resistances?$")


def total_resistance(rows):
    """Two or more elemental resistances become one row on the site's own total (all-res counts three times): buyers
    want the total, so a fire + cold item is like a cold + lightning one."""
    res = [i for i, m in enumerate(rows) if m["stat"] and m["stat"][1] is not None and ELEMENTAL.match(m["text"])]
    if len(res) < 2:
        return rows
    parts = [rows[i] for i in res]
    total = sum(p["stat"][1] * (3 if "all Elemental" in p["text"] else 1) for p in parts)
    own = [p for p in parts if p["kind"] not in BUILT_IN]
    row = {"text": "+%g%% total Elemental Resistance (%s)" % (total, ", ".join(
               "all" if "all Elemental" in p["text"] else ELEMENTAL.match(p["text"]).group(1).lower() for p in parts)),
           "stat": ("pseudo.pseudo_total_elemental_resistance", total), "kind": "explicit" if own else "implicit",
           "tier": None,     # several mods: no one tier; ticked if any of them was worth it
           "weight": max(p.get("weight", 0) for p in parts) if any(adds_value(p) for p in own) else -1}
    return [row if i == res[0] else m for i, m in enumerate(rows) if i == res[0] or i not in res]


def fmt_num(v):
    return "%g" % v if v < 1000 else "%d" % v


BUILT_IN = {"implicit", "rune", "enchant"}     # come with the base or a socket, not what makes the item special


def default_choice(item, mods):
    """Which rows are ticked at first. Uniques: none (the name says enough). Weapons: the one DPS that matters
    (physical if it's most of it, elemental if that is, else the total), not the damage mods inside it. Armour: its
    defences, not the mods inside them. Waystones: rarity, pack size and drop chance, no mods. Mods: the ones that
    add value (values.py, adds_value): the slot's key mods at any tier, wanted mods in the upper half of their tiers,
    neutral ones only at the top; not junk, not low tiers, not implicit, rune or enchant mods."""
    if item["rarity"] == "Unique":
        return set()
    props = item["props"]
    pick = set()
    if props.get("dps"):
        share = props.get("pdps", 0) / props["dps"]
        pick.add("pdps" if share >= 0.67 else "edps" if share <= 0.33 else "dps")
    pick |= {k for k in ("ar", "ev", "es", "spirit", "iir", "packsize", "bonus") if props.get(k)}
    covered = [COVERED["dps"]] if "pdps" in pick or "edps" in pick or "dps" in pick else []
    covered += [COVERED["def"]] if pick & {"ar", "ev", "es"} else []
    covered += [COVERED["spirit"]] if "spirit" in pick else []
    chosen = set()
    for i, m in enumerate(mods):
        if not m["stat"]:
            continue
        if m["kind"] == "property":
            if m["stat"][0][5:] in pick:
                chosen.add(i)
        elif item.get("tier"):
            continue              # a waystone's monster mods hardly move its price: its tier and bonuses do
        elif m["kind"] not in BUILT_IN and not any(c.match(m["text"]) for c in covered) and adds_value(m):
            chosen.add(i)
    return chosen


def adds_value(m):
    """Worth searching on by default: a key mod at any tier, a wanted one in the upper half of its tiers (or of
    unknown tier), a neutral one only at tier 1-2 or of unknown tier (most jewel mods): a middling T4 Strength on a
    sword narrowed the search for nothing."""
    w, g = m.get("weight", 0), values.grade(m.get("tier"))
    return w >= 3 or (w >= 1 and g in ("top", "good", None)) or (w == 0 and g in ("top", None))


def is_key(m):
    """Always required in an automatic search: the item's own numbers and the slot's price-setting mods."""
    return m["kind"] == "property" or m.get("weight", 0) >= 3


def band_text(ratio):
    """'mods 80-120%, numbers 95-125% of yours' (the item's own numbers are searched at least about as good)."""
    if ratio >= 1:
        return "100%"
    return "mods %d-%d%%, numbers %d-%d%%" % (round(ratio * 100), round((2 - ratio) * 100),
                                              round((1 - (1 - ratio) / 4) * 100), round((1 + (1 - ratio) * 1.25) * 100))


def price_item(item, league, rates, chosen=None, ratio=0.8, bounds=None):
    """Search the trade site for an item. chosen = the row indexes the player ticked (all must match); None =
    automatic: with 3+ mods ticked, any n-1 of them (one search finds most), and only if nothing at all turns up,
    any n-2 with rolls 10% looser. bounds = {row: (min, max)} the player typed in. Returns a dict, or None if there
    is nothing to search on."""
    CATALOG.load()
    base = CATALOG.known(CATALOG.base_of(item))
    mods = mod_list(item)
    auto = chosen is None
    chosen = default_choice(item, mods) if auto else {i for i in chosen if i < len(mods) and mods[i]["stat"]}
    bounds = bounds or {}

    def filters(r, rows=None):
        return {i: bounds[i] if i in bounds else value_band(mods[i]["stat"][1], r, mods[i]["kind"] == "property")
                for i in sorted(rows or chosen)}

    keys = {i for i in chosen if is_key(mods[i])}
    others = chosen - keys
    n = len(others)
    if auto and chosen:
        # first try: the key mods (and the item's own numbers) all, the other good mods all, or any n-1 of them
        # with 3+; if nothing at all turns up, one looser try with just the key ones (or the best two mods)
        parts = (["%d key" % len(keys)] if keys else []) + (
            ["any %d of %d other mods" % (n - 1, n)] if n >= 3 else ["%d other" % n] if n else [])
        steps = [(ratio, n - 1 if n >= 3 else None, None, " + ".join(parts) + ", %s of yours" % band_text(ratio))]
        best = sorted(chosen, key=lambda i: (-mods[i].get("weight", 0), (mods[i].get("tier") or (99,))[0]))
        loose = keys or set(best[:2])
        if loose != chosen:
            steps.append((ratio - 0.1, None, loose, "%s only, %s of yours" % (
                "key mods" if keys else "best %d mods" % len(loose), band_text(ratio - 0.1))))
    elif chosen:
        what = "%d filter%s" % (len(chosen), "" if len(chosen) == 1 else "s")
        steps = [(ratio, None, None, what + (", your values" if bounds else ", %s of yours" % band_text(ratio)))]
    elif base or item["rarity"] == "Unique":
        steps = [(ratio, None, None, "name and base" if item["rarity"] == "Unique" else "base type only")]
    else:
        return None                                   # nothing to search on
    result = body = used = used_filters = None
    for r, count, rows, what in steps:
        used_filters = filters(r, rows)
        body = build_query(item, base, [(mods[i]["stat"][0], *used_filters[i], i in keys or not auto or not count)
                                        for i in used_filters], count)
        result, used = search(league, body), what
        if result.get("total"):              # any listing will do: each costs a search from the shared limit
            break
    got = fetch(result) if result.get("total") else []
    try:
        market.record(league, got, rates, item["cls"])      # every listing seen teaches the price model
    except (sqlite3.Error, OSError) as e:
        store.log_error(f"market database: {e}")
    rows = listing_rows(got, rates)
    return {"total": result.get("total", 0), "rows": rows, "prices": [x["ex"] for x in rows if x["ex"] is not None],
            "searched": used, "link": link(league, body), "query_id": result.get("id"), "mods": mods,
            "chosen": set(used_filters), "filters": used_filters}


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
