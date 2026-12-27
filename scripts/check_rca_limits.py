"""Do the RCA alert limits catch real changes without crying wolf? (plan step 10)

    python -m scripts.check_rca_limits --db D:/HUFT_data/huft.db --events ".../.answers/test_data_events.csv"

--db      a huft.db. It is only read.
--events  a CSV with event, kind, start and end. Rows of kind "sale" are the marked events: a week with one
          is not counted, and later weeks are not compared with it. Leave it out to see what happens without.
          Rows of kind "price", "range" and "stock out" are real changes, so an alert for one is not false.
--out     a folder for the tables as CSV files.

Every full week with sales on all platforms is checked for the total and each platform. A check fires when
net sales, Orders, ASP, MRP or discount is outside its normal range. The targets were set before the test:
catch at least 90% of 10% falls in sales, with at most 1 false alert in 8 weeks over the four checks.
"""
import argparse
import csv
import statistics
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import db as dbmod  # noqa: E402
from api.envelope import ApiError  # noqa: E402
from api.filters import Filter  # noqa: E402
from api.rca import expected as ex  # noqa: E402
from api.rca import scope as sc  # noqa: E402
from api.rca import tree  # noqa: E402

MIN_CAUGHT, MAX_FALSE = 90, 1      # % of 10% falls, and false alerts in 8 weeks
ALERT = [k for k, box in tree.BOXES.items() if box[3]]
CHANGES = {"sales": (-20, -10, -5, 5, 10, 20), "mrp": (-10, -5, 5, 10), "discount": (-5, -3, 3, 5)}
BOX = {"sales": "net", "mrp": "mrp", "discount": "discount"}      # the box that has to fire for each change


@dataclass(frozen=True)
class Rule:
    name: str
    kind: str = "trend"         # trend: the real code. flat: around the middle week. range: lowest to highest
    limits: ex.Limits = ex.Limits()


NOW = "Trend line, 5% (in use)"
RULES = [
    Rule("Lowest to highest", "range"),
    Rule("Flat, 5%", "flat"),
    Rule("Flat, 10%", "flat", ex.Limits(sales_floor=0.10)),
    Rule("Trend line, 3%", limits=ex.Limits(sales_floor=0.03)),
    Rule(NOW),
    Rule("Trend line, 6%", limits=ex.Limits(sales_floor=0.06)),
    Rule("Trend line, 7%", limits=ex.Limits(sales_floor=0.07)),
    Rule("Trend line, 8%", limits=ex.Limits(sales_floor=0.08)),
    Rule("Trend line, 10%", limits=ex.Limits(sales_floor=0.10)),
    Rule("Trend line, 5%, 1.5 spreads", limits=ex.Limits(spreads=1.5)),
    Rule("Trend line, 5%, 3 spreads", limits=ex.Limits(spreads=3)),
]


