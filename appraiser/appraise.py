"""Turn a copied item into a price and a verdict: keep it, sell it on the market, or vendor it."""
from . import trade


def money(ex, rates):
    """'17 ex · 0.1 div · 2.5 c' for a value in Exalted Orbs."""
    if ex is None:
        return ""
    parts = ["%s ex" % fmt(ex)]
    div, chaos = rates.get("divine"), rates.get("chaos")
    if div:
        parts.append("%s div" % fmt(ex / div))
    if chaos:
        parts.append("%s c" % fmt(ex / chaos))
    return " · ".join(parts)


def fmt(n):
    if n >= 100:
        return "%d" % round(n)
    if n >= 10:
        return "%.0f" % n
    if n >= 1:
        return "%.1f" % n
    return "%.2f" % n


def verdict(item, value, threshold):
    """(kind, text). kind is keep, market, vendor or unknown."""
    if item["stack"] is not None:
        return "keep", "Keep it: currency. Trade it on the Currency Exchange if you don't need it."
    if value is None:
        return "unknown", "No price found: vendor it unless you want to use it."
    if value >= threshold:
        return "market", "Sell it on the market."
    return "vendor", "Vendor it: not worth listing (under %s ex)." % fmt(threshold)


def appraise(item, league, scout, settings, use_trade=True):
    """Everything the price pop-up shows for one item."""
    rates = scout.rates()
    threshold = float(settings.get("sell_threshold_ex", 3))
    out = {"item": item, "value": None, "each": None, "lines": [], "link": None, "source": None, "error": None}
    entry = scout.find(item)
    stack = item["stack"] or 1
    if entry and entry.get("CurrentPrice") and (item["stack"] is not None or item["rarity"] in ("Currency", "Gem")
                                                 or not use_trade):
        out["each"] = entry["CurrentPrice"]
        out["value"] = out["each"] * stack
        out["source"] = "poe2scout"
        if stack > 1:
            out["lines"].append("%s each × %d" % (money(out["each"], rates), stack))
    elif use_trade and item["stack"] is None:
        found, err = trade.guarded(trade.price_item, item, league, rates)
        out["error"] = err
        if found:
            out["link"], out["source"] = found["link"], "trade"
            prices = found["prices"]
            out["value"] = trade.estimate(prices)
            if found["total"]:
                out["lines"].append("%d listed · cheapest %s" % (found["total"], money(prices[0], rates))
                                    if prices else "%d listed (prices in currencies I can't value)" % found["total"])
            else:
                out["lines"].append("None listed right now")
            out["lines"].append("Searched: " + found["searched"])
            if found["unmatched"]:
                out["lines"].append("%d mod(s) couldn't be searched" % found["unmatched"])
    if out["value"] is None and entry:                       # nothing listed now: what it sold for before
        hist = scout.history(league, entry["ItemId"]) if entry.get("ItemId") else []
        if hist:
            when, price, _ = hist[0]
            out["value"], out["source"] = price * stack, "history"
            out["lines"].append("Not listed now. Last known price %s on %s" % (money(price, rates), when))
        elif entry.get("CurrentPrice"):
            out["value"], out["source"] = entry["CurrentPrice"] * stack, "poe2scout"
    out["money"] = money(out["value"], rates)
    out["verdict"] = verdict(item, out["value"], threshold)
    return out

