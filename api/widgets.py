"""One endpoint per widget (design section 5). Each reads the shared cube for its filter
(api/metrics.py), so the widgets of one click read the database once, and each fails on its own:
an error in one answers 500 for that widget only (the error guard in api/app.py)."""
import json
import logging
import math
import sqlite3
import threading

from flask import current_app, g, request
from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule

from . import db as dbmod
from . import insights as insights_mod
from . import metrics as M
from .auth.guard import guard
from .envelope import ApiError
from .filters import parse_filter

AV = ("out_of_stock_pct", "weighted_osa_pct", "ds_listing_pct")
OOS_MIN_UNITS = 20
CITY_SORTS = ("net_sales", "units_sold", "gmv_mrp", "discount_pct", "asp", "out_of_stock_pct", "share_of_net_sales_pct")
SALES_KEYS = ("gmv_mrp", "net_sales", "units_sold", "discount_pct", "aov", "atq", "asp", "cities_where_sold",
              "units_without_discount", "platform_mix", "contribution_pct", "units_without_discount_pct")
AVAIL_KEYS = ("weighted_osa_pct", "out_of_stock_pct", "ds_listing_pct")
SUPPLY_KEYS = ("pos_raised", "units_ordered", "units_received", "grn_fill_rate_pct", "units_lost",
               "avg_days_dispatch_to_grn", "units_dispatched", "po_lines")
STOCK_KEYS = ("stock_units", "days_of_cover", "oos_lines_pct", "open_po_units")
GRAINS = ("day", "week", "month")
log = logging.getLogger("huft.api")


# ---------------------------------------------------------------- plumbing
def _cfg():
    return current_app.config["HUFT"]


def _conn():
    """The read-only data connection for this call (closed by the app's teardown)."""
    if "data" not in g:
        try:
            g.data = dbmod.open_data_ro(_cfg().data_db)
            g.data.execute("SELECT 1 FROM meta LIMIT 1")
        except sqlite3.Error:
            raise ApiError(503, "DB_UNAVAILABLE", "The data is not available right now.")
    return g.data


_known_cache = {}
_known_lock = threading.Lock()


def known(conn):
    """Every value a filter may name, kept per data version."""
    key = M._data_version(conn)
    with _known_lock:
        if key in _known_cache:
            return _known_cache[key]
    k = {"platforms": set(M.PLATFORM_ORDER), "cities": set(M.all_cities(conn)),
         "brands": {r[0] for r in conn.execute("SELECT DISTINCT brand FROM dim_product")},
         "categories": {r[0] for r in conn.execute("SELECT DISTINCT category FROM dim_product")},
         "products": {r[0] for r in conn.execute("SELECT variant FROM dim_product")}}
    with _known_lock:
        _known_cache.clear()
        _known_cache[key] = k
    return k


def _body():
    if not request.is_json:
        raise ApiError(422, "BAD_BODY", "Send a JSON body.")
    b = request.get_json(silent=True)
    if not isinstance(b, dict):
        raise ApiError(422, "BAD_BODY", "The body must be a JSON object.")
    return b


def _filter(body=None):
    conn = _conn()
    body = _body() if body is None else body
    if not isinstance(body, dict):
        raise ApiError(422, "BAD_BODY", "The body must be a JSON object.")
    return conn, parse_filter(body, known(conn)), body


def _int(body, name, default, lo, hi):
    v = body.get(name, default)
    if v is None:
        return default
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ApiError(422, "BAD_BODY", f"'{name}' must be a whole number from {lo} to {hi}")
    return v


def _pick(m, keys):
    return {k: m[k] for k in keys}


