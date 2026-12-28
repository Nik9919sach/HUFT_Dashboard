"""'What stands out' on Home and the headline cards on Trends: one set of rules for both pages.

Each rule looks at the picked filter (dates, platforms, cities or a region, brands, categories,
variants) and, where it fits, writes one short card with its numbers. Every number is taken from
the same answers the page's cards and tables use (api/metrics.py), so a card never disagrees with
them. Each card gets a score, the size of what it describes in rupees, and the page shows the
biggest ones (MAX_CARDS), with at most MAX_WATCH "watch" cards so problems never crowd out the rest.

The rule list Nikhil ticked on 23 Dec 2026 (all 22). His picks: one day is compared with the same
weekday a week before, a range with the same number of days right before it; up to 4 cards; the
Trends headlines use these rules too.
"""
import bisect
import datetime

import numpy as np

from . import fmt as f
from . import metrics as M

RULES = {
    # thresholds kept from the first version
    "discountGapPts": 5,        # platforms whose discounts differ by 5+ points
    "lowOsaPct": 80,            # weighted OSA below this
    "lowListingPct": 50,        # dark store listing below this
    "highContributionPct": 25,  # contribution to category above this looks off
    "lowFillRatePct": 85,       # GRN fill rate below this
    # thresholds for the rules added on 23 Dec 2026
    "steadyPct": 2,             # a change smaller than this (in %) is "held steady"
    "discountMovePts": 0.5,     # discount moved by at least this many points
    "osaMovePts": 2,            # weighted OSA moved by at least this many points
    "osaFarBelowPts": 10,       # a city or region this many points below all cities
    "growthGapPts": 3,          # grew this many points faster or slower than the rest
    "brandDiscountGapPts": 2,   # a brand's discount this many points above or below the others
    "dropPct": 10,              # a city or variant that fell by at least this much
    "dropShareOfTotalPct": 2,   # ... and lost at least this share of the previous net sales
    "stockDropPts": 5,          # OSA fell by at least this many points with the sales drop
    "variantShareOfChange": 30,  # one variant brought at least this share of the change
    "streakPeriods": 3,         # rose or fell this many weeks or months in a row
}
MAX_CARDS = 4
MAX_WATCH = 2
MAX_STANDING = 1
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
# Tiers order the cards before the score: what the filter picked, then what changed, then context.
FOCUS, CHANGE, CONTEXT = 1, 2, 3


# ---------------------------------------------------------------- small helpers
def _d(iso):
    return datetime.date.fromisoformat(iso)


def day_name(iso):
    d = _d(iso)
    return f"{DAYS[d.weekday()]} {d.day} {M.MONTHS[d.month - 1]}"


def previous_range(date_from, date_to):
    """One day: the same weekday a week before. A range: the same number of days right before it."""
    a, b = _d(date_from), _d(date_to)
    if a == b:
        p = (a - datetime.timedelta(days=7)).isoformat()
        return p, p
    n = (b - a).days + 1
    return (a - datetime.timedelta(days=n)).isoformat(), (a - datetime.timedelta(days=1)).isoformat()


def period_words(date_from, date_to):
    """How a card names what the picked dates are compared with."""
    if date_from == date_to:
        return "the same day a week before (" + day_name(previous_range(date_from, date_to)[0]) + ")"
    return f"the previous {(_d(date_to) - _d(date_from)).days + 1} days"


def _chg(now, prev):
    """Change in % (None when there is nothing to compare)."""
    if now is None or prev is None or not prev:
        return None
    return 100 * (now / prev - 1)


def _pts(v):
    n = f.one(abs(v))
    return n + (" point" if n == "1.0" else " points")


def _upct(v):
    return f.pct(abs(v))


def _moved(v, up="grew ", down="fell "):
    return (up if v >= 0 else down) + _upct(v)


def _cap(s):
    return s[0].upper() + s[1:]


def _card(rule, tone, icon, tier, score, title, text, action=None):
    return {"rule": rule, "tone": tone, "icon": icon, "title": title, "text": text, "action": action,
            "_tier": tier, "_score": abs(score or 0)}


@M.per_version
def _first_sales_date(conn):
    row = conn.execute("SELECT MIN(date) FROM rollup_sales_day").fetchone()
    return row[0] if row else None


@M.per_version
def _sales_dates(conn):
    return [r[0] for r in conn.execute("SELECT DISTINCT date FROM rollup_sales_day ORDER BY date")]


@M.per_version
def _variant_names(conn):
    return {v: (n or v) for v, n in conn.execute("SELECT variant, variant_name FROM dim_product")}


