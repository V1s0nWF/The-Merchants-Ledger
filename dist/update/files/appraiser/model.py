"""A price model per item class, learned from the app's own market database (market.py), for when nothing close to
an item is listed. Standard library only.

Each listing becomes numbers: every common mod's value scaled to that class (so "+80 life" on a ring and on a body
armour each mean what they mean there), the total elemental resistance, the item's DPS and defences at 20% quality,
item level, corrupted / fractured, how many mods, and its base type. Two estimates, in log Divine Orbs at the time of
listing (so the Exalted Orb's inflation over a league doesn't skew old prices; recent listings count more):
- ridge regression with a second pass that adds products of the most valuable mods (synergy: two mods that sell
  together can be worth more than each alone);
- the 12 most similar listings, similarity weighted by what the regression learned, outer 20% trimmed.
The answer is the average of the two. Its typical error is measured by cross-validation and shown with it."""
import math
import threading
import time

from . import market

FIRE, COLD, LIGHT, ALL_RES = "stat_3372524247", "stat_4220027924", "stat_1671376347", "stat_2901986750"
PROPS = market.PROPS
MIN_ROWS = 40                 # fewer listings than this for a class: no estimate
K, TRIM, RIDGE, PAIRS = 12, 0.2, 3.0, 8
HALF_LIFE_DAYS = 7
_lock = threading.Lock()
_models = {}                  # (league, class key) -> (trained at, row count, Model)


def age_days(iso, now=None):
    try:
        then = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, ((now or time.time()) - then) / 86400)


def stats_of(row):
    """{feature key: value}: mods by stat (implicit/rune/enchant kept apart, since they come with the base), plus the
    total elemental resistance the way buyers and the site count it. (Tier features were tried on 1,140 real listings
    on 2026-12-17: no better than the values, three times slower.)"""
    out = {}
    for m in row["mods"]:
        stat, value, kind = m[0], m[1], m[2]
        if not stat:
            continue
        key = stat if kind not in ("implicit", "rune", "enchant") else kind[0] + ":" + stat
        out[key] = out.get(key, 0.0) + abs(value)
    res = sum(abs(v) * (3 if s == ALL_RES else 1) for s, v, _, _, _ in row["mods"] if s in (FIRE, COLD, LIGHT, ALL_RES))
    if res:
        out["ele_res"] = res
    return out


