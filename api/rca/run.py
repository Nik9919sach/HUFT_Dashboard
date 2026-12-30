"""Runs one case: scope, expected, what moved and where, as one result that can be saved
(plan section 5). The page and the Excel are drawn from this result, never from the live data."""
import datetime as dt
import math
from dataclasses import asdict

from . import drill, evidence, expected, explain, scope as scope_mod, tree

LIMITS = {"windows": scope_mod.WINDOWS, "min_share": drill.MIN_SHARE,
          "min_weight": drill.MIN_WEIGHT, "min_change": drill.MIN_CHANGE, "min_units": drill.MIN_UNITS,
          "mover_spreads": drill.MOVER_SPREADS}
RENAME = {"n0": "expected", "n1": "actual", "u0": "units_expected", "u1": "units_actual"}
KEEP = ("platform", "region", "city", "brand", "category", "product", "size", "day", "expected", "actual", "gap",
        "change_pct", "share_pct", "weight", "units_expected", "units_actual", "low", "high", "outside", "follow",
        "stands_out")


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


def _read(conn, scope, events, limits=expected.Limits()):
    wins = scope_mod.windows(scope, scope_mod.days_with_data(conn, scope), events)
    rows = expected.read_sales(conn, scope, wins)
    exp = expected.expected_sales(rows, wins, limits)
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


def _near(events, scope):
    """The marked events that touch the dates or any earlier period that could be compared with."""
    first = (dt.date.fromisoformat(scope.date_from) - dt.timedelta(days=scope_mod._step(scope) * scope_mod.MAX_BACK)).isoformat()
    return [{"from": a, "to": b, "name": name} for a, b, name in sorted(events) if a <= scope.date_to and b >= first]


def run(conn, scope, events=(), limits=expected.Limits()):
    """events: (from, to, name) of marked events. An earlier period with one is not compared with."""
    wins, rows, exp, table = _read(conn, scope, events, limits)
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
                 for box in tree.as_list(tree.net_sales_tree(rows, exp, table, limits))],
        "days": rows_of(days, "day"),
        "levels": [{"by": lv.by, "skipped": lv.skipped, "found": len(lv.followed), "share": _plain(lv.share),
                    "rows": rows_of(drill.level(table, lv.by), lv.by)} for lv in path.levels],
        "short_list": {"why": short.why, "gap": _plain(float(short.rows["gap"].sum())),
                       "rows": rows_of(short.rows, "variant")},
        "movers": {by: rows_of(df, by) for by, df in movers.items()},
        "why": _why(conn, scope, wins, table, short, movers),
        "events": _near(events, scope),
        "limits": LIMITS | asdict(limits),
        "test_data": _test_data(conn),
    }


def recheck(conn, scope, events, limits, was):
    """Is the scope back in its normal range? was: the expected part of the case's saved result."""
    wins = scope_mod.windows(scope, scope_mod.days_with_data(conn, scope), events)
    exp = expected.expected_sales(expected.read_sales(conn, scope, wins), wins, limits)
    gap = exp.actual - exp.expected
    if not exp.outside:
        result = "back in range"
    else:
        result = "still out" if not was["outside"] or gap * was["gap"] > 0 else "out the other way"
    return {"from": scope.date_from, "to": scope.date_to, "result": result, "expected": _plain(exp.expected), "actual": _plain(exp.actual),
            "gap": _plain(gap), "change_pct": _plain(100 * gap / exp.expected if exp.expected else None),
            "low": _plain(exp.low), "high": _plain(exp.high)}


def open_level(conn, scope, by, within, events=()):
    """One level inside a picked item, such as the variants of one city."""
    return {"by": by, "within": within, "rows": rows_of(drill.level(_read(conn, scope, events)[3], by, within), by)}
