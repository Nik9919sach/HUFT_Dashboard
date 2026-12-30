"""Where it happened (plan section 4.4).

Two branches run side by side, place (platform, region, city) and product (brand, category,
variant). The short list crosses them. Each level is judged across the whole scope, so a problem
in one city still shows when its region looks fine."""
import datetime as dt
from typing import NamedTuple

import numpy as np
import pandas as pd

from ..filters import build_where
from ..metrics import with_
from .expected import SALES_FLOOR, SPREADS, pieces

# An item is followed when all four hold. Tested on planted problems, see the plan.
MIN_SHARE = 20.0     # % of all the gaps in the same direction
MIN_WEIGHT = 1.5     # share of the gap over share of expected sales
MIN_CHANGE = 5.0     # % of its own expected sales
MIN_UNITS = 30       # fewer units than this is too little to judge

MOVER_SPREADS = 4    # a single city or variant swings a lot, and there are hundreds of them. On 8 normal
                     # weeks a plain range of 2 spreads marked about 60 cities a week, this marks 0 to 3
TYPICAL = 4          # how much the typical swing counts, against 2 for the item's own four windows
KEEP = 0.8           # the short list goes one level deeper only if that still covers this much of the gap
MIN_COVER = 0.5      # the crossed list must explain at least this much of the gap
TOP = 10             # rows in the short list and in each list of hidden movers

PLACE = ("platform", "region", "city")
PRODUCT = ("brand", "category", "variant")
KEYS = {**{k: [k] for k in ("platform", "region", "city", "brand", "category")},
        "variant": ["platform", "product", "name", "size"]}
MOVERS = ("city", "variant")
BELONGS = {"city": ["region"], "variant": ["brand", "category"]}      # the bigger group each one is in
OTHER = "Other"


class Names(NamedTuple):
    region: dict     # city: region
    product: dict    # product: (brand, category, name, size)


class Level(NamedTuple):
    by: str
    skipped: bool    # only one item, so there is nothing to compare
    followed: list
    share: float     # % of the gap that the followed items cover


class Path(NamedTuple):
    verdict: str     # "normal", "found" or "spread evenly"
    levels: tuple


class ShortList(NamedTuple):
    why: str         # "found", or "biggest" when nothing stands out, or "normal"
    rows: pd.DataFrame


def read_names(conn):
    return Names(dict(conn.execute("SELECT city, region FROM dim_city")),
                 {r[0]: tuple(r[1:]) for r in conn.execute(
                     "SELECT variant, brand, category, variant_name, size FROM dim_product")})


def table(rows, exp, names):
    """One row per platform, city and variant: pieces, their names, and net sales in each earlier
    window (columns are the steps back)."""
    keys = ["platform", "city", "product"]
    past = rows[rows["back"] > 0].pivot_table(index=keys, columns="back", values="net_sales", aggfunc="sum")
    t = pieces(rows, exp).merge(past.reindex(columns=list(exp.backs)).reset_index(), on=keys, how="left")
    t[list(exp.backs)] = t[list(exp.backs)].fillna(0.0)
    t["region"] = [names.region.get(c) or OTHER for c in t["city"]]
    for i, col in enumerate(("brand", "category", "name", "size")):
        t[col] = [(names.product.get(p) or (None,) * 4)[i] or (OTHER if i < 2 else p if i == 2 else "") for p in t["product"]]
    return t


def _spreads(history, backs):
    """expected.trend's spread for many items at once. history: one row per item, one column per window."""
    x = -np.array(backs, float)
    i, j = np.triu_indices(len(x), 1)
    slope = np.median((history[:, j] - history[:, i]) / (x[j] - x[i]), axis=1)[:, None]
    level = np.median(history - slope * x, axis=1)[:, None]
    return np.sqrt(((history - level - slope * x) ** 2).sum(axis=1) / (len(x) - 2))