class Model:
    def __init__(self, rows):
        now = time.time()
        stats = [stats_of(r) for r in rows]
        n = len(rows)
        count = {}
        for s in stats:
            for k in s:
                count[k] = count.get(k, 0) + 1
        self.keys = sorted(k for k, c in count.items() if c >= max(3, 0.02 * n))
        self.scale = {k: pct([s[k] for s in stats if k in s], 0.95) or 1.0 for k in self.keys}
        self.props = [p for p in PROPS if sum(1 for r in rows if r["props"].get(p)) >= 0.1 * n]
        self.pscale = {p: pct([r["props"][p] for r in rows if r["props"].get(p)], 0.95) or 1.0 for p in self.props}
        bases = {}
        for r in rows:
            bases[r["base"]] = bases.get(r["base"], 0) + 1
        self.bases = sorted(b for b, c in bases.items() if c >= max(3, 0.04 * n))
        self.pairs = []
        self.y = [math.log(max(r["div"], 1e-4)) for r in rows]
        # how common each listing's price is: a seed samples 20 per price point although cheap items are far more
        # common, so without this an ordinary item gets the middle of the sample's prices (a 6 ex ring came out at
        # 50 ex). Sampled rows (weight != 1) are scaled to average 1; a price check's own listings stay at 1.
        sampled = [r.get("weight") or 1.0 for r in rows if (r.get("weight") or 1.0) != 1.0]
        scale = sum(sampled) / len(sampled) if sampled else 1.0
        self.w = [0.5 ** (age_days(r["indexed"], now) / HALF_LIFE_DAYS) *
                  ((r.get("weight") or 1.0) / scale if (r.get("weight") or 1.0) != 1.0 else 1.0) for r in rows]
        self.rows = rows
        self.mean = None
        x1 = self.centre([self.vector(r, s) for r, s in zip(rows, stats)])
        beta = ridge(x1, self.y, self.w, RIDGE)
        # synergy: products of the mods that matter most (by coefficient x how often they're there)
        lead = sorted(range(len(self.keys)), key=lambda j: -abs(beta[1 + j]) * count[self.keys[j]])[:PAIRS]
        self.pairs = [(self.keys[a], self.keys[b]) for i, a in enumerate(lead) for b in lead[i + 1:]]
        self.mean = None
        self.x = [self.vector(r, s) for r, s in zip(rows, stats)]
        self.beta = ridge(self.centre(self.x), self.y, self.w, RIDGE)
        width = 1 + len(self.keys) + len(self.props)
        self.dist_w = [abs(b) for b in self.beta[1:width]] or [1.0]   # neighbours: by the mods and numbers only
        self.n = n
        self.error, self.mode = None, "blend"
        self.offset = 0.0                             # set by calibration (the player's own checks)
        self.natural = []                             # the player's own listings kept out to calibrate with
        self.seeded, self.league = False, None        # learnt from a seed (so it needs a shift), for which league

    def vector(self, row, stats=None):
        s = stats if stats is not None else stats_of(row)
        v = [1.0] + [min(s.get(k, 0.0) / self.scale[k], 1.5) for k in self.keys]
        v += [min((row["props"].get(p) or 0.0) / self.pscale[p], 1.5) for p in self.props]
        v += [min(max((row["ilvl"] - 60) / 22, 0.0), 1.2), float(row["corrupted"]), float(row["fractured"]),
              len([m for m in row["mods"] if m[2] in ("explicit", "fractured", "desecrated", "crafted")]) / 6]
        v += [1.0 if row["base"] == b else 0.0 for b in self.bases]
        if self.pairs:
            scaled = {k: min(s.get(k, 0.0) / self.scale[k], 1.5) for k in self.keys}
            v += [scaled[a] * scaled[b] for a, b in self.pairs]
        return v

    def centre(self, xs):
        """Features minus their (weighted) training average, the first time from these rows: a feature that never
        changes in the training listings (every one item level 80, say) then carries no weight, instead of taking
        part of the baseline price and marking down an item that differs in it."""
        if self.mean is None:
            total = sum(self.w)
            self.mean = [0.0] + [sum(w * x[j] for w, x in zip(self.w, xs)) / total for j in range(1, len(xs[0]))]
        return [[x[0]] + [v - m for v, m in zip(x[1:], self.mean[1:])] for x in xs]

    def predict_log(self, row, skip=None):
        """(blended log price, ridge, neighbours); skip = a training row's index (cross-validation)."""
        x = self.vector(row)
        lin = sum(a * b for a, b in zip(self.centre([x])[0], self.beta))
        near = sorted((sum(w * (x[1 + j] - o[1 + j]) ** 2 for j, w in enumerate(self.dist_w)), i)
                      for i, o in enumerate(self.x) if i != skip)[:K]
        logs = sorted((self.y[i], self.w[i]) for _, i in near)
        cut = int(len(logs) * TRIM)
        kept = logs[cut:len(logs) - cut] or logs
        knn = sum(y * w for y, w in kept) / (sum(w for _, w in kept) or 1.0)
        pick = {"ridge": lin, "knn": knn}.get(self.mode, (lin + knn) / 2)
        return pick, lin, knn

    def validate(self, folds=5):
        """Typical error as a factor (1.6 = off by 60% either way, median), from k-fold cross-validation: retrain
        without each fold and price it. Then use whichever of ridge, neighbours or their blend did best (on 1,140 real
        listings on 2026-12-17 ridge won in most classes)."""
        errs = {"blend": [], "ridge": [], "knn": []}
        for f in range(folds):
            test = [i for i in range(self.n) if i % folds == f]
            train = [self.rows[i] for i in range(self.n) if i % folds != f]
            if len(train) < MIN_ROWS // 2:
                return None
            m = Model(train)
            for i in test:
                b, lin, knn = m.predict_log(self.rows[i])
                for name, p in (("blend", b), ("ridge", lin), ("knn", knn)):
                    errs[name].append((abs(p - self.y[i]), self.w[i]))
        # weighted like the market: an error on a common cheap item counts for more than on a rare dear one
        self.error = {k: math.exp(wpct(v, 0.5)) for k, v in errs.items() if v}
        self.mode = min(self.error, key=self.error.get)
        e = errs[self.mode]
        self.within2 = sum(w for x, w in e if x <= math.log(2)) / (sum(w for _, w in e) or 1.0)
        return self.error


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def wpct(pairs, q):
    """Weighted percentile of [(value, weight)]."""
    s = sorted(pairs)
    total, run = sum(w for _, w in s), 0.0
    for v, w in s:
        run += w
        if run >= q * total:
            return v
    return s[-1][0]


