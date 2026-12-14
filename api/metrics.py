"""The only copy of the formulas (design section 8). A port of site/metrics.js and site/trends-core.js.

Totals are added up in SQLite after filtering; every ratio is then worked out from those totals,
never by averaging ratios (rulebook step 6). GMV is at MRP. Discount is a percentage from totals.

Filter meaning (same as the page): None = no filter, an empty tuple = nothing picked.
Products are variant numbers as text. Brands and categories only narrow which listing rows
count when products are picked (the Excel rule); a brand or category sent without products
means "that brand's / category's variants".

Listing rule (from metrics.js parts()):
- no product filter: every listing row in the dates, platforms and cities (rows where nothing
  sold count too, as in the Excel);
- whole brand x category groups picked: the same rows, narrowed to the picked brands and
  categories;
- part of a group picked (single variants): the listing of the rows that sold only, flagged
  with ds_listing_estimate.
"""
import collections
import datetime
import threading

PLATFORM_ORDER = ("Blinkit", "Zepto", "Instamart")
REGION_ORDER = ("North", "South", "East", "West", "Other")
SALES_SUMS = ("gmv", "net_sales", "units", "units_without_discount", "osa_x_units", "osa_units",
              "listing_sum", "listing_count")
SUPPLY_SUMS = ("pos_raised", "po_lines", "units_ordered", "units_dispatched", "units_received",
               "closed_ordered", "closed_received", "units_lost", "days_sum", "days_lines")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MIN_MONTHS = 3


# ---------------------------------------------------------------- ratios (metrics.js)
def ratio(top, bottom, scale=1):
    if not bottom:
        return None
    return scale * top / bottom


def metrics_from_totals(t):
    return {
        "gmv_mrp": t["gmv"],
        "net_sales": t["net_sales"],
        "discount_pct": 100 * (1 - t["net_sales"] / t["gmv"]) if t["gmv"] else None,
        "units_sold": t["units"],
        "units_without_discount": t["units_without_discount"],
        "asp": ratio(t["net_sales"], t["units"]),
        "cities_where_sold": t["cities_where_sold"],
        "atq": ratio(t["units"], t["cities_where_sold"]),
        "aov": ratio(t["net_sales"], t["cities_where_sold"]),
        "contribution_pct": ratio(t["net_sales"], t["category_size_sp"], 100),
        "weighted_osa_pct": ratio(t["osa_x_units"], t["osa_units"]),
        "ds_listing_pct": ratio(t["listing_sum"], t["listing_count"]),
        "units_without_discount_pct": ratio(t["units_without_discount"], t["units"], 100),
        "out_of_stock_pct": 100 - t["osa_x_units"] / t["osa_units"] if t["osa_units"] else None,
        "ds_listing_estimate": bool(t.get("listing_estimate")),
    }


def supply_metrics_from_totals(t):
    return {
        "pos_raised": t["pos_raised"],
        "po_lines": t["po_lines"],
        "units_ordered": t["units_ordered"],
        "units_dispatched": t["units_dispatched"],
        "units_received": t["units_received"],
        "grn_fill_rate_pct": ratio(t["closed_received"], t["closed_ordered"], 100),
        "units_lost": t["units_lost"],
        "avg_days_dispatch_to_grn": ratio(t["days_sum"], t["days_lines"]),
    }


def empty_totals():
    t = {k: 0 for k in SALES_SUMS}
    t.update(cities_where_sold=0, category_size_sp=0, listing_estimate=False)
    return t


# ---------------------------------------------------------------- SQL building blocks
def _in(col, vals, parts, params):
    if vals is None:
        return
    if not vals:
        parts.append("0=1")
        return
    parts.append(f"{col} IN ({','.join('?' * len(vals))})")
    params.extend(vals)


