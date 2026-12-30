"""What moved: the net sales tree (plan section 4.3).

Net sales = Cities with sales x Sales per city, sales per city = Units per city x ASP, and ASP moves
with MRP, discount and mix. Same formulas as the Trends page. The keys keep their old names (orders,
aov, atq), the labels say what they count (client review C1, 30 Dec 2026). The effects of the ends of
the tree (orders, atq, mrp, discount, mix) add up to the gap in net sales."""
from dataclasses import dataclass

from ..metrics import metrics_from_totals, ratio
from .expected import MIN_POINTS, SUMS, Limits, trend

BOXES = {   # key: (parent, label, unit, can start an alert)
    "net": (None, "Net sales", "INR", True),
    "orders": ("net", "Cities with sales", "Cities", True),
    "aov": ("net", "Sales per city", "₹ per city", False),
    "atq": ("aov", "Units per city", "Units per city", False),
    "asp": ("aov", "ASP", "₹ per unit", True),
    "mrp": ("asp", "MRP", "₹ per unit", True),
    "discount": ("asp", "Discount", "%", True),
    "mix": ("asp", "Product mix", None, False),
}


@dataclass(frozen=True)
class Box:
    key: str
    effect: float                   # on net sales, INR
    effect_pct: float | None        # the same as a % of expected net sales
    expected: float | None = None   # mix has no value of its own, only an effect
    actual: float | None = None
    low: float | None = None
    high: float | None = None

    @property
    def can_alert(self):
        return BOXES[self.key][3]

    @property
    def outside(self):
        if self.low is None or self.actual is None:
            return False
        return not self.low <= self.actual <= self.high


def _values(gmv, net, units, cities):
    m = metrics_from_totals({"gmv": gmv, "net_sales": net, "units": units, "cities_where_sold": cities,
                             "units_without_discount": 0, "category_size_sp": 0, "osa_x_units": 0, "osa_units": 0,
                             "listing_sum": 0, "listing_count": 0})
    return {"orders": cities, "aov": m["aov"], "atq": m["atq"], "asp": m["asp"],
            "mrp": ratio(gmv, units), "discount": m["discount_pct"]}


def _price_effects(p):
    """MRP and discount effects, worked out per platform, city and variant. A variant sold in only one
    of the two periods has no price to compare, so it counts in units and mix."""
    p = p[(p[["g0", "u0", "g1", "u1"]] > 0).all(axis=1)]
    m0, m1, r0, r1 = p.g0 / p.u0, p.g1 / p.u1, p.n0 / p.g0, p.n1 / p.g1
    return float((p.u1 * (m1 - m0) * r0).sum()), float((p.u1 * m1 * (r1 - r0)).sum())


def _range(key, expected, history, limits):
    """The normal range around the expected value, from how much the box moved in the earlier windows."""
    if expected is None:
        return None, None
    points = [(-back, v) for back, v in history if v is not None]
    spread = trend(points)[1] if len(points) >= MIN_POINTS else 0.0
    share = limits.price_floor if key in ("asp", "mrp") else limits.sales_floor
    half = max(limits.spreads * spread, limits.discount_floor if key == "discount" else share * expected)
    return max(expected - half, 0.0), expected + half


def _sums(rows, backs):
    return rows.groupby("back")[SUMS].sum().reindex([0, *backs], fill_value=0.0)


def seen_values(rows, backs):
    """{back: {box: value}} for the scope (back 0) and each earlier window."""
    sold, sums = rows[rows["units"] > 0].groupby("back")["city"].nunique(), _sums(rows, backs)
    return {b: _values(*(float(x) for x in sums.loc[b]), int(sold.get(b, 0))) for b in sums.index}


def net_sales_tree(rows, exp, pieces, limits=Limits()):
    """{key: Box} in the order of BOXES. rows: expected.read_sales, pieces: expected.pieces."""
    sums, seen = _sums(rows, exp.backs), seen_values(rows, exp.backs)
    c1, u1 = seen[0]["orders"], float(sums.loc[0, "units"])
    c0 = trend([(-b, seen[b]["orders"]) for b in exp.backs])[0]
    n0, u0 = exp.expected, float(pieces.u0.sum())
    expected = _values(float(pieces.g0.sum()), n0, u0, c0)

    gap = exp.actual - n0
    if not (c0 and u0):     # nothing was expected, so there is no quantity or price to compare
        effect = {"orders": gap, "atq": 0.0, "mrp": 0.0, "discount": 0.0, "mix": 0.0}
    else:
        q0, p0 = u0 / c0, n0 / u0
        mrp, discount = _price_effects(pieces)
        asp = exp.actual - u1 * p0
        effect = {"orders": (c1 - c0) * q0 * p0, "atq": (u1 - c1 * q0) * p0,
                  "mrp": mrp, "discount": discount, "mix": asp - mrp - discount}
    effect["asp"] = effect["mrp"] + effect["discount"] + effect["mix"]
    effect["aov"] = effect["atq"] + effect["asp"]
    effect["net"] = gap

    out = {}
    for key in BOXES:
        pct = ratio(effect[key], n0, 100)
        if key == "net":
            out[key] = Box(key, gap, pct, n0, exp.actual, exp.low, exp.high)
        elif key == "mix":
            out[key] = Box(key, effect[key], pct)
        else:
            low, high = _range(key, expected[key], [(b, seen[b][key]) for b in exp.backs], limits)
            out[key] = Box(key, effect[key], pct, expected[key], seen[0][key], low, high)
    return out


def as_list(tree):
    """What the page and the Excel get. Discount is always a percentage, so its effect in INR stays here."""
    out = []
    for key, box in tree.items():
        parent, label, unit, can_alert = BOXES[key]
        d = {"key": key, "parent": parent, "label": label, "unit": unit, "expected": box.expected, "actual": box.actual,
             "low": box.low, "high": box.high, "outside": box.outside, "can_alert": can_alert,
             "effect": box.effect, "effect_pct": box.effect_pct}
        if key == "discount":
            del d["effect"]
        out.append(d)
    return out