@M.per_version
def _cities_by_region(conn):
    out = {}
    for c, r in M.regions_of_cities(conn, M.all_cities(conn)).items():
        out.setdefault(r, set()).add(c)
    return {r: frozenset(cs) for r, cs in out.items()}


def _product_days(conn):
    """Net sales per day x platform x variant, whole, in memory: one read per data load (warmed with
    the day rollups), so the variant rules cost a few milliseconds on any date range."""
    def build():
        got = M.held_file(conn, "product_day")
        if got is not None:
            return got
        rows = conn.execute("SELECT date, platform, product, TOTAL(net_sales) FROM fact_sales "
                            "GROUP BY date, platform, product ORDER BY date, platform, product").fetchall()
        out = {"dv": sorted({r[0] for r in rows}), "pv": sorted({r[1] for r in rows}), "vv": sorted({r[2] for r in rows})}
        code = {k: {x: i for i, x in enumerate(out[k])} for k in ("dv", "pv", "vv")}
        out["d"] = np.array([code["dv"][r[0]] for r in rows], dtype=np.int32)
        out["p"] = np.array([code["pv"][r[1]] for r in rows], dtype=np.int32)
        out["v"] = np.array([code["vv"][r[2]] for r in rows], dtype=np.int32)
        out["net"] = np.array([r[3] for r in rows], dtype=np.float64)
        out["code"] = code
        return out
    return M._single_flight(M._FULL, M.FULL_HELD, ("full", M._data_version(conn), "product_day"), build)


M.WARMERS.append(_product_days)


@M.per_version
def _variant_net(conn, filt):
    """Net sales per variant for the filter (the same fact rows the cards add up)."""
    filt = M.normalise(conn, filt)
    if filt.cities is not None:
        parts, params = M._where(filt, "s", products=True)
        return {p: n for p, n in conn.execute(
            f"SELECT s.product, TOTAL(s.net_sales) FROM fact_sales s WHERE {' AND '.join(parts)} GROUP BY s.product",
            params)}
    t = _product_days(conn)
    lo, hi = bisect.bisect_left(t["dv"], filt.date_from), bisect.bisect_right(t["dv"], filt.date_to)
    a, b = np.searchsorted(t["d"], lo, "left"), np.searchsorted(t["d"], hi, "left")
    keep = np.ones(b - a, dtype=bool)
    for col, vals in (("p", filt.platforms), ("v", filt.products)):
        if vals is not None:
            codes = [t["code"][col + "v"][x] for x in vals if x in t["code"][col + "v"]]
            keep &= np.isin(t[col][a:b], np.array(codes, dtype=np.int32))
    v, net = t["v"][a:b][keep], t["net"][a:b][keep]
    sums = np.bincount(v, weights=net, minlength=len(t["vv"]))
    present = np.unique(v)
    return {t["vv"][i]: float(sums[i]) for i in present.tolist()}


@M.per_version
def _day_net(conn, filt):
    """Net sales per day for the filter, from the same cube as the cards."""
    filt = M.normalise(conn, filt)
    totals = M.group_totals(M.cube(conn, filt), filt, M.GroupBy("date", lambda d: d))
    return {d: t["net_sales"] for d, t in totals.items() if t["units"] > 0}


# ---------------------------------------------------------------- what the filter picked
def _location(conn, filt):
    """None, or (kind, name, action): one city, one whole region, or a group of cities."""
    if filt.cities is None:
        return None
    picked = frozenset(filt.cities)
    if len(picked) == 1:
        c = next(iter(picked))
        return ("city", c, {"type": "city", "value": c})
    for r, cs in _cities_by_region(conn).items():
        if picked == cs:
            return ("region", r, {"type": "region", "value": r})
    if picked >= frozenset(M.all_cities(conn)):
        return None
    return ("cities", f"the {len(picked)} picked cities", None)


def _whole_pick(conn, filt):
    """True when the picked variants are every variant of the picked brands and categories on the
    picked platforms (the page sends only the variants on the platforms it shows)."""
    if filt.products is None:
        return True
    parts, params = [], []
    M._in("brand", filt.brands, parts, params)
    M._in("category", filt.categories, parts, params)
    if not parts:
        return False
    M._in("platform", filt.platforms, parts, params)
    whole = {r[0] for r in conn.execute(f"SELECT variant FROM dim_product WHERE {' AND '.join(parts)}", params)}
    return set(filt.products) == whole


def _names(vals, word):
    vals = list(vals)
    return vals[0] if len(vals) == 1 else f"the {len(vals)} picked {word}"