def _ranges(out, backs, spreads=SPREADS, judged=None):
    """Adds the normal range. judged marks the items to learn the usual swing from. Four windows are too
    few to know how much one item swings, so its own swing is blended with what is typical for its size."""
    spread, n0 = _spreads(out[backs].to_numpy(float), backs), out["n0"].to_numpy(float)
    if judged is not None:
        known = np.asarray(judged) & (n0 > 0)
        if known.any():
            typical = np.median(spread[known] / np.sqrt(n0[known])) * np.sqrt(n0.clip(min=0))
            own = len(backs) - 2      # what the windows can tell about one item's swing
            spread = np.sqrt((own * spread ** 2 + TYPICAL * typical ** 2) / (own + TYPICAL))
    half = np.maximum(spreads * spread, SALES_FLOOR * n0)
    out["low"], out["high"] = (out["n0"] - half).clip(lower=0.0), out["n0"] + half
    out["outside"] = (out["n1"] < out["low"]) | (out["n1"] > out["high"])
    return out.drop(columns=backs)


def _backs(t):
    return [c for c in t.columns if not isinstance(c, str)]


def level(t, by, within=None):
    """One row per item, biggest fall first. within: {"region": "South"} looks only inside South."""
    if by not in KEYS:
        raise ValueError(f"unknown level: {by}")
    for col, value in (within or {}).items():
        t = t[t[col] == value]
    backs = _backs(t)
    groups = t.groupby(KEYS[by], sort=True)
    out = groups[["n0", "n1", "u0", "u1", *backs]].sum().reset_index()
    for col in BELONGS.get(by, ()):
        out[col] = groups[col].first().to_numpy()
    out["gap"] = out["n1"] - out["n0"]
    out["change_pct"] = (100 * out["gap"] / out["n0"]).where(out["n0"] > 0)    # blank for a new item
    same_way = np.where(out["gap"] < 0, -out["gap"].clip(upper=0).sum(), out["gap"].clip(lower=0).sum())
    out["share_pct"] = (100 * out["gap"].abs() / np.where(same_way > 0, same_way, 1)).clip(upper=100)
    size = 100 * out["n0"] / (out["n0"].sum() or 1)
    out["weight"] = (out["share_pct"] / size.where(size > 0)).where(out["n0"] > 0)
    new = out["n0"] <= 0      # nothing was expected, so its weight and own change cannot be worked out
    out["follow"] = ((out["share_pct"] >= MIN_SHARE) & (new | (out["weight"] >= MIN_WEIGHT))
                     & (new | (out["change_pct"].abs() >= MIN_CHANGE))
                     & (out[["u0", "u1"]].max(axis=1) >= MIN_UNITS))
    if by in MOVERS:
        out = _ranges(out, backs, MOVER_SPREADS, out[["u0", "u1"]].max(axis=1) >= MIN_UNITS)
    else:
        out = _ranges(out, backs)
    return out.sort_values("gap", kind="stable").reset_index(drop=True)


def _key(row, by):
    return (row["platform"], row["product"]) if by == "variant" else row[by]


def _same_way(df, gap):
    return df[df["gap"] < 0] if gap < 0 else df[df["gap"] > 0]


def path(t, exp):
    """The items that explain the gap at each level, only those that moved the same way as the total."""
    levels = []
    for by in PLACE + PRODUCT:
        lv = level(t, by)
        hit = _same_way(lv[lv["follow"]], exp.actual - exp.expected)
        if not exp.outside or len(lv) < 2:
            hit = hit.iloc[:0]
        hit = hit.sort_values("share_pct", ascending=False, kind="stable")
        levels.append(Level(by, len(lv) < 2, [_key(r, by) for r in hit.to_dict("records")], float(hit["share_pct"].sum())))
    found = any(lv.followed for lv in levels)
    return Path("normal" if not exp.outside else "found" if found else "spread evenly", tuple(levels))


def _narrowest(p, branch):
    """The deepest level that still covers most of what the best level on this branch covers."""
    hits = [lv for lv in p.levels if lv.by in branch and lv.followed]
    best = max((lv.share for lv in hits), default=0.0)
    return next((lv for lv in reversed(hits) if lv.share >= KEEP * best), None)