def ridge(x, y, w, lam):
    """Weighted ridge regression (the bias isn't penalised): solve (X'WX + lam I) b = X'Wy."""
    p = len(x[0])
    a = [[0.0] * p for _ in range(p)]
    rhs = [0.0] * p
    for xi, yi, wi in zip(x, y, w):
        nz = [(j, v) for j, v in enumerate(xi) if v]
        for j, vj in nz:
            rhs[j] += wi * vj * yi
            row = a[j]
            for k, vk in nz:
                row[k] += wi * vj * vk
    for j in range(1, p):
        a[j][j] += lam
    return solve(a, rhs)


def solve(a, b):
    """Gaussian elimination with partial pivoting (a is changed)."""
    n = len(b)
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[piv][c]) < 1e-12:
            continue
        a[c], a[piv], b[c], b[piv] = a[piv], a[c], b[piv], b[c]
        for r in range(c + 1, n):
            f = a[r][c] / a[c][c]
            if f:
                row, top = a[r], a[c]
                for k in range(c, n):
                    row[k] -= f * top[k]
                b[r] -= f * b[c]
    out = [0.0] * n
    for r in range(n - 1, -1, -1):
        if abs(a[r][r]) < 1e-12:
            continue
        out[r] = (b[r] - sum(a[r][k] * out[k] for k in range(r + 1, n))) / a[r][r]
    return out


def model_for(league, cls, max_age=7200):
    """The trained model for a class: retrained when the database has grown by a tenth or the model is older than
    max_age (warm() retrains every hour in the background, so a price check normally finds a fresh one)."""
    key = (league, market.class_key(cls))
    rows = [r for r in market.rows(league, cls) if r["div"]]
    with _lock:
        have = _models.get(key)
        if have and len(rows) < have[1] * 1.1 and time.time() - have[0] < max_age:
            return have[2]
    divs = [r["div"] for r in rows]
    if len(rows) < MIN_ROWS or pct(divs, 0.9) < 10 * pct(divs, 0.1):
        return None           # too few, or all at one price level: it would call every item cheap (or dear)
    sampled = [r for r in rows if (r.get("weight") or 1.0) != 1.0]
    if len(sampled) >= MIN_ROWS:      # a seed: learn from it, keep the player's own listings apart to correct it
        m = Model(sampled)
        m.seeded, m.natural = True, [r for r in rows if (r.get("weight") or 1.0) == 1.0]
    else:                             # only the player's own listings: a natural sample, nothing to correct
        m = Model(rows)
    m.league = league
    if have and have[1] == len(rows):     # the same listings, just older: the same method and error as last time
        m.error, m.mode, m.within2 = have[2].error, have[2].mode, have[2].within2
    else:                                 # cross-validation is 5/6 of the work: only when the data changed
        m.validate()
    calibrate_one(m, _calib.get(league, {}).get("offset", 0.0))
    with _lock:
        _models[key] = (time.time(), len(rows), m)
    return m


def warm(league):
    """Train every class's model now (about a second each), so a price check doesn't wait for it, then calibrate
    the ones in use against the player's own checks. Run off the window's thread: at start, hourly and on a league
    change."""
    db = market.connect()
    try:
        classes = [c for (c,) in db.execute("SELECT DISTINCT cls FROM listing WHERE league=?", (league,))]
    finally:
        db.close()
    for cls in classes:
        model_for(league, cls, max_age=0)
        time.sleep(0.5)       # a breather between classes: the game shouldn't feel a burst of work
    with _lock:               # the cached ones: a price check may have stored its own meanwhile
        models = [v[2] for k, v in _models.items() if k[0] == league]
    calibrate(league, models)