# ---------------------------------------------------------------- the numbers of one filter
class _View:
    """The numbers of one filter, now and before, worked out once and shared by the rules."""

    def __init__(self, conn, filt, compare):
        self.conn, self.f = conn, filt
        self.plats = M.ordered_platforms(conn, filt)
        self.now = M.top_line(conn, filt)
        self.per = M.top_lines_by_platform(conn, filt, self.plats)
        p_from, p_to = previous_range(filt.date_from, filt.date_to)
        first = _first_sales_date(conn)
        self.pf = M.with_(filt, date_from=p_from, date_to=p_to)
        self.prev = self.prev_per = None
        if compare and first is not None and p_from >= first:
            prev = M.top_line(conn, self.pf)
            if prev["units_sold"] > 0:
                self.prev = prev
                self.prev_per = M.top_lines_by_platform(conn, self.pf, self.plats)
        self.words = period_words(filt.date_from, filt.date_to)

    @property
    def compare(self):
        return self.prev is not None

    def sold(self):
        return self.now["units_sold"] > 0


# ---------------------------------------------------------------- the rules
def _net_change(v, out):
    """1. Net sales rose 8.2% to Rs X against the previous 7 days. 2. What drove it."""
    if not v.compare:
        return
    now, prev = v.now, v.prev
    c = _chg(now["net_sales"], prev["net_sales"])
    if c is None:
        return
    delta = now["net_sales"] - prev["net_sales"]
    if abs(c) < RULES["steadyPct"]:
        out.append(_card(1, "info", "crown", CHANGE, abs(delta), "Net sales held steady",
                         "Net sales were " + f.money(now["net_sales"]) + ", within " + str(RULES["steadyPct"])
                         + "% of " + v.words + "."))
        return
    word = "rose" if c > 0 else "fell"
    out.append(_card(1, "info", "crown", CHANGE, abs(delta), "Net sales " + word + " " + _upct(c),
                     "Net sales " + word + " " + _upct(c) + " to " + f.money(now["net_sales"]) + " against "
                     + v.words + ", when they were " + f.money(prev["net_sales"]) + "."))
    # 2. Net sales = cities x units per city x price per unit. Name the part that moved most.
    parts = []
    for key, up, down, show in (("cities_where_sold", "more cities buying", "fewer cities buying", f.whole),
                                ("atq", "bigger orders per city", "smaller orders per city", f.one),
                                ("asp", "a higher price per unit", "a lower price per unit", f.money)):
        a, b = now.get(key), prev.get(key)
        if a and b:
            parts.append((abs(a / b - 1), key, up if a > b else down, show(b), show(a), a > b))
    if not parts:
        return
    parts.sort(key=lambda x: -x[0])
    _, key, what, before, after, up = parts[0]
    if up != (c > 0):
        return  # the part that moved most went the other way: no single driver to name
    label = {"cities_where_sold": "Cities where sold", "atq": "Units per city", "asp": "Price per unit"}[key]
    out.append(_card(2, "info", "pin" if key == "cities_where_sold" else "pie", CHANGE, abs(delta) * 0.9,
                     "Most of the " + ("rise" if c > 0 else "fall") + " came from " + what,
                     label + " went from " + before + " to " + after + ". The other two parts moved less."))


def _best_worst_day(v, out):
    """3. Best and worst day in a range."""
    if v.f.date_from == v.f.date_to:
        return
    days = _day_net(v.conn, v.f)
    if len(days) < 3:
        return
    best = max(days, key=lambda d: (days[d], d))
    worst = min(days, key=lambda d: (days[d], d))
    out.append(_card(3, "info", "crown", CONTEXT, days[best] - days[worst], "Best day was " + day_name(best),
                     "Best day was " + day_name(best) + " at " + f.money(days[best]) + ", and the worst was "
                     + day_name(worst) + " at " + f.money(days[worst]) + "."))


def _discount_move(v, out):
    """4. Discount went up 1.4 points to 21.3%, and Zepto moved it the most."""
    if not v.compare:
        return
    a, b = v.now["discount_pct"], v.prev["discount_pct"]
    if a is None or b is None or abs(a - b) < RULES["discountMovePts"]:
        return
    moves = [(p, v.per[p]["discount_pct"] - v.prev_per[p]["discount_pct"]) for p in v.plats
             if v.per[p]["discount_pct"] is not None and v.prev_per[p]["discount_pct"] is not None]
    same_way = [m for m in moves if (m[1] > 0) == (a > b)]
    most = max(same_way, key=lambda m: abs(m[1])) if len(moves) > 1 and same_way else None
    text = "Discount went " + ("up " if a > b else "down ") + _pts(a - b) + " to " + f.pct(a) + " against " + v.words
    text += (", and " + most[0] + " moved it the most (" + ("up " if most[1] > 0 else "down ") + _pts(most[1]) + ")."
             if most else ".")
    out.append(_card(4, "info", "percent", CHANGE, abs(a - b) / 100 * (v.now["gmv_mrp"] or 0),
                     "Discount went " + ("up" if a > b else "down"), text,
                     {"type": "platform", "value": most[0]} if most else None))