def read_events(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [(r["start"], r["end"], r["event"]) for r in csv.DictReader(f) if r["kind"] == "sale"]


REAL = {"price": ("asp", "mrp"), "range": ("net", "orders"), "stock out": ("net", "orders")}    # what each can move


def read_changes(path):
    """Real changes in the answer file: (first day, kind, platform)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [(r["start"], r["kind"], r["platform"]) for r in csv.DictReader(f) if r["kind"] in REAL]


def _is_real(r, changes):
    """The box moved in the week a real change of that kind began, on that platform or in the total."""
    sunday = (date.fromisoformat(r["week"]) + timedelta(days=6)).isoformat()
    return any(r["week"] <= start <= sunday and r["box"] in REAL[kind] and r["scope"] in (platform, "Total")
               for start, kind, platform in changes)


def _prepare(conn, events):
    """[(week, scope name, windows, sales rows, has a marked event)] for every week that can be checked."""
    daily = pd.read_sql_query("SELECT platform, city, date, gmv, net_sales, units FROM rollup_sales_day", conn)
    day = pd.to_datetime(daily["date"])
    daily["monday"] = (day - pd.to_timedelta(day.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
    weekly = daily.groupby(["monday", "platform", "city"], as_index=False)[ex.SUMS].sum()
    weekly["product"] = ""      # the normal range needs no variants
    platforms = sorted(daily["platform"].unique())
    out = []
    for monday in sorted(weekly["monday"].unique()):
        sunday = (date.fromisoformat(monday) + timedelta(days=6)).isoformat()
        parts = []
        for name, picked in [("Total", None), *((p, (p,)) for p in platforms)]:
            scope = Filter(monday, sunday, platforms=picked)
            try:
                wins = sc.windows(scope, sc.days_with_data(conn, scope), events)
            except ApiError:        # days missing on a platform, or too little history
                break
            back = {monday: 0} | {w.date_from: w.back for w in wins}
            mine = weekly[weekly["platform"].isin(picked or platforms) & weekly["monday"].isin(back)]
            mine = mine.assign(back=mine["monday"].map(back))
            parts.append((monday, name, wins, mine, any(a <= sunday and b >= monday for a, b, _ in events)))
        if len(parts) == 1 + len(platforms):
            out += parts
    return out


def _floor(key, limits, middle):
    if key == "discount":
        return limits.discount_floor
    return middle * (limits.price_floor if key in ("asp", "mrp") else limits.sales_floor)


def _ranges(rule, rows, wins):
    """{box: (low, high)} for one version of the rule."""
    if rule.kind == "trend":
        e = ex.expected_sales(rows, wins, rule.limits)
        boxes = tree.net_sales_tree(rows, e, ex.pieces(rows, e), rule.limits)
        return {k: (boxes[k].low, boxes[k].high) for k in ALERT}
    out, seen = {}, tree.seen_values(rows, [w.back for w in wins])
    net = rows.groupby("back")["net_sales"].sum()
    for k in ALERT:
        past = [float(net[w.back]) if k == "net" else seen[w.back][k] for w in wins]
        middle = statistics.median(past)
        half = _floor(k, rule.limits, middle)
        out[k] = (min(past), max(past)) if rule.kind == "range" else (middle - half, middle + half)
    return out


def bounds(conn, events, rules=RULES):
    """One row per version, week, check and box: the normal range and what happened."""
    out = []
    for week, name, wins, rows, event in _prepare(conn, events):
        now = rows[rows["back"] == 0][ex.SUMS].sum()
        actual = tree.seen_values(rows, [w.back for w in wins])[0] | {"net": float(now["net_sales"])}
        for rule in rules:
            for box, (low, high) in _ranges(rule, rows, wins).items():
                out.append(dict(rule=rule.name, week=week, scope=name, event=event, box=box, low=low, high=high,
                                actual=actual[box], gmv=float(now["gmv"]), units=float(now["units"])))
    return pd.DataFrame(out)


def fired(b):
    """The boxes outside their normal range."""
    return b[(b["actual"] < b["low"]) | (b["actual"] > b["high"])]


def false_alerts(b, changes=()):
    """Per version, on weeks with no marked event. alerts: checks that fired. real: those that only show a real
    change. cases: weeks with any. per_8_weeks: the alerts that are not real, in 8 weeks."""
    quiet = b[~b["event"]]
    out = []
    for rule, mine in quiet.groupby("rule", sort=False):
        out_of_range, weeks = fired(mine), mine["week"].nunique()
        real = np.array([_is_real(r, changes) for r in out_of_range.to_dict("records")], dtype=bool)
        alerts = len(out_of_range[["week", "scope"]].drop_duplicates())
        false = len(out_of_range[~real][["week", "scope"]].drop_duplicates())
        out.append(dict(rule=rule, weeks=weeks, alerts=alerts, real=alerts - false,
                        cases=out_of_range["week"].nunique(), per_8_weeks=8 * false / weeks))
    return pd.DataFrame(out)


def planted(v, change, size):
    """The boxes after a change. Sales and MRP in %, discount in points. Units stay the same for the last two."""
    net, gmv, units = v["net"], v["gmv"], v["units"]
    if change == "discount":
        net -= gmv * size / 100
    else:
        net, gmv = net * (1 + size / 100), gmv * (1 + size / 100)
        units *= 1 + size / 100 if change == "sales" else 1
    return {"net": net, "asp": net / units, "mrp": gmv / units, "discount": 100 - 100 * net / gmv}


def caught(b, by=()):
    """% of planted changes where the right box fired on the right side, on weeks with no marked event."""
    quiet = b[~b["event"]]
    net = quiet[quiet["box"] == "net"].set_index(["rule", "scope", "week"])["actual"]
    quiet = quiet.join(net.rename("net"), on=["rule", "scope", "week"])
    out = []
    for change, sizes in CHANGES.items():
        mine = quiet[quiet["box"] == BOX[change]]
        for size in sizes:
            value = pd.Series([planted(r, change, size)[BOX[change]] for r in mine[["net", "gmv", "units"]].to_dict("records")],
                              index=mine.index, dtype=float)
            hit = value < mine["low"] if size < 0 else value > mine["high"]
            share = (100.0 * hit).groupby([mine[c] for c in ("rule", *by)], sort=False).mean()
            out.append(share.rename("caught").reset_index().assign(change=change, size=size))
    return pd.concat(out, ignore_index=True)


def passes(drops_caught, per_8_weeks):
    return bool(drops_caught >= MIN_CAUGHT and per_8_weeks <= MAX_FALSE)


def wobble(conn, events, rules, sizes=(0, 1, 2, 3), draws=8, seed=1):
    """The same test on net sales alone when every platform's week also moves up or down by chance.
    sizes: the usual size of that extra move, in %. rules: trend line versions."""
    ready = [(week, wins, rows.groupby(["monday", "platform", "back"], as_index=False)[ex.SUMS].sum())
             for week, _, wins, rows, event in _prepare(conn, events) if not event]
    keys = sorted({k for *_, rows in ready for k in zip(rows["monday"], rows["platform"])})
    weeks, out = len({r[0] for r in ready}), []
    plain = ex.Limits(spreads=1, sales_floor=0)     # its range is the expected value and one spread
    for size in sizes:
        rng, seen = np.random.default_rng(seed), []
        runs = draws if size else 1
        for _ in range(runs):
            move = dict(zip(keys, np.exp(rng.normal(0, size / 100, len(keys)))))
            for _, wins, rows in ready:
                f = np.array([move[k] for k in zip(rows["monday"], rows["platform"])])
                e = ex.expected_sales(rows.assign(**{c: rows[c] * f for c in ex.SUMS}), wins, plain)
                seen.append((e.actual, e.expected, e.high - e.expected))
        for rule in rules:
            range_ = [ex.band(value, spread, rule.limits.sales_floor, rule.limits.spreads) for _, value, spread in seen]
            alerts = sum(not low <= a <= high for (a, *_), (low, high) in zip(seen, range_))
            hits = sum(a * 0.9 < low for (a, *_), (low, _) in zip(seen, range_))
            out.append(dict(rule=rule.name, extra_wobble=size, per_8_weeks=8 * alerts / (weeks * runs),
                            drops_caught=100 * hits / len(seen)))
    return pd.DataFrame(out)


def report(conn, events, changes=()):
    b = bounds(conn, events)
    false, hit = false_alerts(b, changes), caught(b)
    wide = hit.assign(col=[f"{c} {s:+d}" for c, s in zip(hit["change"], hit["size"])]).pivot(
        index="rule", columns="col", values="caught")[[f"{c} {s:+d}" for c, ss in CHANGES.items() for s in ss]]
    table = false.set_index("rule").join(wide)
    table.insert(0, "passes", [passes(d, f) for d, f in zip(table["sales -10"], table["per_8_weeks"])])
    return b, table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--events")
    ap.add_argument("--out")
    args = ap.parse_args()
    events = read_events(args.events) if args.events else []
    changes = read_changes(args.events) if args.events else []
    conn = dbmod.open_data_ro(args.db)
    b, table = report(conn, events, changes)
    now = b[b["rule"] == NOW]
    alerts = fired(now)[["week", "scope", "box", "low", "actual", "high", "event"]]
    sizes = caught(now, by=("scope",))
    sizes = sizes[(sizes["change"] == "sales") & sizes["size"].isin([-10, -5])]
    extra = wobble(conn, events, [r for r in RULES if r.kind == "trend"])
    extra = extra.pivot(index="rule", columns="extra_wobble", values=["per_8_weeks", "drops_caught"]).loc[
        [r.name for r in RULES if r.kind == "trend"]]
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)
    print(f"{now['week'].nunique()} weeks checked, {now[now['event']]['week'].nunique()} with a marked event\n")
    print(table.round(2).to_string(), "\n\nFalls caught by the rule in use, %\n")
    print(sizes.pivot(index="scope", columns="size", values="caught").round(0).to_string())
    print("\nEverything the rule in use fired on\n\n" + alerts.round(1).to_string(index=False))
    print("\nWhen weeks also move by chance (extra wobble in %), net sales only\n\n" + extra.round(1).to_string())
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        table.to_csv(out / "versions.csv")
        alerts.to_csv(out / "alerts.csv", index=False)
        extra.to_csv(out / "wobble.csv")


if __name__ == "__main__":
    main()