# ------------------------------------------------------------------ calibration to what the app actually shows
# A seed samples prices evenly; the player's own checks are a natural sample of what the app shows, the cheapest
# listing like an item. Measured on 2026-12-17 (90 such listings): the seed-only model was x4 too high on them, since
# most items sit at the 1 ex floor and the trade site can't count past 10,000; shifting each class's estimates by
# the typical gap cut the error from x4.6 to x2.5 (each listing judged by a shift fitted without it, which is
# also how the '±×' shown is measured). Each class's shift is its own, pulled toward
# all classes' while it has few of the player's listings. Models learnt from the player's own listings alone need no
# shift.
CALIB_PULL = 10           # the all-class shift counts as this many listings against a class's own
_calib = {}               # league -> {"offset": all-class shift, "error": typical error left, "n": listings}


def residuals(m):
    """log(asked) - log(estimated) for the player's own listings kept out of a seed-trained model (weight exactly 1:
    a seed's rows never are), so the shift and the error it leaves are measured on listings the model never saw."""
    return [math.log(r["div"]) - m.predict_log(r)[0] for r in m.natural]


def shift(ds, everyone):
    """A class's shift: the median of its gaps, pulled toward the all-class one while it has few."""
    own = ds[len(ds) // 2] if ds else everyone
    return (len(ds) * own + CALIB_PULL * everyone) / (len(ds) + CALIB_PULL)


def calibrate_one(m, everyone):
    """Set a seed-trained model's shift; returns its gaps (none for a model that needs no shift)."""
    if not m.seeded:
        m.offset = 0.0
        return []
    ds = sorted(residuals(m))
    m.offset = shift(ds, everyone)
    return ds


def calibrate(league, models):
    """The all-class shift from every seed-trained model's natural listings, then each model's own, and the typical
    error left over, each listing judged by a shift fitted without it (shown as '±×' once 20 or more tell it)."""
    every = sorted(d for m in models if m.seeded for d in residuals(m))
    everyone = every[len(every) // 2] if every else 0.0
    left = []
    for m in models:
        ds = calibrate_one(m, everyone)
        left += [abs(d - shift(ds[:i] + ds[i + 1:], everyone)) for i, d in enumerate(ds)]
    left.sort()
    _calib[league] = {"offset": everyone, "n": len(left),
                      "error": math.exp(left[len(left) // 2]) if len(left) >= 20 else None}


def shown_error(m):
    """The typical error to show with an estimate: for a seed-trained model, measured on the player's own checks
    when there are enough; else the model's cross-validation."""
    measured = _calib.get(m.league, {}).get("error") if m.seeded else None
    return measured or (m.error or {}).get(m.mode)


# ------------------------------------------------------------------ the player's item, in the database's terms
def item_row(item, stat_for, quality_factor):
    """A copied item (items.parse_item) as a database row: stat_for(mod) -> (stat id, value) or None, as the trade
    search uses it; quality_factor(key) turns a shown number into the site's 20%-quality one."""
    mods = []
    for m in item["mods"]:
        hit = stat_for(m)
        if hit and hit[1] is not None:
            mods.append([hit[0].split(".")[-1], hit[1], m["kind"], "", m["text"]])
    props = {k: v * quality_factor(k) for k, v in item["props"].items() if k in PROPS}
    return {"mods": mods, "props": props, "ilvl": item["ilvl"], "corrupted": int(item["corrupted"]),
            "fractured": int(item["fractured"]), "base": item["base"]}


def estimate(model, row, divine):
    """(price in Exalted Orbs, low, high) from a trained model; low/high = the model's typical error either way."""
    log_div = model.predict_log(row)[0] + model.offset
    ex = math.exp(log_div) * divine
    f = shown_error(model) or 2.0
    return ex, ex / f, ex * f