def _where(f, t, date_col="date", products=False, platforms="filter"):
    """Bound conditions on alias t: dates, platforms, cities, and (sales only) products.
    platforms: "filter" uses f.platforms, None drops the platform condition, or a tuple."""
    parts, params = [f"{t}.{date_col} BETWEEN ? AND ?"], [f.date_from, f.date_to]
    _in(f"{t}.platform", f.platforms if platforms == "filter" else platforms, parts, params)
    _in(f"{t}.city", f.cities, parts, params)
    if products:
        _in(f"{t}.product", f.products, parts, params)
    return parts, params


def _key_sql(key, t, date_col="date"):
    if key in ("platform", "city"):
        return f"{t}.{key}"
    if key == "region":
        return "COALESCE(dc.region, 'Other')"
    if key == "day":
        return f"{t}.{date_col}"
    if key == "week":
        return f"date({t}.{date_col}, '-' || ((CAST(strftime('%w', {t}.{date_col}) AS INTEGER) + 6) % 7) || ' days')"
    if key == "month":
        return f"substr({t}.{date_col}, 1, 7)"
    raise ValueError(f"unknown group: {key}")


def _select(conn, sql_from, t, by, aggs, parts, params, date_col="date", join_sql=""):
    keys = [_key_sql(k, t, date_col) for k in by]
    join = join_sql + (" LEFT JOIN dim_city dc ON dc.city = %s.city" % t if "region" in by else "")
    sql = (f"SELECT {', '.join(keys + aggs)} FROM {sql_from} {t}{join} WHERE {' AND '.join(parts)}"
           + (f" GROUP BY {', '.join(keys)}" if keys else ""))
    n = len(keys)
    return {tuple(r[:n]): r[n:] for r in conn.execute(sql, params)}


# ---------------------------------------------------------------- filter helpers
def normalise(conn, f):
    """A brand or category sent without products means that brand's / category's variants."""
    if f.products is not None or (f.brands is None and f.categories is None):
        return f
    parts, params = [], []
    _in("brand", f.brands, parts, params)
    _in("category", f.categories, parts, params)
    found = tuple(sorted(r[0] for r in conn.execute(
        f"SELECT variant FROM dim_product WHERE {' AND '.join(parts)}", params)))
    from dataclasses import replace
    return replace(f, products=found)


def with_(f, **kw):
    from dataclasses import replace
    conv = {k: (None if v is None else tuple(v)) for k, v in kw.items() if k not in ("date_from", "date_to")}
    conv.update({k: v for k, v in kw.items() if k in ("date_from", "date_to")})
    return replace(f, **conv)


def all_platforms(conn):
    have = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM dim_product")}
    have |= {r[0] for r in conn.execute("SELECT DISTINCT platform FROM rollup_sales_day")}
    return [p for p in PLATFORM_ORDER if p in have]


def supply_platforms(conn):
    have = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM fact_supply")}
    return sorted(have)


def ordered_platforms(conn, f):
    """The picked platforms in display order (None = every platform)."""
    every = all_platforms(conn)
    return every if f.platforms is None else [p for p in PLATFORM_ORDER if p in f.platforms]


def is_estimate(conn, f, platforms):
    """True when a picked variant's brand x category group has an unpicked variant on the platforms."""
    if not f.products:
        return False
    picked = list(f.products)
    marks = ",".join("?" * len(picked))
    parts = [f"grp IN (SELECT grp FROM dim_product WHERE variant IN ({marks}))", f"variant NOT IN ({marks})"]
    params = picked + picked
    _in("platform", platforms, parts, params)
    return conn.execute(f"SELECT EXISTS(SELECT 1 FROM dim_product WHERE {' AND '.join(parts)})", params).fetchone()[0] == 1


# ---------------------------------------------------------------- the cube (shared per click)
# One pass over the database per date range and product pick gives totals per
# date x platform x city. Every widget (any platforms, cities, region, period) is then added up
# from it in Python, so the widgets of one click read the database once (design section 6).
# Kept per data_version, so new data is never mixed with old answers.
SUMS = len(SALES_SUMS)
_CUBES = collections.OrderedDict()
_CUBES_LOCK = threading.Lock()
CUBE_CACHE_SIZE = 8


