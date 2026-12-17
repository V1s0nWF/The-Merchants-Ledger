"""The app's own market database: every trade listing it has seen (class, base, mod values and tiers, the item's
numbers at 20% quality, price), kept in the data folder to learn what items are worth when nothing like them is
listed (model.py). Nothing leaves the PC; sellers are stored only as a short hash, to spot one seller's many items."""
import hashlib
import json
import re
import sqlite3
import threading
import time

from . import store

_lock = threading.Lock()
SCHEMA = """CREATE TABLE IF NOT EXISTS listing (
    id TEXT PRIMARY KEY, league TEXT, cls TEXT, base TEXT, ilvl INTEGER, corrupted INTEGER, fractured INTEGER,
    quality INTEGER, props TEXT, mods TEXT, amount REAL, currency TEXT, ex REAL, div REAL, indexed TEXT,
    seller TEXT, first_seen REAL, last_seen REAL)"""
MARKUP = re.compile(r"\[([^\]|]*\|)?([^\]]*)\]")          # "[Critical|Critical Hit]" -> "Critical Hit"
KINDS = ("implicit", "explicit", "fractured", "desecrated", "crafted", "rune", "enchant")
PROPS = ("ar", "ev", "es", "pdps", "edps", "dps")       # the item's own numbers (the site's, at 20% quality)


def class_key(name):
    """'Quarterstaves' (the copy's Item Class) and 'Quarterstaff' (a listing's) -> 'quarterstaff'."""
    key = MARKUP.sub(r"\2", name or "").strip().lower()
    for plural, one in (("staves", "staff"), ("foci", "focus")):
        key = key.replace(plural, one)
    key = key[:-1] if key.endswith("s") and not key.endswith(("ss", "us")) else key
    return "shield" if key.endswith(("shield", "targe")) else key   # the copy says Shields for every kind


def connect():
    store.ensure_dirs()
    db = sqlite3.connect(str(store.HOME / "market.sqlite"), timeout=10)
    db.execute(SCHEMA)
    try:   # how many listings this one stands for (a seed samples 20 per price point; 1 = a natural sample)
        db.execute("ALTER TABLE listing ADD COLUMN weight REAL DEFAULT 1")
    except sqlite3.OperationalError:
        pass                                             # already there
    return db


def number(text):
    """The value of a mod line as the trade site searches it: the average of its numbers."""
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    return sum(nums) / len(nums) if nums else 1.0


def mods_of(item):
    """[[stat number, value, kind, tier label or '', text]] for a fetched listing's item. The stat number joins the
    same stat across explicit / fractured / desecrated ('stat_3299347043')."""
    out = []
    for kind in KINDS:
        for line in item.get(kind + "Mods") or []:
            if isinstance(line, str):
                text, stat, tier = MARKUP.sub(r"\2", line), "", ""
            else:
                text = MARKUP.sub(r"\2", line.get("description", ""))
                stat = (line.get("hash") or "").split(".")[-1]
                tier = ((line.get("mods") or [{}])[0] or {}).get("tier", "")
            out.append([stat, number(text), kind, tier, text])
    return out


def record(league, listings, rates, cls=None, weight=1.0):
    """Save fetched listings (a later sighting only moves last_seen). cls: the item class when the caller knows it
    (the search was for one class), else the listing's own. weight: how many listings each stands for (a seed's
    sample of a price point); a price check's own listings are a natural sample, 1."""
    if not listings:
        return
    now = time.time()
    rows = []
    for r in listings:
        item, lst = r.get("item") or {}, r.get("listing") or {}
        price = lst.get("price") or {}
        rate, amount = rates.get(price.get("currency")), price.get("amount")
        if not (r.get("id") and rate and amount and item.get("rarity") == "Rare"):
            continue
        ex = amount * rate
        props = {k: v for k, v in (item.get("extended") or {}).items() if k in PROPS}
        name = cls or ((item.get("properties") or [{}])[0].get("name", ""))
        quality = next((int(re.sub(r"\D", "", p["values"][0][0]) or 0) for p in item.get("properties") or []
                        if p.get("name") == "Quality" and p.get("values")), 0)
        seller = hashlib.sha1(((lst.get("account") or {}).get("name", "")).encode()).hexdigest()[:10]
        rows.append((r["id"], league, class_key(name), item.get("baseType", ""), item.get("ilvl", 0),
                     int(bool(item.get("corrupted"))), int(bool(item.get("fractured"))), quality, json.dumps(props),
                     json.dumps(mods_of(item)), amount, price.get("currency"), ex, ex / rates.get("divine", ex) if
                     rates.get("divine") else None, lst.get("indexed"), seller, now, now, weight))
    with _lock:
        db = connect()
        try:
            with db:
                db.executemany("INSERT INTO listing VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO "
                               "UPDATE SET last_seen=excluded.last_seen, amount=excluded.amount, ex=excluded.ex, "
                               "div=excluded.div", rows)
        finally:
            db.close()


def rows(league, cls):
    """Every saved listing of one class in one league, newest first, as dicts."""
    with _lock:
        db = connect()
        try:
            cur = db.execute("SELECT * FROM listing WHERE league=? AND cls=? ORDER BY last_seen DESC",
                             (league, class_key(cls)))
            names = [c[0] for c in cur.description]
            out = [dict(zip(names, r)) for r in cur.fetchall()]
        finally:
            db.close()
    for r in out:
        r["props"], r["mods"] = json.loads(r["props"]), json.loads(r["mods"])
    return out