def _osa_move(v, out):
    """5. Weighted OSA slipped 3 points on Blinkit to 78%."""
    if not v.compare:
        return
    moves = []
    for p in v.plats:
        a, b = v.per[p]["weighted_osa_pct"], v.prev_per[p]["weighted_osa_pct"]
        if a is not None and b is not None and abs(a - b) >= RULES["osaMovePts"] and v.per[p]["units_sold"] > 0:
            moves.append((abs(a - b) / 100 * v.per[p]["net_sales"], p, a, b))
    if not moves:
        return
    score, p, a, b = max(moves)
    fell = a < b
    out.append(_card(5, "watch" if fell else "info", "shelf", CHANGE, score,
                     "Stock " + ("slipped" if fell else "improved") + " on " + p,
                     "Weighted OSA " + ("slipped " if fell else "rose ") + _pts(a - b) + " on " + p + " to " + f.pct(a)
                     + " against " + v.words + ".", {"type": "platform", "value": p}))


def _platforms(v, out):
    """6. Lead platform. 7. Discounts differ. 8. Fastest growing. 9. One platform's share."""
    plats = [(p, v.per[p]) for p in v.plats if v.per[p]["units_sold"] > 0]
    if len(plats) > 1:
        lead, lm = max(plats, key=lambda x: x[1]["net_sales"])
        total = sum(m["net_sales"] for _, m in plats)
        out.append(_card(6, "info", "crown", CONTEXT, lm["net_sales"] * 0.1, lead + " leads net sales",
                         lead + " brings " + f.pct(100 * lm["net_sales"] / total if total else None) + " of net sales ("
                         + f.money(lm["net_sales"]) + ") in the picked filters.", {"type": "platform", "value": lead}))
        with_d = [x for x in plats if x[1]["discount_pct"] is not None]
        if len(with_d) > 1:
            hi = max(with_d, key=lambda x: x[1]["discount_pct"])
            lo = min(with_d, key=lambda x: x[1]["discount_pct"])
            gap = hi[1]["discount_pct"] - lo[1]["discount_pct"]
            if gap >= RULES["discountGapPts"]:
                out.append(_card(7, "info", "percent", CONTEXT, gap / 100 * hi[1]["gmv_mrp"], "Discounts differ a lot",
                                 hi[0] + " gives " + f.pct(hi[1]["discount_pct"]) + " off MRP against "
                                 + f.pct(lo[1]["discount_pct"]) + " on " + lo[0]
                                 + ". Check whether the deeper discount is buying more units.",
                                 {"type": "platform", "value": hi[0]}))
        if v.compare:
            growth = [(p, _chg(m["net_sales"], v.prev_per[p]["net_sales"]), m["net_sales"] - v.prev_per[p]["net_sales"])
                      for p, m in plats]
            growth = [g for g in growth if g[1] is not None]
            if len(growth) > 1:
                fast = max(growth, key=lambda g: g[1])
                slow = min(growth, key=lambda g: g[1])
                if fast[1] - slow[1] >= RULES["growthGapPts"]:
                    out.append(_card(8, "info", "crown", CHANGE, abs(fast[2] - slow[2]) * 0.5,
                                     fast[0] + (" grew fastest" if fast[1] > 0 else " fell least"),
                                     fast[0] + " " + _moved(fast[1], "was up ", "was down ") + " while " + slow[0] + " "
                                     + _moved(slow[1], "was up ", "was down ") + ", against " + v.words + ".",
                                     {"type": "platform", "value": fast[0]}))
    elif len(plats) == 1:
        p, m = plats[0]
        every_p = M.all_platforms(v.conn)
        every = M.top_line(v.conn, M.with_(v.f, platforms=every_p))
        if every["net_sales"] and len(every_p) > 1:
            out.append(_card(9, "info", "pie", CONTEXT, m["net_sales"] * 0.1, p + "'s share of HUFT sales",
                             p + " is " + f.pct(100 * m["net_sales"] / every["net_sales"])
                             + " of HUFT net sales across all platforms in these locations."))