class Cube:
    __slots__ = ("sales", "listing", "sizes", "first_seen")

    def __init__(self, sales, listing, sizes):
        self.sales, self.listing, self.sizes = sales, listing, sizes   # dicts keyed (date, platform, city)


def _data_version(conn):
    """The database file and its data_version: a new load or another file never reuses a cube."""
    row = conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()
    return (conn.execute("PRAGMA database_list").fetchone()[2], row[0] if row else "0")


_BUILDING = {}


def _single_flight(store, size, key, build):
    """Cached build: when the widgets of one click ask together, one builds and the others
    wait for it (no stampede of identical work). store is an LRU of `size` entries."""
    while True:
        with _CUBES_LOCK:
            if key in store:
                store.move_to_end(key)
                return store[key]
            ev = _BUILDING.get(key)
            mine = ev is None
            if mine:
                ev = _BUILDING[key] = threading.Event()
        if not mine:
            ev.wait(60)
            continue            # built (now cached), or the builder failed and this call tries itself
        try:
            value = build()
            with _CUBES_LOCK:
                store[key] = value
                while len(store) > size:
                    store.popitem(last=False)
            return value
        finally:
            with _CUBES_LOCK:
                _BUILDING.pop(key, None)
            ev.set()


def cube(conn, f):
    """The cube for f's dates and product pick, built once per data version."""
    key = ("cube", _data_version(conn), f.date_from, f.date_to, f.products,
           f.brands if f.products is not None else None, f.categories if f.products is not None else None)
    return _single_flight(_CUBES, CUBE_CACHE_SIZE, key, lambda: _build_cube(conn, f))


# Trends: every chart of one click needs the same per-period series; it is worked out once.
_SERIES = collections.OrderedDict()
SERIES_CACHE_SIZE = 16


def clear_cache():
    with _CUBES_LOCK:
        _CUBES.clear()
        _SERIES.clear()


def _build_cube(conn, f):
    dates = [f.date_from, f.date_to]
    sums = ", ".join(f"TOTAL(s.{c})" for c in SALES_SUMS)
    if f.products is None:
        sales = {r[:3]: r[3:] for r in conn.execute(
            f"SELECT s.date, s.platform, s.city, {', '.join('s.' + c for c in SALES_SUMS)} FROM rollup_sales_day s "
            "WHERE s.date BETWEEN ? AND ?", dates)}
        sizes = {r[:3]: r[3] for r in conn.execute(
            "SELECT date, platform, city, category_size_sp FROM rollup_size_day WHERE date BETWEEN ? AND ?", dates)}
    else:
        sales, sold = {}, collections.defaultdict(set)
        if f.products:
            marks = ",".join("?" * len(f.products))
            for r in conn.execute(
                    f"SELECT s.date, s.platform, s.city, p.category, {sums}, MAX(s.units) FROM fact_sales s "
                    "JOIN dim_product p ON p.platform = s.platform AND p.variant = s.product "
                    f"WHERE s.date BETWEEN ? AND ? AND s.product IN ({marks}) GROUP BY 1, 2, 3, 4",
                    dates + list(f.products)):
                k, v = r[:3], r[4:4 + SUMS]
                acc = sales.get(k)
                sales[k] = list(v) if acc is None else [x + y for x, y in zip(acc, v)]
                if r[-1] > 0:
                    sold[k].add(r[3])
        # Category size only where the picked products sold (same date, platform, city, category).
        sizes = {}
        if sold:
            for d, p, c, cat, size in conn.execute(
                    "SELECT date, platform, city, category, category_size_sp FROM fact_size WHERE date BETWEEN ? AND ?",
                    dates):
                if cat in sold.get((d, p, c), ()):
                    sizes[(d, p, c)] = sizes.get((d, p, c), 0.0) + size
    if f.products is not None and (f.brands is not None or f.categories is not None):
        parts, params = ["date BETWEEN ? AND ?"], list(dates)
        _in("brand", f.brands, parts, params)
        _in("category", f.categories, parts, params)
        listing = {r[:3]: (r[3], r[4]) for r in conn.execute(
            "SELECT date, platform, city, TOTAL(listing_sum), TOTAL(listing_count) FROM fact_listing "
            f"WHERE {' AND '.join(parts)} GROUP BY 1, 2, 3", params)}
    else:
        listing = {r[:3]: (r[3], r[4]) for r in conn.execute(
            "SELECT date, platform, city, listing_sum, listing_count FROM rollup_listing_day WHERE date BETWEEN ? AND ?",
            dates)}
    return Cube(sales, listing, sizes)


