"""What the data says about each city and variant that needs a reason (plan 4.5 and 4.6).

targets() picks the pairs, facts() reads one pair: units, price, availability, listing, category sales,
what its warehouses received and what HUFT sent. api/rca/explain.py turns the facts into a reason.
A figure that is missing is None, and a *_missing text says why."""
import datetime as dt

import pandas as pd

from .drill import MIN_CHANGE, MIN_UNITS, TOP

MAX_ITEMS = 15        # the short list is at most 10. The rest come from what moved unusually
MIN_PART = 0.1        # a pair must be at least this much of the fall of its city or variant
BLOCK = 14            # days of receipts to compare with the two blocks before
MAX_LAG = 6           # supply files may end this many days early. The Blinkit scorecard comes once a week
SENT = 21             # days of dispatch to add up. An order takes one to two weeks to land
MAX_POS = 5
PAIR = ["platform", "city", "product"]


def targets(t, short, movers):
    """The short list first, then the pairs behind each city and variant that fell unusually, so a
    problem that a normal total hides also gets a reason. t: drill.table."""
    pairs = t.assign(gap=t["n1"] - t["n0"])
    falls = pairs[(pairs["gap"] < 0) & (pairs[["u0", "u1"]].max(axis=1) >= MIN_UNITS)
                  & (100 * pairs["gap"] <= -MIN_CHANGE * pairs["n0"])]
    worst, more = [], []
    for by, df in movers.items():
        for m in df[df["gap"] < 0].to_dict("records"):
            mine = falls[falls["city"] == m["city"]] if by == "city" else falls[
                (falls["platform"] == m["platform"]) & (falls["product"] == m["product"])]
            mine = mine[mine["gap"] <= MIN_PART * m["gap"]].sort_values("gap", kind="stable")
            worst.append(mine.head(1))
            more.append(mine.iloc[1:TOP])
    rest = pd.concat(more).sort_values("gap", kind="stable") if more else falls.iloc[:0]
    first = pd.concat(worst).sort_values("gap", kind="stable") if worst else falls.iloc[:0]
    out = pd.concat([short.rows, first, rest])
    return out.drop_duplicates(PAIR).head(MAX_ITEMS).reset_index(drop=True)


def _shift(iso, days):
    return (dt.date.fromisoformat(iso) + dt.timedelta(days=days)).isoformat()


