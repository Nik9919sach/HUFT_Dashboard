"""Runs one case: scope, expected, what moved and where, as one result that can be saved
(plan section 5). The page and the Excel are drawn from this result, never from the live data."""
import math

from . import drill, evidence, expected, explain, scope as scope_mod, tree

LIMITS = {"windows": scope_mod.WINDOWS, "spreads": expected.SPREADS, "sales_floor": expected.SALES_FLOOR,
          "price_floor": expected.PRICE_FLOOR, "discount_floor": expected.DISCOUNT_FLOOR, "min_share": drill.MIN_SHARE,
          "min_weight": drill.MIN_WEIGHT, "min_change": drill.MIN_CHANGE, "min_units": drill.MIN_UNITS,
          "mover_spreads": drill.MOVER_SPREADS}
RENAME = {"n0": "expected", "n1": "actual", "u0": "units_expected", "u1": "units_actual"}
KEEP = ("platform", "region", "city", "brand", "category", "product", "size", "day", "expected", "actual", "gap",
        "change_pct", "share_pct", "weight", "units_expected", "units_actual", "low", "high", "outside", "follow")


def _plain(v):
    """A value JSON can hold: numpy types become plain ones and NaN becomes null."""
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float):
        return round(v, 4) if math.isfinite(v) else None
    return v


def rows_of(df, by=None):
    out = []
    for r in df.rename(columns=RENAME).to_dict("records"):
        row = {k: _plain(r[k]) for k in KEEP if k in r}
        row["label"] = r["name"] if by == "variant" else r.get(by)
        out.append(row)
    return out


def headline(verdict, change_pct):
    if change_pct is None:
        return "Nothing was expected for these filters, so there is no % to show."
    if verdict == "normal" and abs(change_pct) < 0.05:
        return "Net sales are as expected."
    side = "under" if change_pct < 0 else "over"
    text = f"Net sales are {abs(change_pct):.1f}% {side} expected, " + (
        "within the normal range." if verdict == "normal" else "outside the normal range.")
    if verdict == "spread evenly":
        text += f" The {'fall' if change_pct < 0 else 'rise'} is spread evenly, no single place or product explains it."
    return text


def _read(conn, scope):
    wins = scope_mod.windows(scope, scope_mod.days_with_data(conn, scope))
    rows = expected.read_sales(conn, scope, wins)
    exp = expected.expected_sales(rows, wins)
    return wins, rows, exp, drill.table(rows, exp, drill.read_names(conn))


def _clean(v):
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    return [_clean(x) for x in v] if isinstance(v, list) else _plain(v)


def _why(conn, scope, wins, table, short, movers):
    """One reason per city and variant in the short list or behind an unusual fall."""
    picked = evidence.targets(table, short, movers)
    picked["change_pct"] = (100 * picked["gap"] / picked["n0"]).where(picked["n0"] > 0)
    named = rows_of(picked, "variant")
    return [row | _clean(explain.explain(evidence.facts(conn, scope, wins, r)))
            for row, r in zip(named, picked.to_dict("records"))]


def _test_data(conn):
    """What the data says about itself when it is test data (api/build_supply.py), or None."""
    row = conn.execute("SELECT value FROM meta WHERE key='test_data'").fetchone()
    return row[0] if row else None


def run(conn, scope):
    wins, rows, exp, table = _read(conn, scope)
    path = drill.path(table, exp)
    short = drill.short_list(table, path)
    movers = drill.hidden_movers(table)
    days = drill.days(drill.read_days(conn, scope, wins), exp, scope, wins)
    gap = exp.actual - exp.expected
    change = 100 * gap / exp.expected if exp.expected else None
    return {
        "headline": headline(path.verdict, change),
        "verdict": path.verdict,
        "expected": {"expected": _plain(exp.expected), "actual": _plain(exp.actual), "gap": _plain(gap),
                     "change_pct": _plain(change), "low": _plain(exp.low), "high": _plain(exp.high),
                     "outside": bool(exp.outside)},
        "windows": [{"from": w.date_from, "to": w.date_to} for w in wins],
        "tree": [{k: _plain(v) for k, v in box.items()}
                 for box in tree.as_list(tree.net_sales_tree(rows, exp, table))],
        "days": rows_of(days, "day"),
        "levels": [{"by": lv.by, "skipped": lv.skipped, "found": len(lv.followed), "share": _plain(lv.share),
                    "rows": rows_of(drill.level(table, lv.by), lv.by)} for lv in path.levels],
        "short_list": {"why": short.why, "gap": _plain(float(short.rows["gap"].sum())),
                       "rows": rows_of(short.rows, "variant")},
        "movers": {by: rows_of(df, by) for by, df in movers.items()},
        "why": _why(conn, scope, wins, table, short, movers),
        "limits": LIMITS,
        "test_data": _test_data(conn),
    }


def open_level(conn, scope, by, within):
    """One level inside a picked item, such as the variants of one city."""
    return {"by": by, "within": within, "rows": rows_of(drill.level(_read(conn, scope)[3], by, within), by)}