def _whole(x):
    return int(x) if float(x).is_integer() else x


def _keep(plats, cities):
    if plats is None and cities is None:
        return None
    return lambda p, c: (plats is None or p in plats) and (cities is None or c in cities)


def group_totals(cb, f, key, keys="sales", estimate=False):
    """Totals per group from the cube. key(date, platform, city) -> group key.

    keys: "sales" = groups with sales rows (metrics.js groupedTotals); or a list of group keys
    (topLine per group: listing and size count even where nothing sold, empty groups are zeros).
    estimate: one flag for every group, or a function group key -> flag.
    """
    keep = _keep(f.platforms, f.cities)
    sales, cities = {}, {}
    for k3, v in cb.sales.items():
        if keep and not keep(k3[1], k3[2]):
            continue
        g = key(*k3)
        acc = sales.get(g)
        if acc is None:
            sales[g] = acc = [0.0] * SUMS
            cities[g] = set()
        for i in range(SUMS):
            acc[i] += v[i]
        if v[2] > 0:
            cities[g].add(k3[2])
    listing, sizes = {}, {}
    for k3, (ls, lc) in cb.listing.items():
        if keep and not keep(k3[1], k3[2]):
            continue
        g = key(*k3)
        acc = listing.get(g)
        listing[g] = (ls, lc) if acc is None else (acc[0] + ls, acc[1] + lc)
    for k3, size in cb.sizes.items():
        if keep and not keep(k3[1], k3[2]):
            continue
        g = key(*k3)
        sizes[g] = sizes.get(g, 0.0) + size
    out = {}
    for g in (list(sales) if keys == "sales" else keys):
        t = empty_totals()
        if g in sales:
            t.update(zip(SALES_SUMS, sales[g]))
            t["cities_where_sold"] = len(cities[g])
        est = estimate(g) if callable(estimate) else bool(estimate)
        if not est:
            t["listing_sum"], t["listing_count"] = listing.get(g, (0.0, 0))
        t["category_size_sp"] = sizes.get(g, 0.0)
        t["listing_estimate"] = est
        for c in ("units", "osa_units", "listing_count"):
            t[c] = _whole(t[c])
        out[g] = t
    return out


def _units_base(conn, f, by=()):
    """HUFT units in the same dates and platforms, all cities and products (share of units)."""
    parts, params = _where(with_(f, cities=None, products=None), "s")
    return {k: v[0] for k, v in _select(conn, "rollup_sales_day", "s", by, ["TOTAL(s.units)"], parts, params).items()}


def _first_seen(cb, f, pos):
    """Where each group first appears in the row order the page uses (date, platform, city), to
    break ties the way a stable sort over those rows does. pos: 1 = platform, 2 = city."""
    keep = _keep(f.platforms, f.cities)
    seen = {}
    for k3 in cb.sales:
        if keep and not keep(k3[1], k3[2]):
            continue
        g = k3[pos]
        if g not in seen or k3 < seen[g]:
            seen[g] = k3
    return seen


ALL = lambda d, p, c: ()          # noqa: E731
BY_PLATFORM = lambda d, p, c: p   # noqa: E731
BY_CITY = lambda d, p, c: c       # noqa: E731


def _with_share(m, base):
    m["share_of_units_pct"] = ratio(m["units_sold"], base, 100)
    return m


# ---------------------------------------------------------------- page-level answers
def top_line(conn, f):
    f = normalise(conn, f)
    t = group_totals(cube(conn, f), f, ALL, keys=[()], estimate=is_estimate(conn, f, f.platforms))[()]
    return _with_share(metrics_from_totals(t), _units_base(conn, f).get((), 0))