def _locations(v, out):
    """10. Top city. 11. The picked city or region. 12. OSA far below. 13. Biggest region."""
    conn, fl = v.conn, v.f
    loc = _location(conn, fl)
    cities = M.city_table(conn, fl)
    if len(cities) > 1 and (loc is None or loc[0] != "city"):
        top = cities[0]
        top5 = sum((c["share_of_net_sales_pct"] or 0) for c in cities[:5])
        where = " in " + loc[1] if loc and loc[0] == "region" else ""
        out.append(_card(10, "info", "pin", CONTEXT, top["net_sales"] * 0.1, top["city"] + " is the top city" + where,
                         top["city"] + " makes " + f.pct(top["share_of_net_sales_pct"]) + " of net sales"
                         + (", and the top 5 cities make " + f.pct(top5) + "." if len(cities) >= 5 else "."),
                         {"type": "city", "value": top["city"]}))
    national = M.with_(fl, cities=None)
    every = M.top_line(conn, national)
    if loc and every["net_sales"]:
        kind, name, action = loc
        subject = _cap(name)
        text = subject + " is " + f.pct(100 * v.now["net_sales"] / every["net_sales"]) + " of HUFT net sales"
        if kind == "city":
            table = M.city_table(conn, national)
            rank = next((i + 1 for i, r in enumerate(table) if r["city"] == name), None)
            if rank:
                text += " and ranks " + f.whole(rank) + " of " + f.whole(len(table)) + " cities"
        text += "."
        if v.compare:
            ev_prev = M.top_line(conn, M.with_(v.pf, cities=None))
            c_here, c_all = _chg(v.now["net_sales"], v.prev["net_sales"]), _chg(every["net_sales"], ev_prev["net_sales"])
            if c_here is not None and c_all is not None:
                text += (" It " + _moved(c_here) + " while all cities " + _moved(c_all) + ", against " + v.words + ".")
        out.append(_card(11, "info", "map" if kind == "region" else "pin", FOCUS, v.now["net_sales"],
                         subject + "'s share of HUFT sales", text, action))
    # 12. OSA far below all cities
    national_osa = every["weighted_osa_pct"]
    if national_osa is not None:
        if loc:
            here = v.now["weighted_osa_pct"]
            if here is not None and national_osa - here >= RULES["osaFarBelowPts"]:
                gap = national_osa - here
                out.append(_card(12, "watch", "shelf", FOCUS, gap / 100 * v.now["net_sales"], "Stock is low in " + loc[1],
                                 "OSA in " + loc[1] + " is " + f.pct(here) + ", " + _pts(gap) + " below the "
                                 + f.pct(national_osa) + " across all cities.", loc[2]))
        else:
            low = [c for c in cities[:10] if c["weighted_osa_pct"] is not None
                   and national_osa - c["weighted_osa_pct"] >= RULES["osaFarBelowPts"]]
            if low:
                c = max(low, key=lambda c: ((national_osa - c["weighted_osa_pct"]) * c["net_sales"], c["city"]))
                gap = national_osa - c["weighted_osa_pct"]
                out.append(_card(12, "watch", "shelf", CHANGE, gap / 100 * c["net_sales"], "Stock is low in " + c["city"],
                                 "OSA in " + c["city"] + " is " + f.pct(c["weighted_osa_pct"]) + ", " + _pts(gap)
                                 + " below the " + f.pct(national_osa) + " across all cities.",
                                 {"type": "city", "value": c["city"]}))
    regions = [r for r in M.region_totals(conn, fl) if r["net"] > 0]
    if len(regions) > 1:
        total = sum(r["net"] for r in regions)
        top = regions[0]
        out.append(_card(13, "info", "map", CONTEXT, top["net"] * 0.05, top["region"] + " is the biggest region",
                         top["region"] + " brings " + f.pct(100 * top["net"] / total) + " of net sales ("
                         + f.money(top["net"]) + ").", {"type": "region", "value": top["region"]}))


