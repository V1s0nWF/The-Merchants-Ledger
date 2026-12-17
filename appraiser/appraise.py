"""Turn a copied item into a price and a verdict: keep it, sell it on the market, or vendor it."""
import calendar
import sqlite3
import time
from urllib.parse import quote

from . import model, store, trade, values


def money(ex, rates):
    """'17 ex · 0.1 div · 2.5 c' for a value in Exalted Orbs (a currency it rounds to nothing in is left out)."""
    if ex is None:
        return ""
    parts = ["%s ex" % fmt(ex)]
    for rid, short in (("divine", "div"), ("chaos", "c")):
        if rates.get(rid) and ex / rates[rid] >= 0.01:
            parts.append("%s %s" % (fmt(ex / rates[rid]), short))
    return " · ".join(parts)


def trend(hist):
    """(change in %, over how long) from poe2scout's past prices, newest first; None with fewer than two."""
    if len(hist) < 2 or not hist[-1][1]:
        return None
    try:
        t1 = calendar.timegm(time.strptime(hist[0][0][:19], "%Y-%m-%dT%H:%M:%S"))
        t0 = calendar.timegm(time.strptime(hist[-1][0][:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None
    hours = max(1, round((t1 - t0) / 3600))
    span = "%d h" % hours if hours < 48 else "%d days" % round(hours / 24)
    return round((hist[0][1] - hist[-1][1]) / hist[-1][1] * 100), span


def fmt(n):
    """12, 2.5, 1, 0.35: as many digits as the size of the number deserves, no trailing zeros."""
    if n >= 10:
        return "%d" % round(n)
    text = "%.1f" % n if n >= 1 else "%.2f" % n
    return text.rstrip("0").rstrip(".") if "." in text else text


def verdict(item, value, threshold, listed=False):
    """(kind, text). kind is keep, market, vendor or unknown. listed: the value is the cheapest live listing."""
    if item["stack"] is not None:
        return "keep", "Keep it: trade spares on the Currency Exchange."
    if value is None:
        return "unknown", "No price found: vendor it unless you want to use it."
    worth = ("similar ones start at %s ex" if listed else "worth about %s ex") % fmt(value)
    if value >= threshold:
        return "market", "Sell it: %s." % worth
    return "vendor", "Vendor it: %s (under %s ex)." % (worth, fmt(threshold))


def model_guess(item, league, rates):
    """(Exalted, listings it learned from, typical error factor) from the price model (model.py), or None when the
    app hasn't seen enough of this item class yet."""
    try:
        m = model.model_for(league, item["cls"])
        if not m or not rates.get("divine"):
            return None
        row = model.item_row(item, lambda mod: trade.CATALOG.stat_for(mod, item["cls"]),
                             lambda key: trade.at_full_quality(item, key))
        ex = model.estimate(m, row, rates["divine"])[0]
        return ex, m.n, model.shown_error(m)
    except (sqlite3.Error, OSError, ValueError, ZeroDivisionError, OverflowError) as e:
        store.log_error(f"price model: {e}")
        return None


def appraise(item, league, scout, settings, chosen=None, use_trade=True, live=False, bounds=None):
    """Everything the price pop-up shows for one item. chosen: the mod indexes the player ticked (None = automatic).
    live: the player asked for live listings (a unique otherwise takes poe2scout's price and costs no search).
    bounds: {row: (min, max)} the player typed in the pop-up's editor."""
    rates = scout.rates()
    threshold = float(settings.get("sell_threshold_ex", 3))
    out = {"item": item, "league": league, "value": None, "lines": [], "link": None, "source": None, "error": None,
           "mods": [], "chosen": set(), "rows": [], "total": None, "can_go_live": False, "filters": {},
           "query_id": None, "trend": None}
    entry = scout.find(item)
    stack = item["stack"] or 1
    if item["stack"] is not None:                             # currency and the like: the Currency Exchange
        out["link"] = trade.SITE + "/trade2/exchange/poe2/" + quote(league)
    if entry and entry.get("CurrentPrice") and (item["stack"] is not None or item["rarity"] in ("Currency", "Gem")
                                                 or not use_trade):
        out["value"], out["source"] = entry["CurrentPrice"] * stack, "poe2scout"
        if stack > 1:
            out["lines"].append("%s each × %d" % (money(entry["CurrentPrice"], rates), stack))
    elif (item["rarity"] == "Unique" and entry and entry.get("CurrentPrice") and chosen is None and not live
          and use_trade and not item.get("mutated")):        # poe2scout prices the ordinary copy only
        out["value"], out["source"], out["can_go_live"] = entry["CurrentPrice"], "poe2scout", True
        out["lines"].append("Typical price of any roll. Tick a mod, or check live listings, to price your rolls.")
        try:
            trade.CATALOG.load()
            out["mods"] = trade.mod_list(item)
        except (OSError, ValueError) as e:            # no trade lists: the price still stands
            store.log_error(f"trade lists unavailable: {e}")
    elif use_trade and item["stack"] is None:
        ratio = float(settings.get("roll_percent", 80)) / 100
        found, err = trade.guarded(trade.price_item, item, league, rates, chosen, ratio, bounds)
        out["error"] = err
        if found:
            out.update(link=found["link"], source="trade", rows=found["rows"], total=found["total"],
                       mods=found["mods"], chosen=found["chosen"], filters=found["filters"],
                       query_id=found["query_id"])
            prices = found["prices"]
            out["value"] = trade.estimate(prices)
            if prices and out["value"] != min(prices):
                out["lines"].append("One listing at %s ex is far under the rest: a bargain that will sell at once, "
                                    "so the price is the next" % fmt(min(prices)))
            if len(prices) > 1 and prices[-1] > prices[0] * 1.2:
                out["lines"].append("Listed from %s to %s%s" % (fmt(prices[0]), fmt(prices[-1]),
                                                               " ex" if len(found["rows"]) == found["total"] else
                                                               " ex (cheapest %d)" % len(found["rows"])))
            out["lines"].append("Searched: " + found["searched"])
            if 0 < found["total"] <= 2:
                out["lines"].append("Only %d like it for sale: take the price as a rough guide" % found["total"])
            if not found["total"]:
                out["lines"].append("None listed right now")
    if item["rarity"] == "Rare" and not item["unid"] and not item["tier"] and use_trade:
        guess = model_guess(item, league, rates)
        if guess:
            ex, n, err = guess
            out["model"] = guess
            usually = " (usually within ×%.1f)" % err if err else ""
            if out["value"] is None:                         # nothing like it listed: the model's estimate stands in
                out["value"], out["source"] = ex, "model"
                out["lines"].append("Estimated from %d %s listings the app has seen%s" % (n, item["cls"].lower(),
                                                                                         usually))
            else:
                # the cheapest similar listing is what to undercut; the model says what items like it are asking
                # (shown under the price, where the two are compared)
                out["model_line"] = "Items like it ask about %s ex  ·  market model%s" % (
                    fmt(ex), ", ±×%.1f" % err if err else "")
    if out["value"] is None and entry:                       # nothing listed now: what it sold for before
        hist = scout.history(league, entry["ItemId"]) if entry.get("ItemId") else []
        if hist:
            when, price, _ = hist[0]
            out["value"], out["source"] = price * stack, "history"
            out["lines"].append(("Last known price on %s (poe2scout)" if out["error"] else
                                 "None listed now. Last known price on %s (poe2scout)") % when[:10])
        elif entry.get("CurrentPrice"):
            out["value"], out["source"] = entry["CurrentPrice"] * stack, "poe2scout"
    if out["source"] in ("poe2scout", "history") and entry and entry.get("ItemId"):
        out["trend"] = trend(scout.history(league, entry["ItemId"]))
    out["budget"] = trade.LIMITER.budget()
    out["money"] = money(out["value"], rates)
    out["verdict"] = verdict(item, out["value"], threshold, out["source"] == "trade")
    # uniques sell on their name, waystones on their tier and bonuses: the mod summary is for the rest
    strong, note = values.summary(out["mods"]) if item["rarity"] != "Unique" and not item["tier"] else (False, None)
    if note:
        out["lines"].insert(0, note)
    if out["value"] is None and out["total"] == 0:
        if strong:                                     # good mods nobody else is selling: don't say vendor it
            out["verdict"] = ("keep", "Worth a closer look: strong mods, but nothing like it is listed. Check the "
                                      "trade site before vendoring it.")
        elif len(out["chosen"]) > 1:
            out["verdict"] = ("unknown", "Nothing listed like this: untick a few mods to widen the search.")
    return out