def top_lines_by_platform(conn, f, platforms):
    """topLine for each platform on its own (app.js perPlatform)."""
    f = normalise(conn, f)
    g = with_(f, platforms=platforms)
    est = {p: is_estimate(conn, f, (p,)) for p in platforms}
    totals = group_totals(cube(conn, f), g, BY_PLATFORM, keys=list(platforms), estimate=lambda p: est[p])
    base = _units_base(conn, g, ("platform",))
    return {p: _with_share(metrics_from_totals(totals[p]), base.get((p,), 0)) for p in platforms}


def top_lines_by(conn, f, key, keys):
    """topLine with cities narrowed to one region or one city per key (cities in f still apply)."""
    f = normalise(conn, f)
    if key == "region":
        region = dict(conn.execute("SELECT city, region FROM dim_city"))
        keyfn = lambda d, p, c: region.get(c) or "Other"  # noqa: E731
    else:
        keyfn = BY_CITY
    totals = group_totals(cube(conn, f), f, keyfn, keys=list(keys), estimate=is_estimate(conn, f, f.platforms))
    base = _units_base(conn, f).get((), 0)
    return {k: _with_share(metrics_from_totals(totals[k]), base) for k in keys}


def platform_table(conn, f):
    f = normalise(conn, f)
    cb = cube(conn, f)
    totals = group_totals(cb, f, BY_PLATFORM, estimate=is_estimate(conn, f, f.platforms))
    all_units = sum(t["units"] for t in totals.values())
    seen = _first_seen(cb, f, 1)
    out = []
    for p, t in totals.items():
        m = metrics_from_totals(t)
        m["platform"] = p
        m["share_of_units_pct"] = ratio(m["units_sold"], all_units, 100)
        out.append(m)
    out.sort(key=lambda m: (-m["net_sales"], seen[m["platform"]]))
    return out


def city_table(conn, f):
    f = normalise(conn, f)
    cb = cube(conn, f)
    totals = group_totals(cb, f, BY_CITY, estimate=is_estimate(conn, f, f.platforms))
    all_net = sum(t["net_sales"] for t in totals.values())
    keep = _keep(f.platforms, f.cities)
    plats = collections.defaultdict(set)
    for (d, p, c), v in cb.sales.items():
        if v[2] > 0 and (not keep or keep(p, c)):
            plats[c].add(p)
    seen = _first_seen(cb, f, 2)
    out = []
    for city, t in totals.items():
        if t["units"] <= 0:
            continue
        m = metrics_from_totals(t)
        m["city"] = city
        m["platforms"] = sorted(plats[city])
        m["share_of_net_sales_pct"] = ratio(m["net_sales"], all_net, 100)
        out.append(m)
    out.sort(key=lambda m: (-m["net_sales"], seen[m["city"]]))
    return out


def region_totals(conn, f):
    f = normalise(conn, f)
    region = dict(conn.execute("SELECT city, region FROM dim_city"))
    totals = group_totals(cube(conn, f), f, lambda d, p, c: region.get(c) or "Other")
    out = [{"region": r, "net": totals[r]["net_sales"], "units": totals[r]["units"],
            "cities": totals[r]["cities_where_sold"]} for r in REGION_ORDER if r in totals and totals[r]["net_sales"] > 0]
    out.sort(key=lambda x: -x["net"])
    return out


def regions_of_cities(conn, cities):
    """Region per city, 'Other' when the city has no row in dim_city."""
    known = dict(conn.execute("SELECT city, region FROM dim_city"))
    return {c: known.get(c) or "Other" for c in cities}


def all_cities(conn):
    out = set()
    for table in ("rollup_sales_day", "rollup_listing_day", "fact_supply"):
        out |= {r[0] for r in conn.execute(f"SELECT DISTINCT city FROM {table}")}
    return sorted(out)