def _inside(rows, lv):
    """Which rows belong to the items followed at this level. All of them when none was."""
    if lv is None:
        return pd.Series(True, index=rows.index)
    if lv.by == "variant":
        return pd.Series([k in lv.followed for k in zip(rows["platform"], rows["product"])], index=rows.index)
    return rows[lv.by].isin(lv.followed)


def short_list(t, p):
    """The city and variant pairs to act on: the biggest pairs that moved the same way as the total, across
    every place and product (client review C2, 30 Dec 2026). A big pair just under the cutoff is no longer
    left out. Pairs in the places found crossed with the products found are marked stands_out."""
    rows = t.assign(gap=t["n1"] - t["n0"])
    if p.verdict == "normal":
        return ShortList("normal", rows.iloc[:0].assign(stands_out=False))
    total = rows["gap"].sum()
    place, product = (_inside(rows, _narrowest(p, branch)) for branch in (PLACE, PRODUCT))
    # Crossing a place with a product can leave only a sliver of the gap. Then the side that explains
    # more of it is used alone.
    both = place & product
    covers = {k: rows.loc[m, "gap"].sum() / total for k, m in (("both", both), ("place", place), ("product", product))
              if not m.all()}
    if covers and covers.get("both", 0) < MIN_COVER:
        both = {"both": both, "place": place, "product": product}[max(covers, key=covers.get)]
    rows = rows.assign(stands_out=both & (p.verdict == "found"))
    rows = _same_way(rows, total)
    rows = rows.reindex(rows["gap"].abs().sort_values(ascending=False, kind="stable").index)
    return ShortList("found" if p.verdict == "found" else "biggest", rows.head(TOP).reset_index(drop=True))


def hidden_movers(t):
    """Cities and variants outside their own normal range. Shown even when the total is normal."""
    out = {}
    for by in MOVERS:
        lv = level(t, by)
        lv = lv[lv["outside"] & (lv[["u0", "u1"]].max(axis=1) >= MIN_UNITS)]
        out[by] = lv.reindex(lv["gap"].abs().sort_values(ascending=False, kind="stable").index).head(TOP).reset_index(drop=True)
    return out


# ---------------------------------------------------------------- days
def _dates(a, b):
    a, b = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    return [(a + dt.timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def read_days(conn, scope, wins):
    """Net sales per window, day of the window and platform."""
    out = []
    for back, a, b in [(0, scope.date_from, scope.date_to), *wins]:
        where, params = build_where(with_(scope, date_from=a, date_to=b), by_date=True)
        at = {d: i for i, d in enumerate(_dates(a, b))}
        out += [(back, at[d], p, n) for d, p, n in conn.execute(
            f"SELECT date, platform, TOTAL(net_sales) FROM fact_sales WHERE {where} GROUP BY date, platform", params)]
    return pd.DataFrame(out, columns=["back", "at", "platform", "net_sales"])


def days(rows, exp, scope, wins):
    """Each day against the same weekday in the earlier windows. The days add up to the gap."""
    dates, backs = _dates(scope.date_from, scope.date_to), [w.back for w in wins]
    past = rows[rows["back"] > 0]
    lift = past["platform"].map({p: x.factors["net_sales"] for p, x in exp.platforms.items()}).astype(float)
    every = range(len(dates))
    out = pd.DataFrame({"day": dates})
    out["n0"] = (past["net_sales"] * lift / len(backs)).groupby(past["at"]).sum().reindex(every, fill_value=0.0)
    out["n1"] = rows[rows["back"] == 0].groupby("at")["net_sales"].sum().reindex(every, fill_value=0.0)
    for b in backs:
        out[b] = rows[rows["back"] == b].groupby("at")["net_sales"].sum().reindex(every, fill_value=0.0)
    out["gap"] = out["n1"] - out["n0"]
    out["change_pct"] = (100 * out["gap"] / out["n0"]).where(out["n0"] > 0)
    return _ranges(out, backs, judged=[True] * len(out))