def _products(v, out):
    """14. Brand share and growth. 15. Brand discount. 16. Category share. 17. The variant behind the change."""
    conn, fl = v.conn, v.f
    whole = _whole_pick(conn, fl)
    if fl.brands is not None and fl.products is not None and whole:
        name = _names(fl.brands, "brands")
        rest = M.with_(fl, brands=None, products=None)          # every HUFT brand (in the picked categories)
        allb = M.top_line(conn, rest)
        if allb["net_sales"]:
            text = name + " is " + f.pct(100 * v.now["net_sales"] / allb["net_sales"]) + " of HUFT net sales"
            text += (" in " + _names(fl.categories, "categories") + ".") if fl.categories is not None else "."
            if v.compare:
                allb_prev = M.top_line(conn, M.with_(rest, date_from=v.pf.date_from, date_to=v.pf.date_to))
                c_here = _chg(v.now["net_sales"], v.prev["net_sales"])
                c_rest = _chg(allb["net_sales"] - v.now["net_sales"], allb_prev["net_sales"] - v.prev["net_sales"])
                if c_here is not None and c_rest is not None:
                    text += " It " + _moved(c_here) + " while the other HUFT brands " + _moved(c_rest) + ", against " \
                        + v.words + "."
            out.append(_card(14, "info", "pie", FOCUS, v.now["net_sales"], name + "'s share of HUFT sales", text))
            # 15. the brand's discount against the other brands, from their totals
            og, on, here = allb["gmv_mrp"] - v.now["gmv_mrp"], allb["net_sales"] - v.now["net_sales"], v.now["discount_pct"]
            if og > 0 and here is not None:
                other = 100 * (1 - on / og)
                gap = here - other
                if abs(gap) >= RULES["brandDiscountGapPts"]:
                    out.append(_card(15, "info", "percent", FOCUS, abs(gap) / 100 * v.now["gmv_mrp"],
                                     name + "'s discount is " + ("higher" if gap > 0 else "lower"),
                                     name + "'s discount is " + f.pct(here) + ", " + _pts(gap)
                                     + (" above" if gap > 0 else " below") + " the other HUFT brands at " + f.pct(other) + "."))
    if fl.categories is not None and fl.products is not None and whole and v.now["contribution_pct"]:
        who = "HUFT" if fl.brands is None else _names(fl.brands, "brands")
        cat = _names(fl.categories, "categories")
        share = v.now["contribution_pct"]
        text = who + " has " + f.pct(share) + " of " + cat + " sales on the picked platforms."
        if v.compare and v.prev["contribution_pct"]:
            size_now = v.now["net_sales"] * 100 / share
            size_prev = v.prev["net_sales"] * 100 / v.prev["contribution_pct"]
            c_here, c_cat = _chg(v.now["net_sales"], v.prev["net_sales"]), _chg(size_now, size_prev)
            if c_here is not None and c_cat is not None:
                after = "rose" if share > v.prev["contribution_pct"] else "slipped" if share < v.prev["contribution_pct"] else "held"
                text += " " + who + " " + _moved(c_here) + " and the category " + _moved(c_cat) + ", so " + who \
                    + "'s share " + after + "."
        out.append(_card(16, "info", "pie", FOCUS, v.now["net_sales"], who + "'s share of " + cat, text))
    # 17. One variant brought most of the change
    if v.compare:
        delta = v.now["net_sales"] - v.prev["net_sales"]
        c = _chg(v.now["net_sales"], v.prev["net_sales"])
        if c is not None and abs(c) >= RULES["steadyPct"]:
            a, b = _variant_net(conn, fl), _variant_net(conn, v.pf)
            moves = {p: a.get(p, 0.0) - b.get(p, 0.0) for p in set(a) | set(b)}
            same = [p for p in moves if (moves[p] > 0) == (delta > 0)]
            if same and len(moves) > 1:
                top = max(same, key=lambda p: (abs(moves[p]), p))
                if 100 * moves[top] / delta >= RULES["variantShareOfChange"]:
                    name = _variant_names(conn).get(top, top)
                    out.append(_card(17, "info", "store", CHANGE, abs(moves[top]) * 0.8, name + " drove the change",
                                     name + " brought " + f.money(abs(moves[top])) + " of the " + f.money(abs(delta))
                                     + (" rise" if delta > 0 else " fall") + " against " + v.words + "."))