def platform_mix_of(picked, units_of, all_units):
    per = [{"platform": p, "units": units_of(p)} for p in picked]
    shares = {}
    if len(per) > 1:
        total = sum(p["units"] for p in per)
        for p in per:
            shares[p["platform"]] = 100 * p["units"] / total if total else None
        if not total:
            return {"shares": shares, "headline": None, "lead": None, "scope": "picked"}
        lead = per[0]
        for p in per[1:]:
            if p["units"] > lead["units"]:
                lead = p
        return {"shares": shares, "headline": shares[lead["platform"]], "lead": lead["platform"], "scope": "picked"}
    total = all_units()
    one = per[0] if per else None
    value = 100 * one["units"] / total if one and total else None
    if one:
        shares[one["platform"]] = value
    return {"shares": shares, "headline": value, "lead": None if value is None else one["platform"], "scope": "all"}


# ---------------------------------------------------------------- supply
def _supply_groups(conn, f, by):
    parts, params = _where(f, "u", date_col="po_date")
    out = {}
    for k, v in _select(conn, "fact_supply", "u", by, [f"TOTAL(u.{c})" for c in SUPPLY_SUMS], parts, params,
                        date_col="po_date").items():
        t = {c: (int(x) if c != "days_sum" and float(x).is_integer() else x) for c, x in zip(SUPPLY_SUMS, v)}
        out[k] = t
    return out


def _zero_supply():
    return {c: 0 for c in SUPPLY_SUMS}


def _supply_first_seen(conn, f, key):
    """Tie-break for supply sorts: where each group first appears in (po_date, platform, city) order."""
    parts, params = _where(f, "u", date_col="po_date")
    return dict(conn.execute(f"SELECT u.{key}, MIN(u.po_date || '|' || u.platform || '|' || u.city) FROM fact_supply u "
                             f"WHERE {' AND '.join(parts)} GROUP BY u.{key}", params).fetchall())


def supply_top_line(conn, f):
    return supply_metrics_from_totals(_supply_groups(conn, f, ()).get((), _zero_supply()))


def supply_by(conn, f, key, keys):
    groups = _supply_groups(conn, f, (key,))
    return {k: supply_metrics_from_totals(groups.get((k,), _zero_supply())) for k in keys}


def supply_platform_table(conn, f):
    out = []
    for (p,), t in _supply_groups(conn, f, ("platform",)).items():
        m = supply_metrics_from_totals(t)
        m["platform"] = p
        out.append(m)
    seen = _supply_first_seen(conn, f, "platform")
    out.sort(key=lambda m: (-m["units_ordered"], seen.get(m["platform"], "")))
    return out


def supply_city_table(conn, f):
    parts, params = _where(f, "u", date_col="po_date")
    plats = {}
    for city, p in conn.execute(f"SELECT DISTINCT u.city, u.platform FROM fact_supply u WHERE {' AND '.join(parts)}", params):
        plats.setdefault(city, set()).add(p)
    seen = _supply_first_seen(conn, f, "city")
    out = []
    for (city,), t in _supply_groups(conn, f, ("city",)).items():
        m = supply_metrics_from_totals(t)
        m["city"] = city
        m["platforms"] = sorted(plats.get(city, ()))
        out.append(m)
    out.sort(key=lambda m: (-m["units_ordered"], seen.get(m["city"], "")))
    return out


# ---------------------------------------------------------------- Trends (trends-core.js)
def _d(iso):
    return datetime.date.fromisoformat(iso)


def day_label(iso):
    return f"{int(iso[8:10])} {MONTHS[int(iso[5:7]) - 1]}"


def calendar_of(iso, grain):
    if grain == "day":
        return {"key": iso, "label": day_label(iso), "start": iso, "end": iso}
    if grain == "week":
        d = _d(iso)
        start = (d - datetime.timedelta(days=d.weekday())).isoformat()
        end = (_d(start) + datetime.timedelta(days=6)).isoformat()
        return {"key": start, "label": "Week of " + day_label(start), "start": start, "end": end}
    y, m = int(iso[:4]), int(iso[5:7])
    nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
    last = (nxt - datetime.timedelta(days=1)).day
    return {"key": iso[:7], "label": f"{MONTHS[m - 1]} {y}", "start": iso[:7] + "-01", "end": f"{iso[:7]}-{last:02d}"}