def _finite(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


# ---------------------------------------------------------------- shared pieces of a click
@M.per_version
def sales_view(conn, f):
    """app.js render(): top, each picked platform, all platforms, platform mix."""
    plats = M.ordered_platforms(conn, f)
    every = M.all_platforms(conn)
    top = M.top_line(conn, f)
    per = M.top_lines_by_platform(conn, f, plats)
    all_sales = M.top_line(conn, M.with_(f, platforms=every))
    mix = M.platform_mix_of(plats, lambda p: per[p]["units_sold"], lambda: all_sales["units_sold"])
    picked_units = sum(per[p]["units_sold"] for p in plats)
    per_platform = []
    for p in plats:
        m = dict(per[p])
        m["platform_mix"] = 100 * m["units_sold"] / picked_units if picked_units else None
        per_platform.append({"platform": p, "m": m})
    top = dict(top, platform_mix=mix["headline"])
    return {"top": top, "per_platform": per_platform, "all_platforms": all_sales, "mix": mix}


@M.per_version
def supply_view(conn, f):
    sp = M.supply_platforms(conn)
    covered = [p for p in M.ordered_platforms(conn, f) if p in sp]
    g_ = M.with_(f, platforms=covered)
    per = M.supply_by(conn, g_, "platform", covered)
    dates = [r[0] for r in conn.execute("SELECT DISTINCT po_date FROM fact_supply WHERE po_date BETWEEN ? AND ? "
                                        "ORDER BY po_date", (f.date_from, f.date_to))]
    return {"covered": covered, "top": M.supply_top_line(conn, g_),
            "per_platform": [{"platform": p, "m": per[p]} for p in covered],
            "po_dates": [dates[0], dates[-1]] if dates else None,
            "blinkit_picked": "Blinkit" in M.ordered_platforms(conn, f)}


REGIONS = M.REGION_ORDER


# ---------------------------------------------------------------- Home
def cards_sales(conn, f, body):
    return sales_view(conn, f)


def cards_availability(conn, f, body):
    v = sales_view(conn, f)
    return {"top": _pick(v["top"], AV),
            "per_platform": [{"platform": p["platform"], "m": _pick(p["m"], AV)} for p in v["per_platform"]],
            "all_platforms": _pick(v["all_platforms"], AV)}


def cards_supply(conn, f, body):
    return supply_view(conn, f)


@M.per_version
def stock_view(conn, f):
    covered = M.stock_platforms(conn) if f.platforms is None else [p for p in M.stock_platforms(conn) if p in f.platforms]
    days = M.stock_days(conn, f)
    per = M.stock_by(conn, f, "platform", covered)
    return {"covered": covered, "top": M.stock_top_line(conn, f),
            "per_platform": [{"platform": p, "m": per[p], "day": days.get(p)} for p in covered],
            "days": days, "cover_days": M.COVER_DAYS}


def cards_stock(conn, f, body):
    return stock_view(conn, f)


def stock_by_warehouse(conn, f, body):
    return {"rows": M.stock_city_table(conn, f), "days": M.stock_days(conn, f)}


def platform_table(conn, f, body):
    return {"rows": M.platform_table(conn, f)}


def city_table(conn, f, body):
    rows = M.city_table(conn, f)
    sort = body.get("sort") or "net_sales"
    if sort not in CITY_SORTS:
        raise ApiError(422, "BAD_BODY", f"'sort' must be one of {', '.join(CITY_SORTS)}")
    if sort != "net_sales":
        rows = sorted(rows, key=lambda r: (r[sort] is None, -(r[sort] or 0)))
    offset = _int(body, "offset", 0, 0, 100000)
    limit = _int(body, "limit", None, 1, 1000)
    return {"total": len(rows), "rows": rows[offset:None if limit is None else offset + limit]}


def charts_platforms(conn, f, body):
    return {"rows": [p for p in sales_view(conn, f)["per_platform"] if p["m"]["net_sales"] > 0]}


def charts_regions(conn, f, body):
    return {"rows": M.region_totals(conn, f)}


def charts_top_cities(conn, f, body):
    return {"rows": M.city_table(conn, f)[:10]}


def availability_by_platform(conn, f, body):
    return {"rows": cards_availability(conn, f, body)["per_platform"]}


def availability_by_region(conn, f, body):
    by = M.top_lines_by(conn, f, "region", REGIONS)
    rows = [{"region": r, "m": by[r]} for r in REGIONS if by[r]["out_of_stock_pct"] is not None]
    rows.sort(key=lambda x: -x["m"]["out_of_stock_pct"])
    return {"rows": rows}


def availability_low_cities(conn, f, body):
    rows = [c for c in M.city_table(conn, f) if c["out_of_stock_pct"] is not None and c["units_sold"] >= OOS_MIN_UNITS]
    rows.sort(key=lambda c: -c["out_of_stock_pct"])
    return {"rows": rows, "min_units": OOS_MIN_UNITS}


def supply_by_platform(conn, f, body):
    v = supply_view(conn, f)
    return {"covered": v["covered"], "rows": v["per_platform"]}


def supply_by_warehouse(conn, f, body):
    sp = M.supply_platforms(conn)
    covered = [p for p in M.ordered_platforms(conn, f) if p in sp]
    return {"rows": M.supply_city_table(conn, M.with_(f, platforms=covered))}


def insights(conn, f, body):
    """Home's What stands out: always compared with the period before (api/insights.py)."""
    return {"items": insights_mod.build(conn, f, "home", True, "day")}


def detail_metric(conn, f, body, key):
    """A card's detail window: by platform, by region (with a value) and the top 6 cities."""
    if key in SUPPLY_KEYS:
        sp = M.supply_platforms(conn)
        covered = [p for p in M.ordered_platforms(conn, f) if p in sp]
        g_ = M.with_(f, platforms=covered)
        per = M.supply_by(conn, g_, "platform", covered)
        reg = M.supply_by(conn, g_, "region", REGIONS)
        cities = [r["city"] for r in M.supply_city_table(conn, g_)[:6]]
        by_city = M.supply_by(conn, g_, "city", cities)
        return {"key": key, "supply": True, "value": M.supply_top_line(conn, g_)[key],
                "by_platform": [{"name": p, "v": per[p][key]} for p in covered],
                "by_region": [{"name": r, "v": reg[r][key]} for r in REGIONS if reg[r][key]],
                "top_cities": [{"name": c, "v": by_city[c][key]} for c in cities]}
    if key in STOCK_KEYS:
        v = stock_view(conn, f)
        reg = M.stock_by(conn, f, "region", REGIONS)
        cities = [r["city"] for r in M.stock_city_table(conn, f)[:6]]
        by_city = M.stock_by(conn, f, "city", cities)
        return {"key": key, "supply": True, "stock": True, "value": v["top"][key],
                "by_platform": [{"name": p["platform"], "v": p["m"][key]} for p in v["per_platform"]],
                "by_region": [{"name": r, "v": reg[r][key]} for r in REGIONS if reg[r][key]],
                "top_cities": [{"name": c, "v": by_city[c][key]} for c in cities]}
    if key not in SALES_KEYS and key not in AVAIL_KEYS:
        raise ApiError(404, "NOT_FOUND", "No such card.")
    mk = "units_sold" if key == "platform_mix" else key
    v = sales_view(conn, f)
    reg = M.top_lines_by(conn, f, "region", REGIONS)
    cities = [r["city"] for r in M.city_table(conn, f)[:6]]
    by_city = M.top_lines_by(conn, f, "city", cities)
    return {"key": key, "supply": False, "value": v["top"][key],
            "by_platform": [{"name": p["platform"], "v": p["m"][mk]} for p in v["per_platform"]],
            "by_region": [{"name": r, "v": reg[r][mk]} for r in REGIONS if reg[r][mk]],
            "top_cities": [{"name": c, "v": by_city[c][mk]} for c in cities]}


def detail_city(conn, f, body, city):
    if city not in known(conn)["cities"]:
        raise ApiError(422, "BAD_FILTER", f"Unknown city: {city}")
    cf = M.with_(f, cities=[city])
    plats = M.ordered_platforms(conn, f)
    per = M.top_lines_by_platform(conn, cf, plats)
    sp = M.supply_platforms(conn)
    covered = [p for p in plats if p in sp]
    sup = M.supply_by(conn, M.with_(cf, platforms=covered), "platform", covered)
    row = next((r for r in M.city_table(conn, f) if r["city"] == city), None)
    st = stock_view(conn, cf)
    return {"city": city, "all": M.top_line(conn, cf), "row": row,
            "per_platform": [{"platform": p, "m": per[p]} for p in plats if per[p]["units_sold"] > 0],
            "supply": [{"platform": p, "m": sup[p]} for p in covered if sup[p]["po_lines"] > 0],
            "stock": [x for x in st["per_platform"] if x["m"]["stock_lines"] > 0]}


# ---------------------------------------------------------------- Trends
@M.per_version
def _dates(conn, table, col):
    return [r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM {table} ORDER BY {col}")]


def _grain(body):
    grain = body.get("grain", "day")
    if grain not in GRAINS:
        raise ApiError(422, "BAD_BODY", "'grain' must be day, week or month")
    return grain


def _trend_periods(dates, grain, f):
    inside = [d for d in dates if f.date_from <= d <= f.date_to]
    months = M.months_covered(inside)
    gated = grain == "month" and months < M.MIN_MONTHS
    return ([] if gated else M.periods(dates, grain, f.date_from, f.date_to)), gated, months


def trend_sales(conn, f, body, metric):
    if metric not in SALES_KEYS and metric not in AVAIL_KEYS:
        raise ApiError(404, "NOT_FOUND", "No such chart.")
    grain = _grain(body)
    ps, gated, months = _trend_periods(_dates(conn, "rollup_sales_day", "date"), grain, f)
    picked = M.ordered_platforms(conn, f)
    nothing = f.nothing_picked
    series = [] if nothing else M.sales_series(conn, f, ps, M.all_platforms(conn), grain)
    if metric == "platform_mix":
        all_ = [_finite(s["mix"]["headline"]) for s in series]
        by = {p: [_finite(s["mix"]["shares"].get(p)) for s in series] for p in picked}
    else:
        all_ = [_finite(s["top"][metric]) if s["top"] else None for s in series]
        by = {p: [_finite(s["perPlatform"][p][metric]) for s in series] for p in picked}
    return {"metric": metric, "grain": grain, "periods": [] if nothing else ps, "gated": gated, "months": months,
            "min_months": M.MIN_MONTHS, "nothing": nothing, "platforms": picked, "all": all_, "by_platform": by}


def trend_supply(conn, f, body, metric):
    if metric not in SUPPLY_KEYS:
        raise ApiError(404, "NOT_FOUND", "No such chart.")
    grain = _grain(body)
    ps, gated, months = _trend_periods(_dates(conn, "fact_supply", "po_date"), grain, f)
    sp = M.supply_platforms(conn)
    picked = [p for p in M.ordered_platforms(conn, f) if p in sp]
    series = M.supply_series(conn, f, ps, sp, grain) if picked else []
    return {"metric": metric, "grain": grain, "periods": ps if picked else [], "gated": gated, "months": months,
            "min_months": M.MIN_MONTHS, "platforms": picked,
            # The picked supply platforms together, from their totals (never a mean of the platforms).
            "all": [_finite(s["top"][metric]) for s in series],
            "by_platform": {p: [_finite(s["perPlatform"][p][metric]) for s in series] for p in picked}}


def trend_insights(conn, f, body):
    """Trends' headline cards: the same rules as Home, compared only when Compare is on."""
    compare = body.get("compare", True)
    if not isinstance(compare, bool):
        raise ApiError(422, "BAD_BODY", "'compare' must be true or false")
    return {"items": insights_mod.build(conn, f, "trends", compare, _grain(body))}


def trend_coverage(conn, f, body):
    inside = lambda ds: [d for d in ds if f.date_from <= d <= f.date_to]  # noqa: E731
    s, u = inside(_dates(conn, "rollup_sales_day", "date")), inside(_dates(conn, "fact_supply", "po_date"))
    return {"sales_months": M.months_covered(s), "supply_months": M.months_covered(u), "min_months": M.MIN_MONTHS,
            "sales_days": len(s), "supply_days": len(u)}


# ---------------------------------------------------------------- meta
_meta_cache = {}


def _cached(name, fn):
    conn = _conn()
    key = (name, M._data_version(conn))
    if key not in _meta_cache:
        if len(_meta_cache) > 32:
            _meta_cache.clear()
        _meta_cache[key] = fn(conn)
    return _meta_cache[key]


def meta_platforms(conn):
    return {"platforms": M.all_platforms(conn), "supply_platforms": M.supply_platforms(conn),
            "stock_platforms": M.stock_platforms(conn)}


def meta_dates(conn):
    return {"sales": _dates(conn, "rollup_sales_day", "date"), "supply": _dates(conn, "fact_supply", "po_date"),
            "stock": M.stock_dates(conn)}


def meta_locations(conn):
    geo = {c: [s, r] for c, s, r in conn.execute("SELECT city, state, region FROM dim_city")}
    return {"cities": geo, "all_cities": M.all_cities(conn), "regions": list(M.REGION_ORDER)}


def meta_products(conn):
    ns = dict(conn.execute("SELECT product, TOTAL(net_sales) FROM fact_sales GROUP BY product"))
    rows = [{"product": v, "platform": p, "brand": b, "category": c, "variant": n, "size": s, "group": grp,
             "net_sales": ns.get(v, 0.0)}
            for v, p, b, c, n, s, grp in conn.execute(
                "SELECT variant, platform, brand, category, variant_name, size, grp FROM dim_product "
                "ORDER BY CAST(variant AS INTEGER), variant")]
    return {"rows": rows}


# ---------------------------------------------------------------- registration
HOME = {
    "cards/sales": cards_sales, "cards/availability": cards_availability, "cards/supply": cards_supply,
    "platform-table": platform_table, "city-table": city_table, "charts/platforms": charts_platforms,
    "charts/regions": charts_regions, "charts/top-cities": charts_top_cities,
    "availability/by-platform": availability_by_platform, "availability/by-region": availability_by_region,
    "availability/low-cities": availability_low_cities, "supply/by-platform": supply_by_platform,
    "supply/by-warehouse": supply_by_warehouse, "insights": insights,
    "cards/stock": cards_stock, "stock/by-warehouse": stock_by_warehouse,
}


def _home_view(fn):
    def view():
        conn, f, body = _filter()
        return fn(conn, f, body)
    return view


# ---------------------------------------------------------------- Home card trend lines (28 Dec 2026)
SPARK_SALES = ("gmv_mrp", "net_sales", "units_sold", "discount_pct", "aov", "atq", "platform_mix", "contribution_pct") + AV
SPARK_SUPPLY = ("pos_raised", "units_ordered", "units_received", "grn_fill_rate_pct", "units_lost", "avg_days_dispatch_to_grn")
SPARK_MIN_DAYS = 7      # one picked day still gets a line: the 7 days that end on it
SPARK_DAILY_MAX = 120   # past this the line goes week by week


def home_sparks(conn, f, body):
    """The small line under each Home card: one value per day (per week past 120 days), for the picked
    dates or, when fewer than 7 days are picked, the 7 days that end on the last picked day. The numbers
    are the same as Trends gives for those dates (sales_series, supply_series)."""
    from datetime import date, timedelta
    to = f.date_to
    start = min(f.date_from, (date.fromisoformat(to) - timedelta(days=SPARK_MIN_DAYS - 1)).isoformat())
    days = (date.fromisoformat(to) - date.fromisoformat(start)).days + 1
    grain = "day" if days <= SPARK_DAILY_MAX else "week"
    g_ = M.with_(f, date_from=start, date_to=to)
    out = {"from": start, "to": to, "grain": grain, "sales": {}, "supply": {}, "sales_periods": [], "supply_periods": []}
    if f.nothing_picked:
        return out
    ps = M.periods(_dates(conn, "rollup_sales_day", "date"), grain, start, to)
    series = M.sales_series(conn, g_, ps, M.all_platforms(conn), grain)
    out["sales_periods"] = [p["key"] for p in ps]
    for k in SPARK_SALES:
        out["sales"][k] = [(_finite(s["mix"]["headline"]) if k == "platform_mix" else _finite(s["top"][k])) if s["top"] else None
                           for s in series]
    sp = M.supply_platforms(conn)
    if any(p in sp for p in M.ordered_platforms(conn, f)):
        sps = M.periods(_dates(conn, "fact_supply", "po_date"), grain, start, to)
        sup = M.supply_series(conn, g_, sps, sp, grain)
        out["supply_periods"] = [p["key"] for p in sps]
        for k in SPARK_SUPPLY:
            out["supply"][k] = [_finite(s["top"][k]) for s in sup]
    return out


HOME["sparks"] = home_sparks


def _avail(conn, f, body, metric):
    if metric not in AVAIL_KEYS:
        raise ApiError(404, "NOT_FOUND", "No such chart.")
    return trend_sales(conn, f, body, metric)


# Every widget call, by its path under /api/v1: (permission, handler(conn, f, body, **path parts)).
# The single endpoints and the batch below both run these, so they give the same answers.
WIDGET_RULES = [(f"/home/{path}", "page:home", (lambda fn_: lambda conn, f, body: fn_(conn, f, body))(fn))
                for path, fn in HOME.items()] + [
    ("/home/detail/metric/<key>", "page:home", detail_metric),
    ("/home/detail/city/<path:city>", "page:home", detail_city),
    ("/trends/sales/<metric>", "page:trends", trend_sales),
    ("/trends/availability/<metric>", "page:trends", _avail),
    ("/trends/supply/<metric>", "page:trends", trend_supply),
    ("/trends/coverage", "page:trends", trend_coverage),
    ("/trends/insights", "page:trends", trend_insights),
]
_MAP = Map([Rule(path, endpoint=i) for i, (path, _, _) in enumerate(WIDGET_RULES)], strict_slashes=False)
BATCH_MAX = 40


def _allowed(perm):
    u = g.user
    return u["role"] == "admin" or perm[5:] in json.loads(u["pages"])


def batch():
    """Many widget calls in one: {"calls": [{"path": "/home/cards/sales", "body": {...}}, ...]}.
    Each call is run as its own endpoint would run it and answers on its own: one that fails gives
    {"ok": false, "status": ..., "error": ...} in its place and the others still answer. All of them
    read one snapshot of the data, so every answer of a click comes from the same data load."""
    body = _body()
    calls = body.get("calls")
    if not isinstance(calls, list) or not 1 <= len(calls) <= BATCH_MAX:
        raise ApiError(422, "BAD_BODY", f"'calls' must be a list of 1 to {BATCH_MAX} calls")
    conn = _conn()
    conn.execute("BEGIN")            # one read snapshot for the whole batch
    try:
        version = M._data_version(conn)[1]
        cfg, limiter, now = _cfg(), current_app.config["LIMITER"], _cfg().clock()
        adapter = _MAP.bind("localhost")
        out = []
        for i, c in enumerate(calls):
            try:
                if not isinstance(c, dict) or not isinstance(c.get("path"), str):
                    raise ApiError(422, "BAD_BODY", "Each call needs a 'path' and a 'body'.")
                try:
                    rule, args = adapter.match(c["path"].split("?", 1)[0], method="GET")
                except HTTPException:
                    raise ApiError(404, "NOT_FOUND", "No such widget.")
                _, perm, handler = WIDGET_RULES[rule]
                if not _allowed(perm):
                    raise ApiError(403, "FORBIDDEN", "You do not have access to this page.")
                if i and limiter.check(("user", g.user["id"]), cfg.rate_per_min, now):   # the first was counted by the guard
                    raise ApiError(429, "RATE_LIMIT", "Too many calls. Try again shortly.")
                cf, f, cbody = _filter(c.get("body"))
                out.append({"ok": True, "data": handler(cf, f, cbody, **args)})
            except ApiError as e:
                out.append({"ok": False, "status": e.status, "error": {"code": e.code, "message": e.message}})
            except Exception:  # noqa: BLE001  one widget's problem stays in its own answer
                log.exception("unhandled error in batch call %s [%s]", c.get("path") if isinstance(c, dict) else "?",
                              getattr(g, "request_id", "?"))
                out.append({"ok": False, "status": 500, "error": {
                    "code": "INTERNAL", "message": "Something went wrong on the server. Quote the request id."}})
        return {"data_version": int(version) if str(version).isdigit() else version, "results": out}
    finally:
        conn.execute("COMMIT")


def register(app):
    for path, perm, handler in WIDGET_RULES:
        def view(_h=handler, **kw):
            conn, f, body = _filter()
            return _h(conn, f, body, **kw)
        name = "w_" + path.strip("/").replace("/", "_").replace("<", "").replace(">", "").replace(":", "_")
        app.add_url_rule("/api/v1" + path, name, guard(perm)(view), methods=["POST"])

    app.add_url_rule("/api/v1/batch", "batch", guard("any")(batch), methods=["POST"])

    for name, fn in (("platforms", meta_platforms), ("dates", meta_dates), ("locations", meta_locations),
                     ("products", meta_products)):
        app.add_url_rule(f"/api/v1/meta/{name}", f"meta_{name}",
                         guard("any")((lambda n, fn_: lambda: _cached(n, fn_))(name, fn)), methods=["GET"])