def _problems(v, out):
    """18. Biggest drop by city or variant. 19. A stock drop with a sales drop. 20. Fill rate. 21. Old checks."""
    conn, fl = v.conn, v.f
    if v.compare:
        base = v.prev["net_sales"] or 0
        now_c = {c["city"]: c for c in M.city_table(conn, fl)}
        prev_c = {c["city"]: c for c in M.city_table(conn, v.pf)}
        if len(prev_c) > 1 and base:
            drops = []
            for city, p in prev_c.items():
                n = now_c.get(city)
                lost = p["net_sales"] - (n["net_sales"] if n else 0.0)
                if p["net_sales"] > 0 and 100 * lost / p["net_sales"] >= RULES["dropPct"] \
                        and 100 * lost / base >= RULES["dropShareOfTotalPct"]:
                    drops.append((lost, city, 100 * lost / p["net_sales"], n, p))
            # 19. OSA fell together with the sales drop. When that city is also the biggest drop,
            # this card says more, so the plain drop card for the same city is left out.
            stock = [x for x in drops if x[3] and x[3]["weighted_osa_pct"] is not None and x[4]["weighted_osa_pct"] is not None
                     and x[4]["weighted_osa_pct"] - x[3]["weighted_osa_pct"] >= RULES["stockDropPts"]]
            stock_city = max(stock, key=lambda x: (x[0], x[1]))[1] if stock else None
            plain = sorted([x for x in drops if x[1] != stock_city], key=lambda x: (x[0], x[1]), reverse=True)
            if plain:
                lost, city, pct, n, p = plain[0]
                after = stock_city if stock_city and max(drops, key=lambda x: (x[0], x[1]))[1] == stock_city else None
                out.append(_card(18, "watch", "alert", CHANGE, lost,
                                 city + " had the " + ("next " if after else "") + "biggest drop",
                                 city + " net sales fell " + f.pct(pct) + ", or " + f.money(lost) + ", against " + v.words
                                 + (". That's the biggest drop after " + after + "." if after
                                    else ". That's the biggest drop of any city."), {"type": "city", "value": city}))
            if stock:
                lost, city, pct, n, p = max(stock, key=lambda x: (x[0], x[1]))
                out.append(_card(19, "watch", "shelf", CHANGE, lost, "Stock may have cost sales in " + city,
                                 "In " + city + " OSA fell " + _pts(p["weighted_osa_pct"] - n["weighted_osa_pct"])
                                 + " to " + f.pct(n["weighted_osa_pct"]) + " and net sales fell " + f.pct(pct)
                                 + ", so running out of stock may have cost sales.", {"type": "city", "value": city}))
        a, b = _variant_net(conn, fl), _variant_net(conn, v.pf)
        if len(b) > 1 and base:
            drops = [(b[p] - a.get(p, 0.0), p) for p in b if b[p] > 0
                     and 100 * (b[p] - a.get(p, 0.0)) / b[p] >= RULES["dropPct"]
                     and 100 * (b[p] - a.get(p, 0.0)) / base >= RULES["dropShareOfTotalPct"]]
            if drops:
                lost, p = max(drops)
                name = _variant_names(conn).get(p, p)
                out.append(_card(18, "watch", "alert", CHANGE, lost * 0.9, name + " fell the most",
                                 name + " net sales fell " + f.pct(100 * lost / b[p]) + ", or " + f.money(lost)
                                 + ", against " + v.words + ". That's the biggest drop of any variant."))
    # 20. Fill rate below 85% (supply follows dates, platforms and cities, not products: same as the supply cards)
    sp = M.supply_platforms(conn)
    covered = [p for p in v.plats if p in sp]
    if covered:
        per = M.supply_by(conn, M.with_(fl, platforms=covered), "platform", covered)
        low = [(per[p]["grn_fill_rate_pct"], p) for p in covered if per[p]["units_ordered"] > 0
               and per[p]["grn_fill_rate_pct"] is not None and per[p]["grn_fill_rate_pct"] < RULES["lowFillRatePct"]]
        if low:
            _, p = min(low)
            m = per[p]
            out.append(_card(20, "watch", "truck", CONTEXT, (m["units_lost"] or 0) * (v.now["asp"] or 0),
                             p + " fill rate is " + f.pct(m["grn_fill_rate_pct"]),
                             "On closed POs, " + p + " received " + f.pct(m["grn_fill_rate_pct"]) + " of units ordered, and "
                             + f.whole(m["units_lost"]) + " units were lost.", {"type": "supply", "value": p}))
    # 21. The checks kept from the first version: low OSA, thin listing, a category share that looks off.
    plats = [(p, v.per[p]) for p in v.plats if v.per[p]["units_sold"] > 0]
    osa = [(m["weighted_osa_pct"], p) for p, m in plats if m["weighted_osa_pct"] is not None
           and m["weighted_osa_pct"] < RULES["lowOsaPct"]]
    if osa:
        w, p = min(osa)
        out.append(_card(21, "watch", "shelf", CONTEXT, (RULES["lowOsaPct"] - w) / 100 * v.per[p]["net_sales"],
                         "Shelf availability is low on " + p,
                         p + " is out of stock " + f.pct(100 - w) + " of the time (weighted OSA " + f.pct(w) + ", below "
                         + str(RULES["lowOsaPct"]) + "%). Lost shelf time means lost sales even where demand exists.",
                         {"type": "platform", "value": p}))
    lst = [(m["ds_listing_pct"], p) for p, m in plats if m["ds_listing_pct"] is not None
           and m["ds_listing_pct"] < RULES["lowListingPct"]]
    if lst:
        w, p = min(lst)
        out.append(_card(21, "watch", "store", CONTEXT, (RULES["lowListingPct"] - w) / 100 * v.per[p]["net_sales"],
                         "Thin listing on " + p, "HUFT is listed in " + f.pct(w) + " of " + p
                         + " dark stores on average. Wider listing is the first lever for reach.",
                         {"type": "platform", "value": p}))
    con = [(m["contribution_pct"], p) for p, m in plats if m["contribution_pct"] is not None
           and m["contribution_pct"] > RULES["highContributionPct"]]
    if con:
        w, p = max(con)
        out.append(_card(21, "watch", "alert", CONTEXT, 0, "Check " + p + " category size",
                         "HUFT's share of category sales on " + p + " is " + f.pct(w)
                         + ", far above the rest. Gobble Cube's category size may be under-counted there. "
                         "Confirm before sharing."))