def periods(dates, grain, date_from, date_to):
    inside = sorted(d for d in dates if date_from <= d <= date_to)
    first, last = (min(dates), max(dates)) if dates else (None, None)
    seen = {}
    for d in inside:
        c = calendar_of(d, grain)
        seen.setdefault(c["key"], c)
    out = []
    for c in seen.values():
        pf = max(c["start"], date_from, first)
        pt = min(c["end"], date_to, last)
        out.append({"key": c["key"], "label": c["label"], "from": pf, "to": pt, "part": pf > c["start"] or pt < c["end"]})
    return out


def months_covered(dates):
    return len({d[:7] for d in dates})


def sales_series(conn, f, ps, every_platform, grain):
    """Per period: top (None when nothing sold), each picked platform's topLine, platform mix.
    The same numbers as topLine with the period as the date range (trends-core.js).
    Cached per data version and pick: callers must not change what it returns."""
    if not ps:
        return []
    key = ("series", _data_version(conn), f, tuple((p["key"], p["from"], p["to"]) for p in ps),
           tuple(every_platform), grain)
    return _single_flight(_SERIES, SERIES_CACHE_SIZE, key, lambda: _sales_series(conn, f, ps, every_platform, grain))


def _sales_series(conn, f, ps, every_platform, grain):
    f = normalise(conn, f)
    g = with_(f, date_from=ps[0]["from"], date_to=ps[-1]["to"])
    cb = cube(conn, g)
    bucket = {}
    keyfn = lambda d, p, c: bucket.get(d) or bucket.setdefault(d, calendar_of(d, grain)["key"])  # noqa: E731
    keys = [p["key"] for p in ps]
    picked = [p for p in PLATFORM_ORDER if f.platforms is None or p in f.platforms]
    top = group_totals(cb, g, keyfn, keys=keys, estimate=is_estimate(conn, f, f.platforms))
    base = _units_base(conn, g, (grain,))
    est = {p: is_estimate(conn, f, (p,)) for p in picked}
    per = group_totals(cb, with_(g, platforms=picked), lambda d, p, c: (keyfn(d, p, c), p),
                       keys=[(k, p) for k in keys for p in picked], estimate=lambda k: est[k[1]])
    pbase = _units_base(conn, with_(g, platforms=picked), (grain, "platform"))
    # One platform picked: its share of units on every platform, same other filters.
    every = group_totals(cb, with_(g, platforms=every_platform), keyfn, keys=keys) if len(picked) == 1 else {}
    out = []
    for p, k in zip(ps, keys):
        m = _with_share(metrics_from_totals(top[k]), base.get((k,), 0))
        pp = {pl: _with_share(metrics_from_totals(per[(k, pl)]), pbase.get((k, pl), 0)) for pl in picked}
        mix = platform_mix_of(picked, lambda x: pp[x]["units_sold"], lambda: every[k]["units"])
        out.append({"period": p, "top": m if m["units_sold"] > 0 else None, "perPlatform": pp, "mix": mix})
    return out


def supply_series(conn, f, ps, supply_plats, grain):
    if not ps:
        return []
    plats = [p for p in (f.platforms if f.platforms is not None else supply_plats) if p in supply_plats]
    plats = [p for p in PLATFORM_ORDER if p in plats]
    g = with_(f, date_from=ps[0]["from"], date_to=ps[-1]["to"], platforms=plats)
    top = _supply_groups(conn, g, (grain,))
    per = _supply_groups(conn, g, (grain, "platform"))
    out = []
    for p in ps:
        k = p["key"]
        out.append({"period": p, "top": supply_metrics_from_totals(top.get((k,), _zero_supply())),
                    "perPlatform": {pl: supply_metrics_from_totals(per.get((k, pl), _zero_supply())) for pl in plats}})
    return out
