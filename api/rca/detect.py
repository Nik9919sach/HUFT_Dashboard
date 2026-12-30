"""Automatic alerts (plan step 11). After a daily run, the newest full week is checked for the total and each
platform. If something is outside its normal range, one case is made and run.

A week is checked once. A late or corrected file for a checked week raises nothing by itself: a person can
press Run again. While alerts are switched off nothing is checked."""
import logging
from datetime import date, timedelta

import pandas as pd

from .. import db as dbmod
from ..envelope import ApiError
from ..filters import Filter
from . import expected as ex, run as run_mod, scope as sc, store, tree

LIMITS = ex.Limits(sales_floor=0.06)     # what passed both targets in step 10, scripts/check_rca_limits.py
STARTED_BY = "Weekly check"
LOOK_BACK = 8                            # weeks to look for a full one
log = logging.getLogger("huft.api")


def limits_for(origin):
    return LIMITS if origin == "auto" else ex.Limits()


def newest_full_week(conn):
    """(Monday, Sunday) of the newest week with sales on all 7 days on every platform, or None."""
    last = conn.execute("SELECT MAX(date) FROM rollup_sales_day").fetchone()[0]
    if last is None:
        return None
    last = date.fromisoformat(last)
    sunday = last - timedelta(days=(last.weekday() + 1) % 7)
    for _ in range(LOOK_BACK):
        week = Filter((sunday - timedelta(days=6)).isoformat(), sunday.isoformat())
        if sc.days_with_data(conn, week).issuperset(sc._days(week.date_from, week.date_to)):
            return week.date_from, week.date_to
        sunday -= timedelta(days=7)
    return None


def _read(conn, scope, wins):
    """expected.read_sales without the variants, which the normal range does not need."""
    parts, where = [], "" if scope.platforms is None else " AND platform = ?"
    for back, a, b in [(0, scope.date_from, scope.date_to), *wins]:
        rows = conn.execute("SELECT platform, city, '', TOTAL(gmv), TOTAL(net_sales), TOTAL(units) FROM rollup_sales_day "
                            f"WHERE date BETWEEN ? AND ?{where} GROUP BY platform, city", (a, b, *(scope.platforms or ()))).fetchall()
        parts.append(pd.DataFrame(rows, columns=ex.PIECE + ex.SUMS).assign(back=back))
    return pd.concat(parts, ignore_index=True)


def week_alerts(conn, week, events):
    """Every box outside its normal range. Raises ApiError when even the total has too little history."""
    platforms = [p for p, in conn.execute("SELECT DISTINCT platform FROM rollup_sales_day WHERE date BETWEEN ? AND ? ORDER BY 1", week)]
    out = []
    for name, picked in [("Total", None), *((p, (p,)) for p in platforms)]:
        scope = Filter(*week, platforms=picked)
        try:
            wins = sc.windows(scope, sc.days_with_data(conn, scope), events)
        except ApiError:
            if picked is None:
                raise
            continue                # a new platform has no trend line yet
        rows = _read(conn, scope, wins)
        exp = ex.expected_sales(rows, wins, LIMITS)
        for key, box in tree.net_sales_tree(rows, exp, ex.pieces(rows, exp), LIMITS).items():
            if box.can_alert and box.outside:
                _parent, label, unit, _can = tree.BOXES[key]
                out.append({"scope": name, "box": key, "label": label, "unit": unit, "actual": float(box.actual),
                            "low": float(box.low), "high": float(box.high)})
    return out


def still_out(conn, alerts, week, events):
    """The parts that started an automatic case and are still outside their range in a later week, on the same side."""
    now = {(a["scope"], a["box"]): a["actual"] < a["low"] for a in week_alerts(conn, week, events)}
    return [f"{a['scope']} {tree.BOXES[a['box']][1].lower()}" for a in alerts if now.get((a["scope"], a["box"])) == (a["actual"] < a["low"])]


def _where(alerts):
    """One platform out: the case is on it. Two or more, or only the total: the case is on the total."""
    out = {a["scope"] for a in alerts} - {"Total"}
    return out.pop() if len(out) == 1 else None


def _outcome(conn, scope, events):
    version = int(conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()[0])
    try:
        return version, run_mod.run(conn, scope, events, LIMITS), None
    except ApiError as e:
        return version, None, e.message
    except Exception:
        log.exception("The weekly check found something, but its RCA failed")
        return version, None, "Something went wrong while running this case. Press Run again."


def check(data_db, rca_db, now):
    """Check the newest full week once. Returns what happened, in a word or two."""
    rca = store.open_rca(rca_db)
    try:
        if not store.alerts_on(rca):
            return "off"
        conn = dbmod.open_data_ro(data_db)
        try:
            conn.execute("BEGIN")       # one version of the data from start to end
            week = newest_full_week(conn)
            if week is None:
                return "no full week"
            if store.week_checked(rca, week[0]):
                return "already checked"
            events = store.event_ranges(rca)
            try:
                alerts = week_alerts(conn, week, events)
            except ApiError:
                return "not enough history"
            if not alerts:
                store.save_check(rca, week[0], now)
                return "normal"
            platform = _where(alerts)
            saved = {"from": week[0], "to": week[1]} | ({"platforms": [platform]} if platform else {})
            scope = Filter(*week, platforms=(platform,) if platform else None)
            muted = any(a <= week[1] and b >= week[0] for a, b, _ in events)
            store.save_check(rca, week[0], now, dict(scope=saved, title=platform or "All platforms", who=STARTED_BY,
                                                     outcome=_outcome(conn, scope, events), alert=alerts, muted=muted))
            return "alert"
        finally:
            conn.close()
    finally:
        rca.close()


def after_run(data_db, rca_db, now):
    """What the daily run calls last. A problem here is logged and shown on the RCA page, never raised."""
    try:
        problem = None
        log.info("Weekly check: %s", check(data_db, rca_db, now))
    except Exception:
        log.exception("The weekly check failed")
        problem = str(now)
    try:
        rca = store.open_rca(rca_db)
        try:
            store.set_setting(rca, "check_problem", problem)
        finally:
            rca.close()
    except Exception:
        log.exception("Could not save the result of the weekly check")