def _trend_lines(v, out, grain):
    """22. Trends only, weekly or monthly view: a run of rises or falls, and the best period so far."""
    if grain not in ("week", "month"):
        return
    ps = M.periods(_sales_dates(v.conn), grain, v.f.date_from, v.f.date_to)
    series = M.sales_series(v.conn, v.f, ps, M.all_platforms(v.conn), grain)
    full = [(s["period"], s["top"]["net_sales"]) for s in series if not s["period"]["part"] and s["top"]]
    if len(full) < 2:
        return
    unit = grain + "s"

    def name(p):
        return MONTHS[int(p["key"][5:7]) - 1] if grain == "month" else "The " + p["label"].lower()

    up = full[-1][1] > full[-2][1]
    run, i = 0, len(full) - 1
    while i > 0 and full[i][1] != full[i - 1][1] and (full[i][1] > full[i - 1][1]) == up:
        run, i = run + 1, i - 1
    if run >= RULES["streakPeriods"]:
        word = "rose " if up else "fell "
        out.append(_card(22, "info" if up else "watch", "crown", CONTEXT, abs(full[-1][1] - full[-1 - run][1]),
                         "Net sales " + word + str(run) + " " + unit + " in a row",
                         "Net sales " + word + str(run) + " " + unit + " in a row, from " + f.money(full[-1 - run][1])
                         + " to " + f.money(full[-1][1]) + "."))
    if len(full) >= 3 and max(full, key=lambda x: x[1]) is full[-1]:
        best = full[-1]
        out.append(_card(22, "info", "crown", CONTEXT, best[1] - full[-2][1],
                         name(best[0]) + " was the best " + grain + " so far",
                         name(best[0]) + " brought " + f.money(best[1]) + " of net sales, the most of any full " + grain
                         + " in the picked dates."))


STANDING = (20, 21)   # checks that do not depend on the picked dates' change: at most MAX_STANDING of them


def _pick(cards):
    """At most MAX_WATCH watch cards (at most MAX_STANDING of them standing checks, so the same
    platform warning does not take a place on every filter), then the rest by tier and score,
    MAX_CARDS in all. Places left over go to the watch cards that did not fit."""
    key = lambda c: (c["_tier"], -c["_score"], c["rule"], c["title"])  # noqa: E731
    watch = sorted([c for c in cards if c["tone"] == "watch"], key=key)
    info = sorted([c for c in cards if c["tone"] != "watch"], key=key)
    chosen, standing = [], 0
    for c in watch:
        if len(chosen) < MAX_WATCH and (c["rule"] not in STANDING or standing < MAX_STANDING):
            chosen.append(c)
            standing += c["rule"] in STANDING
    for c in info + [c for c in watch if c not in chosen]:
        if len(chosen) >= MAX_CARDS:
            break
        chosen.append(c)
    chosen.sort(key=lambda c: (c["tone"] != "watch",) + key(c))
    return [{k: x for k, x in c.items() if not k.startswith("_")} for c in chosen]


def candidates(conn, filt, page="home", compare=True, grain="day"):
    """Every card the rules write for this filter, before the pick (the tests read these)."""
    if filt.nothing_picked:
        return []
    v = _View(conn, filt, compare)
    if not v.sold():
        return []
    out = []
    for rule in (_net_change, _best_worst_day, _discount_move, _osa_move, _platforms, _locations, _products, _problems):
        rule(v, out)
    if page == "trends":
        _trend_lines(v, out, grain)
    return out


def build(conn, filt, page="home", compare=True, grain="day"):
    return _pick(candidates(conn, filt, page, compare, grain))