def _days(a, b):
    n = (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days + 1
    return [_shift(a, i) for i in range(n)]


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _shop(conn, row, days):
    """Price, and average availability and listing, over these days. A day with no sale is in
    fact_listed. A day in neither has no listing at all."""
    key, marks = (row["platform"], row["city"], row["product"]), ",".join("?" * len(days))
    where = f"WHERE platform=? AND city=? AND product=? AND date IN ({marks})"
    osa, listing, gmv, net, units = [], {}, 0.0, 0.0, 0
    for d, g, n, u, ox, ou, ls, lc in conn.execute(
            f"SELECT date, gmv, net_sales, units, osa_x_units, osa_units, listing_sum, listing_count FROM fact_sales {where}", (*key, *days)):
        gmv, net, units = gmv + (g or 0), net + (n or 0), units + (u or 0)
        osa.append(ox / ou if ou else None)
        listing[d] = ls / lc if lc else None
    for d, ls, lc, os_, oc in conn.execute(
            f"SELECT date, listing_sum, listing_count, osa_sum, osa_count FROM fact_listed {where}", (*key, *days)):
        if d not in listing:
            osa.append(os_ / oc if oc else None)
            listing[d] = ls / lc if lc else None
    return {"osa": _mean(osa), "listing": _mean([listing.get(d, 0.0) for d in days]) if listing or units else 0.0,
            "off": 100 * (1 - net / gmv) if gmv else None, "mrp": gmv / units if units else None}


def _category(conn, row, days):
    v = conn.execute(f"SELECT SUM(category_size_sp) FROM fact_size WHERE platform=? AND city=? AND category=? AND date IN "
                     f"({','.join('?' * len(days))})", (row["platform"], row["city"], row["category"], *days)).fetchone()[0]
    return v / len(days) if v else None


def _blocks(end):
    """The 14 days up to end, and the two blocks before, newest first."""
    return [(_shift(end, -BLOCK * (i + 1) + 1), _shift(end, -BLOCK * i)) for i in range(3)]


def _supply(conn, row, item_id, end):
    out = dict(received=None, usual=None, until=None, warehouses=[], supply_missing=None,
               asked=0, delivered=0, dispatch_missing=None, stock_status=None, remark=None)

    def no(text):
        return out | {"supply_missing": text, "dispatch_missing": text}
    p, places = row["platform"], [w for w, in conn.execute(
        "SELECT warehouse FROM dim_warehouse WHERE platform=? AND city=? ORDER BY warehouse", (row["platform"], row["city"]))]
    if not places:
        return no("No confirmed warehouse for this city.")
    if not item_id:
        return no("No supply data. This variant has no product ID that the PO files use.")
    marks = ",".join("?" * len(places))
    lines = pd.DataFrame(conn.execute(
        f"SELECT warehouse, po_number, grn_date, ordered, received FROM fact_supply_line WHERE platform=? AND item_id=? AND warehouse IN ({marks})",
        (p, item_id, *places)).fetchall(), columns=["warehouse", "po", "day", "ordered", "received"])
    lines["day"] = lines["day"].fillna("")
    first, last = conn.execute("SELECT MIN(grn_date), MAX(grn_date) FROM fact_supply_line WHERE platform=?", (p,)).fetchone()
    until = min(end, last or "")
    blocks = _blocks(until) if until else []
    if lines.empty:
        out["supply_missing"] = "No supply data. This variant is in no PO of the city's warehouses."
    elif not blocks or until < _shift(end, -MAX_LAG) or first > blocks[-1][0]:
        out["supply_missing"] = "No PO data for these dates."
    else:
        got = [lines[lines["day"].between(a, b)] for a, b in blocks]
        now, usual = float(got[0]["received"].sum()), sum(float(g["received"].sum()) for g in got[1:]) / 2
        out["until"] = until
        for w in sorted(lines["warehouse"].unique()):
            mine = got[0][got[0]["warehouse"] == w]
            short = mine[mine["received"] < mine["ordered"]].sort_values("day", ascending=False, kind="stable")
            out["warehouses"].append({
                "warehouse": w, "received": int(mine["received"].sum()), "ordered": int(mine["ordered"].sum()),
                "usual": sum(float(g.loc[g["warehouse"] == w, "received"].sum()) for g in got[1:]) / 2,
                "pos": list(dict.fromkeys(short["po"]))[:MAX_POS]})
        if usual:
            out["received"], out["usual"] = int(now), usual
        else:
            out["supply_missing"] = "The city's warehouses received none of this variant in the 4 weeks before, so there is nothing to compare."
    return out | _dispatch(conn, p, item_id, places, marks, min(end, until or end))


def _dispatch(conn, platform, item_id, places, marks, end):
    start = _shift(end, -SENT + 1)
    first, last = conn.execute("SELECT MIN(indent_date), MAX(indent_date) FROM fact_dispatch WHERE platform=?", (platform,)).fetchone()
    if not first or first > start or last < _shift(end, -MAX_LAG):
        return {"dispatch_missing": "No dispatch data for these dates."}
    rows = conn.execute(
        f"SELECT asked, delivered, stock_status, remark FROM fact_dispatch WHERE platform=? AND item_id=? AND warehouse IN ({marks}) "
        "AND indent_date BETWEEN ? AND ? AND status<>'Order Confirmed' ORDER BY indent_date DESC", (platform, item_id, *places, start, end)).fetchall()
    asked = sum(r[0] or 0 for r in rows)
    if not asked:
        return {"dispatch_missing": "HUFT's dispatch file has no line for this variant and these warehouses."}
    short = [r for r in rows if (r[1] or 0) < (r[0] or 0)]
    # The remark that names stock elsewhere is the one the team can use.
    said = next((r for r in short if "sister" in (r[3] or "")), next((r for r in short if r[3]), short[0] if short else (0, 0, None, None)))
    return {"asked": asked, "delivered": sum(r[1] or 0 for r in rows), "stock_status": said[2] or None, "remark": said[3] or None}


def facts(conn, scope, wins, row):
    """row: one of targets(). Now is the scope, 0 is the earlier windows it is compared with."""
    now = _days(scope.date_from, scope.date_to)
    past = [d for w in wins for d in _days(w.date_from, w.date_to)]
    a, b = _shop(conn, row, past), _shop(conn, row, now)
    item_id = (conn.execute("SELECT item_id FROM dim_product WHERE platform=? AND variant=?", (row["platform"], row["product"])).fetchone() or (None,))[0]
    return {"u0": float(row["u0"]), "u1": float(row["u1"]), "n0": float(row["n0"]), "n1": float(row["n1"]),
            "off0": a["off"], "off1": b["off"], "mrp0": a["mrp"], "mrp1": b["mrp"], "osa0": a["osa"], "osa1": b["osa"],
            "listing0": a["listing"], "listing1": b["listing"],
            "category0": _category(conn, row, past), "category1": _category(conn, row, now),
            **_supply(conn, row, item_id, scope.date_to)}
