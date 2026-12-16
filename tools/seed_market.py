"""One-time seed of the market database (the user asked for it on 2026-12-16): rare listings across the gear
classes the meta uses and across price ranges, so the price model has something to learn from on day one.

    py -3 tools/seed_market.py [--per 20] [--gap 30]

Paced under the trade site's limits through the app's own limiter, which also counts what the player's browser uses
and keeps to the rule the site doesn't publish (about 10 searches per 10 minutes): 12 price points x 10 classes is
about 2 hours. Run it when nobody is playing (it uses the connection's whole search budget). Safe to stop and rerun:
price points already filled are skipped, listings already saved are only marked seen again."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from appraiser import market, store, trade  # noqa: E402
from appraiser.scout import Scout  # noqa: E402

CATEGORIES = ["armour.boots", "armour.gloves", "armour.helmet", "armour.chest", "accessory.ring", "accessory.amulet",
              "accessory.belt", "armour.quiver", "armour.focus", "armour.shield", "armour.buckler", "jewel",
              "weapon.twosword", "weapon.onesword", "weapon.dagger", "weapon.trap", "weapon.bow", "weapon.crossbow",
              "weapon.warstaff", "weapon.spear", "weapon.sceptre", "weapon.wand", "weapon.staff", "weapon.twomace"]
KEYS = {"armour.chest": "body armour", "armour.shield": "shield", "accessory.ring": "ring", "jewel": "jewel",
        "weapon.twosword": "two hand sword", "weapon.onesword": "one hand sword", "weapon.warstaff": "quarterstaff",
        "weapon.twomace": "two hand mace"}      # category -> class key, where the category's name isn't it
# Narrow price points (Exalted Orbs, each 30% wide): the site returns only the 100 cheapest of a search, so a wide
# bracket gives 100 items at its floor price (the first run, 2026-12-17: 400 listings all at 1 ex).
BRACKETS = [(p, round(p * 1.3, 1)) for p in (1, 2, 4, 8, 15, 30, 60, 120, 250, 500, 1000)] + [(1500, None)]
MAIN = ["armour.boots", "armour.gloves", "armour.helmet", "armour.chest", "accessory.ring", "accessory.amulet",
        "accessory.belt", "weapon.twosword", "weapon.bow", "weapon.trap"]   # the most-played builds' slots


def body(category, lo, hi):
    price = {"min": lo, **({"max": hi} if hi else {})}
    return {"query": {"status": {"option": trade.STATUS}, "filters": {
        "type_filters": {"filters": {"category": {"option": category}, "rarity": {"option": "rare"}}},
        "misc_filters": {"filters": {"identified": {"option": "true"}}},
        "trade_filters": {"filters": {"price": price, "collapse": {"option": "true"}}}}},   # one listing per seller
        "sort": {"price": "asc"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per", type=int, default=20)
    ap.add_argument("--gap", type=float, default=30)
    ap.add_argument("--all", action="store_true", help="every category, not just the main ten (about 5 hours)")
    args = ap.parse_args()
    categories = CATEGORIES if args.all else MAIN
    trade.CATALOG.load()
    league = trade.CATALOG.default_league()
    scout = Scout()
    scout.refresh(league)
    rates = scout.rates()
    print(f"league {league}; 1 div = {rates.get('divine', 0):.0f} ex; DB {store.HOME / 'market.sqlite'}", flush=True)
    saved, last, totals = 0, 0.0, {}
    db = market.connect()
    have = {}             # (class key, bracket) -> listings already saved: a rerun skips what's done
    for cls, ex in db.execute("SELECT cls, ex FROM listing WHERE league=?", (league,)):
        for lo, hi in BRACKETS:
            if ex >= lo and (hi is None or ex <= hi):
                have[(cls, lo)] = have.get((cls, lo), 0) + 1
    db.close()
    for lo, hi in BRACKETS:
        for cat in categories:
            if have.get((market.class_key(KEYS.get(cat, cat.split(".")[-1])), lo), 0) >= args.per // 2:
                continue
            time.sleep(max(0.0, last + args.gap - time.monotonic()))
            last = time.monotonic()
            try:
                res = trade.call("search", f"{trade.SITE}/api/trade2/search/poe2/{trade.quote(league)}",
                                 body(cat, lo, hi))
                ids = res.get("result", [])
                step = max(1, len(ids) // args.per)
                pick = ids[::step][:args.per]                    # spread over the bracket, not just its cheapest
                got = []
                for i in range(0, len(pick), 10):
                    data = trade.call("fetch", f"{trade.SITE}/api/trade2/fetch/{','.join(pick[i:i + 10])}"
                                               f"?query={res['id']}")
                    got += [r for r in data.get("result", []) if r]
                # each stands for (listings at this price point) / (sampled); the open top point also holds joke
                # prices, so it counts as the point below it. The site caps totals at 10,000.
                total = min(res.get("total", 0), 10000) if hi else totals.get(cat, len(got))
                totals[cat] = total
                market.record(league, got, rates, cls="Jewels" if cat == "jewel" else None,
                              weight=max(total, 1) / max(len(got), 1) + 1e-6)    # + 1e-6: never exactly 1 (natural)
                saved += len(got)
                print(f"{cat:18} {lo}-{hi or '':<5} total {res.get('total', 0):>6}  saved {len(got):>2}  "
                      f"(all {saved})", flush=True)
            except trade.Busy as e:
                # say why: the site's own counts, and any hold (a lockout the site announced)
                print(f"{cat} {lo}-{hi}: trade site busy, waiting {e.seconds:.0f} s; state {trade.LIMITER.state}; "
                      f"holds { {k: round(v - time.monotonic()) for k, v in trade.LIMITER.hold_until.items()} }",
                      flush=True)
                time.sleep(e.seconds + 1)
            except (OSError, ValueError) as e:
                print(f"{cat} {lo}-{hi}: {e}", flush=True)
                time.sleep(10)
    print("done", saved, flush=True)


if __name__ == "__main__":
    main()
