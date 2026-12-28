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
- part of a group picked (single variants): the listing of those variants' own rows in every
  city where they are listed, sold or not (the Excel rule for one SKU).
"""
import bisect
import collections
import datetime
import functools
import threading
from pathlib import Path

import numpy as np

PLATFORM_ORDER = ("Blinkit", "Zepto", "Instamart")
REGION_ORDER = ("North", "South", "East", "West", "Other")
SALES_SUMS = ("gmv", "net_sales", "units", "units_without_discount", "osa_x_units", "osa_units",
              "listing_sum", "listing_count")
SUPPLY_SUMS = ("pos_raised", "po_lines", "units_ordered", "units_dispatched", "units_received",
               "closed_ordered", "closed_received", "units_lost", "days_sum", "days_lines")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# Monthly works for any range that holds data (22 Dec 2026). Same as site/trends-core.js.
MIN_MONTHS = 1


_ANSWERS = collections.OrderedDict()
ANSWER_CACHE_SIZE = 512


def per_version(fn):
    """Keep fn's answer per data version and arguments, so the widgets of one click (and the
    next person who clicks the same filter) reuse it instead of adding up again.
    Callers must not change what it returns."""
    @functools.wraps(fn)
    def wrapped(conn, *args):
        key = (fn.__module__, fn.__name__, _data_version(conn),
               tuple(tuple(a) if isinstance(a, list) else a for a in args))
        return _single_flight(_ANSWERS, ANSWER_CACHE_SIZE, key, lambda: fn(conn, *args))
    return wrapped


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


@per_version
def all_platforms(conn):
    have = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM dim_product")}
    have |= {r[0] for r in conn.execute("SELECT DISTINCT platform FROM rollup_sales_day")}
    return [p for p in PLATFORM_ORDER if p in have]


@per_version
def supply_platforms(conn):
    have = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM fact_supply")}
    return sorted(have)


def ordered_platforms(conn, f):
    """The picked platforms in display order (None = every platform)."""
    every = all_platforms(conn)
    return every if f.platforms is None else [p for p in PLATFORM_ORDER if p in f.platforms]


@per_version
def is_estimate(conn, f, platforms):
    """True when a picked variant's brand x category group has an unpicked variant on the platforms.
    Then listing comes from the picked variants' own rows (fact_sales, every listed city), not from
    the brand x category rows. The name is old: the client confirmed this listing, it is no estimate."""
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


READ_ROWS = 20_000


def _read(cursor, keys, width):
    """A query's rows as arrays, read in pieces: for each of the first `keys` columns its distinct texts
    (sorted) and every row's number in that list, then the values. The rows never exist as Python
    objects all at once, so a start needs a small part of the memory (tests/api/test_read_memory.py)."""
    seen = [{} for _ in range(keys)]
    codes, vals = [[] for _ in range(keys)], []
    while rows := cursor.fetchmany(READ_ROWS):
        cols = list(zip(*rows))
        for i, names in enumerate(seen):
            for v in set(cols[i]).difference(names):
                names[v] = len(names)
            codes[i].append(np.fromiter(map(names.__getitem__, cols[i]), np.int32, len(rows)))
        vals.append(np.column_stack([np.asarray(c, dtype=float) for c in cols[keys:]]))
    out = []
    for i, names in enumerate(seen):
        order = sorted(names)
        rank = np.empty(len(order), np.int32)
        for n, v in enumerate(order):
            rank[names[v]] = n
        out.append((order, rank[np.concatenate(codes[i])] if order else np.empty(0, np.int32)))
        codes[i] = None
    return out, np.concatenate(vals) if vals else np.empty((0, width))


class Cube:
    """The rows of one date range and product pick, per (date, platform, city): sales, listing, size."""
    __slots__ = ("sales", "listing", "sizes")

    def __init__(self, sales, listing, sizes):
        # each a _Part, or a list of (date, platform, city, value, ...) rows in the order the database gave them
        part = lambda x, w: x if isinstance(x, _Part) else _Part(x, w)  # noqa: E731
        self.sales, self.listing, self.sizes = part(sales, SUMS), part(listing, 2), part(sizes, 1)

    def arrays(self):
        return self.sales, self.listing, self.sizes


class _Part:
    """One table of the cube as arrays: date, platform and city codes (numbered in sorted order,
    so comparing codes compares the text), and the values, one row per (date, platform, city)."""
    __slots__ = ("vals", "d", "p", "c", "dv", "pv", "cv", "pidx", "cidx", "_keys")

    def __init__(self, rows, width):
        if rows:
            arr = np.array(rows, dtype=object)
            self.vals = arr[:, 3:3 + width].astype(float)
            (self.dv, self.d), (self.pv, self.p), (self.cv, self.c) = (_codes(arr[:, i]) for i in range(3))
        else:
            self.vals = np.empty((0, width))
            (self.dv, self.d), (self.pv, self.p), (self.cv, self.c) = (([], np.empty(0, np.int64)),) * 3
        self.pidx = {v: i for i, v in enumerate(self.pv)}
        self.cidx = {v: i for i, v in enumerate(self.cv)}
        self._keys = None

    @classmethod
    def read(cls, cursor, width):
        """The same as cls(cursor.fetchall(), width), read in pieces."""
        out = cls.__new__(cls)
        ((out.dv, out.d), (out.pv, out.p), (out.cv, out.c)), out.vals = _read(cursor, 3, width)
        out.pidx, out.cidx = ({v: i for i, v in enumerate(x)} for x in (out.pv, out.cv))
        out._keys = None
        return out

    def __len__(self):
        return len(self.vals)

    def between(self, date_from, date_to):
        """The rows of these dates, for a table held in date order. Shares the codes, so the rows
        and their order are exactly what the database gives for WHERE date BETWEEN."""
        lo = np.searchsorted(self.d, bisect.bisect_left(self.dv, date_from), "left")
        hi = np.searchsorted(self.d, bisect.bisect_right(self.dv, date_to), "left")
        out = _Part.__new__(_Part)
        out.vals, out.d, out.p, out.c = self.vals[lo:hi], self.d[lo:hi], self.p[lo:hi], self.c[lo:hi]
        out.dv, out.pv, out.cv, out.pidx, out.cidx, out._keys = self.dv, self.pv, self.cv, self.pidx, self.cidx, None
        return out

    @property
    def keys(self):
        """(date, platform, city) of every row, for a key function that is not a GroupBy."""
        if self._keys is None:
            self._keys = list(zip((self.dv[i] for i in self.d.tolist()), (self.pv[i] for i in self.p.tolist()),
                                  (self.cv[i] for i in self.c.tolist())))
        return self._keys

    def kept(self, plats, cities):
        """Row numbers that pass the platform and city filter, in cube order."""
        mask = np.ones(len(self.vals), bool)
        if plats is not None:
            mask &= np.isin(self.p, [self.pidx[x] for x in plats if x in self.pidx])
        if cities is not None:
            mask &= np.isin(self.c, [self.cidx[x] for x in cities if x in self.cidx])
        return np.nonzero(mask)[0]

    def groups(self, rows, key):
        """Group number per kept row, and the group keys, numbered in order of first appearance."""
        if key is ALL:
            return np.zeros(len(rows), np.int64), ([()] if len(rows) else [])
        if key is BY_PLATFORM or key is BY_CITY:
            codes, names = (self.p, self.pv) if key is BY_PLATFORM else (self.c, self.cv)
            return _first_order(codes[rows], lambda u: names[u])
        if isinstance(key, GroupBy):
            n_p = max(len(self.pv), 1)
            codes, args = {"city": (self.c, lambda k: (self.cv[k],)),
                           "date": (self.d, lambda k: (self.dv[k],)),
                           "date_platform": (self.d * n_p + self.p, lambda k: (self.dv[k // n_p], self.pv[k % n_p]))}[key.on]
            raw = codes[rows]
            if not len(raw):
                return raw, []
            uniq, inv = np.unique(raw, return_inverse=True)
            labels, lab_ids = {}, np.empty(len(uniq), np.int64)
            for i, u in enumerate(uniq.tolist()):
                g = key.fn(*args(u))
                lab_ids[i] = labels.setdefault(g, len(labels))
            names = list(labels)
            return _first_order(lab_ids[inv.reshape(-1)], lambda u: names[u])
        index, gid, keys = {}, np.empty(len(rows), np.int64), self.keys
        for n, i in enumerate(rows.tolist()):
            g = key(*keys[i])
            j = index.get(g)
            if j is None:
                j = index[g] = len(index)
            gid[n] = j
        return gid, list(index)


def _codes(col):
    """Distinct values of one key column (sorted), and each row's number in that list."""
    vals, inv = np.unique(col.astype(str), return_inverse=True)
    return vals.tolist(), inv.reshape(-1).astype(np.int64)


def _first_order(raw, name):
    """Renumber codes 0, 1, 2... in the order each first appears, as a dict filled row by row would."""
    if not len(raw):
        return raw, []
    uniq, first, inv = np.unique(raw, return_index=True, return_inverse=True)
    order = np.argsort(first, kind="stable")
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    return rank[inv.reshape(-1)], [name(uniq[o]) for o in order]


class _ListingRows:
    """fact_listing in memory, with each row's category size, in (date, platform, city) order.

    A pick of whole brand x category groups needs the listing of those groups and the category
    size of every city where they are listed (the Excel rule). Both come from these arrays in one
    pass with numpy, so a brand click does not wait on SQL over every day of the year."""

    def __init__(self, cursor):
        ((self.dv, d), (self.pv, p), (self.cv, c), (self.bv, self.b), (self.kv, self.k)), self.vals = _read(cursor, 5, 3)
        self.np_, self.nc, self.nk = max(len(self.pv), 1), max(len(self.cv), 1), max(len(self.kv), 1)
        self.d = d                                          # rows are in date order, so these codes are sorted
        self.dpc = (d.astype(np.int64) * self.np_ + p) * self.nc + c       # codes are in sorted order, so this sorts as the text

    def _decode(self, code):
        code = int(code)
        c, rest = code % self.nc, code // self.nc
        return self.dv[rest // self.np_], self.pv[rest % self.np_], self.cv[c]

    def picked(self, date_from, date_to, brands, categories):
        """Listing rows (date, platform, city, sum, count) and size rows (date, platform, city, size)."""
        lo, hi = np.searchsorted(self.d, [bisect.bisect_left(self.dv, date_from), bisect.bisect_right(self.dv, date_to)])
        keep = np.ones(hi - lo, dtype=bool)
        for vals, names, codes in ((brands, self.bv, self.b), (categories, self.kv, self.k)):
            if vals is not None:
                want = [i for i, v in enumerate(names) if v in set(vals)]
                keep &= np.isin(codes[lo:hi], want)
        dpc, cat, vals = self.dpc[lo:hi][keep], self.k[lo:hi][keep], self.vals[lo:hi][keep]
        if not len(dpc):
            return [], []
        groups, inv = np.unique(dpc, return_inverse=True)
        ls = np.bincount(inv, weights=vals[:, 0], minlength=len(groups))
        lc = np.bincount(inv, weights=vals[:, 1], minlength=len(groups))
        # One size per (date, platform, city, category), however many picked brands list it.
        pairs, first = np.unique(dpc * self.nk + cat, return_index=True)
        size = np.bincount(np.searchsorted(groups, pairs // self.nk), weights=vals[first, 2], minlength=len(groups))
        keys = [self._decode(g) for g in groups]
        return ([k + (a, b) for k, a, b in zip(keys, ls.tolist(), lc.tolist())],
                [k + (z,) for k, z in zip(keys, size.tolist())])


def _picked_groups(conn, f):
    """_ListingRows.picked for f, worked out once per click (listing and size both need it)."""
    key = ("picked", _data_version(conn), f.date_from, f.date_to, f.brands, f.categories)
    return _single_flight(_ANSWERS, ANSWER_CACHE_SIZE, key,
                          lambda: _listing_rows(conn).picked(f.date_from, f.date_to, f.brands, f.categories))


class _DimDays:
    """fact_sales added up per date x platform x city x brand (or x category), in memory.

    The usual product pick is one brand or one category: every variant of it on the platforms
    shown. Its cube rows are then these rows, read once per data load, instead of a read of every
    variant row of the picked dates. SQLite adds each brand's (or category's) rows in the same order
    as the old read did, so the totals are the same to the last digit (tests/api/test_group_days.py)."""

    def __init__(self, cursor):
        ((self.dv, self.d), (self.pv, self.p), (self.cv, self.c), (self.kv, self.k)), self.vals = _read(cursor, 4, SUMS)
        self.pidx = {v: i for i, v in enumerate(self.pv)}
        self.cidx = {v: i for i, v in enumerate(self.cv)}
        self.kidx = {v: i for i, v in enumerate(self.kv)}

    def picked(self, name, platforms, date_from, date_to):
        """The cube's sales rows (a _Part) for one brand or category on these platforms."""
        lo, hi = np.searchsorted(self.d, [bisect.bisect_left(self.dv, date_from), bisect.bisect_right(self.dv, date_to)])
        keep = (self.k[lo:hi] == self.kidx.get(name, -1)) & np.isin(self.p[lo:hi], [self.pidx[x] for x in platforms
                                                                                     if x in self.pidx])
        out = _Part.__new__(_Part)
        out.dv, out.pv, out.cv, out.pidx, out.cidx, out._keys = self.dv, self.pv, self.cv, self.pidx, self.cidx, None
        out.vals, out.d, out.p, out.c = self.vals[lo:hi][keep], self.d[lo:hi][keep], self.p[lo:hi][keep], self.c[lo:hi][keep]
        return out


def _dim_days(conn, col):
    key = ("dim_days", _data_version(conn), col)
    return _single_flight(_FULL, FULL_HELD, key, lambda: held_file(conn, "dim_days_" + col) or _DimDays(conn.execute(
        f"SELECT s.date, s.platform, s.city, p.{col}, " + ", ".join(f"TOTAL(s.{c})" for c in SALES_SUMS) + " "
        "FROM fact_sales s JOIN dim_product p ON p.platform = s.platform AND p.variant = s.product "
        "GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4")))


@per_version
def _one_dim_pick(conn, products):
    """("brand" or "category", name, platforms) when the variants are every variant of one brand (or
    one category) on the platforms they are on; else None."""
    marks = ",".join("?" * len(products))
    found = conn.execute(f"SELECT platform, brand, category FROM dim_product WHERE variant IN ({marks})",
                         list(products)).fetchall()
    if len(found) != len(set(products)):
        return None
    plats = sorted({r[0] for r in found})
    pm = ",".join("?" * len(plats))
    for col, i in (("brand", 1), ("category", 2)):
        names = {r[i] for r in found}
        if len(names) == 1:
            name = next(iter(names))
            every = {r[0] for r in conn.execute(f"SELECT variant FROM dim_product WHERE {col} = ? AND platform IN ({pm})",
                                                [name] + plats)}
            if every == set(products):
                return col, name, tuple(plats)
    return None


def _listing_rows(conn):
    key = ("listing_rows", _data_version(conn))
    return _single_flight(_FULL, FULL_HELD, key, lambda: held_file(conn, "listing_rows") or _ListingRows(conn.execute(
        "SELECT date, platform, city, brand, category, listing_sum, listing_count, COALESCE(category_size_sp, 0) "
        "FROM fact_listing ORDER BY date, platform, city, brand, category")))


class GroupBy:
    """A grouping that depends on one part of the row key only, so it is worked out once per
    distinct city, date, or date and platform, not once per row. Called like any key function."""
    __slots__ = ("on", "fn")

    def __init__(self, on, fn):
        self.on, self.fn = on, fn

    def __call__(self, d, p, c):
        return self.fn(c) if self.on == "city" else self.fn(d) if self.on == "date" else self.fn(d, p)


def _data_version(conn):
    """The database file and its data_version: a new load or another file never reuses a cube."""
    row = conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()
    return (conn.execute("PRAGMA database_list").fetchone()[2], row[0] if row else "0")


# ---- the held tables, ready made (scripts/build_online_data.py) ----
# Online the app starts often and on a small machine, so these tables come from files next to the
# database instead of being worked out. A file of another data version is not used.
HELD_DIR = None         # set by create_app from Config.held_dir


def _held_dir(conn):
    if HELD_DIR:
        return Path(HELD_DIR)
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    return Path(path).parent / "held" if path else None


def held_file(conn, name):
    """The ready made table, or None when there is no file for this data."""
    folder = _held_dir(conn)
    path = folder / f"{name}.npz" if folder else None
    if path is None or not path.exists():
        return None
    with np.load(path, allow_pickle=False) as z:
        if str(z["version"]) != _data_version(conn)[1]:
            return None
        got = {k[2:]: (z[k].tolist() if k[0] == "l" else int(z[k]) if k[0] == "n" else z[k]) for k in z.files if k not in ("version", "kind")}
        kind = str(z["kind"])
    if kind == "dict":
        got["code"] = {k: {v: i for i, v in enumerate(got[k])} for k in ("dv", "pv", "vv")}
        return got
    cls = {c.__name__: c for c in (_Part, _ListingRows, _DimDays)}[kind]
    out = cls.__new__(cls)
    for k, v in got.items():
        setattr(out, k, v)
    if cls is not _ListingRows:
        for k in ("p", "c") + (("k",) if cls is _DimDays else ()):
            setattr(out, k + "idx", {v: i for i, v in enumerate(getattr(out, k + "v"))})
    if cls is _Part:
        out._keys = None
    return out


def save_held(conn, folder):
    """Write every held table (after warm) to folder, for held_file."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    version = _data_version(conn)
    for key, table in list(_FULL.items()):
        if key[1] != version:
            continue
        name = "listing_rows" if key[0] == "listing_rows" else key[0] + "_" + key[2] if key[0] == "dim_days" else key[2]
        items = table if isinstance(table, dict) else {k: getattr(table, k) for k in (getattr(type(table), "__slots__", None) or vars(table))}
        out = {"version": np.array(version[1]), "kind": np.array("dict" if isinstance(table, dict) else type(table).__name__)}
        for k, v in items.items():
            if isinstance(v, np.ndarray):
                out["a_" + k] = v
            elif isinstance(v, list):
                out["l_" + k] = np.array(v, dtype=str)
            elif isinstance(v, int):
                out["n_" + k] = np.array(v)
        np.savez_compressed(folder / f"{name}.npz", **out)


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
        _ANSWERS.clear()
        _FULL.clear()


# The day rollups, whole, in memory as arrays in key order: one read per data load. A cube with no
# product pick is then a slice of these, whatever its dates, so a click costs the same with 3 months
# of data or 12.
_FULL = collections.OrderedDict()
ROLLUPS_HELD = {"rollup_sales_day": ", ".join(SALES_SUMS), "rollup_listing_day": "listing_sum, listing_count",
                "rollup_size_day": "category_size_sp"}


FULL_HELD = 14     # entries of _FULL: three rollups, listing rows, brand and category days, variant days (x2 versions)
WARMERS = []       # more tables to read into memory after a load (registered by api/insights.py)


def _full(conn, table):
    cols = ROLLUPS_HELD[table]
    key = ("full", _data_version(conn), table)
    
    def build():
        got = held_file(conn, table)
        return got if got is not None else _Part.read(conn.execute(
            f"SELECT date, platform, city, {cols} FROM {table} ORDER BY date, platform, city"), cols.count(",") + 1)
    return _single_flight(_FULL, FULL_HELD, key, build)


def warm(conn):
    """Read the day rollups into memory now (after a data load), so the first click does not wait."""
    for table in ROLLUPS_HELD:
        _full(conn, table)
    _listing_rows(conn)
    _dim_days(conn, "brand")
    _dim_days(conn, "category")
    for fn in WARMERS:
        fn(conn)


def _build_cube(conn, f):
    dates = [f.date_from, f.date_to]
    sums = ", ".join(f"TOTAL(s.{c})" for c in SALES_SUMS)
    if f.products is None:
        sales = _full(conn, "rollup_sales_day").between(*dates)
        sizes = _full(conn, "rollup_size_day").between(*dates)
    else:
        sales, sizes = [], []
        if f.products:
            prods = list(f.products)
            marks = ",".join("?" * len(prods))
            by_variant = is_estimate(conn, f, None)
            if by_variant:
                rows = {tuple(r[:3]): list(r[3:]) for r in conn.execute(
                    f"SELECT s.date, s.platform, s.city, {sums} FROM fact_sales s "
                    f"WHERE s.date BETWEEN ? AND ? AND s.product IN ({marks}) GROUP BY 1, 2, 3", dates + prods)}
            else:
                one = _one_dim_pick(conn, tuple(sorted(f.products)))
                if one:     # one whole brand or category: its rows held in memory (_DimDays), the same totals
                    rows = None
                    sales = _dim_days(conn, one[0]).picked(one[1], one[2], *dates)
                else:
                    rows = {tuple(r[:3]): list(r[3:]) for r in conn.execute(
                        f"SELECT s.date, s.platform, s.city, {sums} FROM fact_sales s "
                        f"WHERE s.date BETWEEN ? AND ? AND s.product IN ({marks}) GROUP BY 1, 2, 3", dates + prods)}
            if by_variant:
                # Single variants picked: their listing in every city where they are listed, sold or
                # not, and the category size of those cities (the Excel rule for one SKU).
                li = SALES_SUMS.index("listing_sum")
                for d, p, c, ls, lc in conn.execute(
                        "SELECT date, platform, city, TOTAL(listing_sum), TOTAL(listing_count) FROM fact_listed "
                        f"WHERE date BETWEEN ? AND ? AND product IN ({marks}) GROUP BY 1, 2, 3", dates + prods):
                    row = rows.setdefault((d, p, c), [0.0] * SUMS)
                    row[li] += ls
                    row[li + 1] += lc
                keys_sql = ("SELECT t.date, t.platform, t.city, p.category FROM {t} t JOIN dim_product p "
                            "ON p.platform = t.platform AND p.variant = t.product "
                            f"WHERE t.date BETWEEN ? AND ? AND t.product IN ({marks})")
                keys_sql = keys_sql.format(t="fact_sales") + " UNION " + keys_sql.format(t="fact_listed")
                key_params = dates + prods + dates + prods
            elif f.brands is not None or f.categories is not None:
                # Whole brand x category groups picked: every city where those groups are listed.
                keys_sql = "groups"
            else:
                keys_sql = None
            if keys_sql is None:
                sizes = _full(conn, "rollup_size_day").between(*dates)
            elif keys_sql == "groups":
                sizes = _picked_groups(conn, f)[1]
            else:
                sizes = conn.execute(
                    f"WITH k AS ({keys_sql}) SELECT z.date, z.platform, z.city, TOTAL(z.category_size_sp) FROM k "
                    "JOIN fact_size z ON z.date = k.date AND z.platform = k.platform AND z.city = k.city "
                    "AND z.category = k.category GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", key_params).fetchall()
            if rows is not None:
                sales = [k + tuple(v) for k, v in sorted(rows.items())]
    if f.products is not None and (f.brands is not None or f.categories is not None):
        listing = _picked_groups(conn, f)[0]
    else:
        listing = _full(conn, "rollup_listing_day").between(*dates)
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

    The rows are added up with numpy in cube order (bincount adds in row order, starting from 0),
    so every total is the same number, to the last digit, as adding the rows one by one in Python.
    """
    sales_p, listing_p, sizes_p = cb.arrays()
    sales, cities = {}, {}
    rows = sales_p.kept(f.platforms, f.cities)
    gid, names = sales_p.groups(rows, key)
    if names:
        vals = sales_p.vals[rows]
        sums = np.column_stack([np.bincount(gid, weights=vals[:, i], minlength=len(names)) for i in range(SUMS)])
        sold = vals[:, 2] > 0
        nc = max(len(sales_p.cv), 1)
        pairs = np.unique(gid[sold] * nc + sales_p.c[rows][sold])
        n_cities = np.bincount(pairs // nc, minlength=len(names))
        for j, g in enumerate(names):
            sales[g] = sums[j].tolist()
            cities[g] = int(n_cities[j])
    listing, sizes = {}, {}
    for part, out in ((listing_p, listing), (sizes_p, sizes)):
        rows = part.kept(f.platforms, f.cities)
        gid, names = part.groups(rows, key)
        if names:
            vals = part.vals[rows]
            sums = np.column_stack([np.bincount(gid, weights=vals[:, i], minlength=len(names))
                                    for i in range(vals.shape[1])])
            for j, g in enumerate(names):
                out[g] = tuple(sums[j].tolist()) if part is listing_p else sums[j, 0].item()
    out = {}
    for g in (list(sales) if keys == "sales" else keys):
        t = empty_totals()
        if g in sales:
            t.update(zip(SALES_SUMS, sales[g]))
            t["cities_where_sold"] = cities[g]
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
    """HUFT units in the same dates, platforms and cities, all products (share of units).
    The Excel divides a SKU's units by all HUFT units on that platform in the same city."""
    parts, params = _where(with_(f, products=None), "s")
    return {k: v[0] for k, v in _select(conn, "rollup_sales_day", "s", by, ["TOTAL(s.units)"], parts, params).items()}


def _first_seen(cb, f, pos):
    """Where each group first appears in the row order the page uses (date, platform, city), to
    break ties the way a stable sort over those rows does. pos: 1 = platform, 2 = city.
    That is the smallest (date, platform, city) of the group's sales rows."""
    t = cb.sales
    rows = t.kept(f.platforms, f.cities)
    if not len(rows):
        return {}
    n_p, n_c = max(len(t.pv), 1), max(len(t.cv), 1)
    lex = (t.d[rows] * n_p + t.p[rows]) * n_c + t.c[rows]       # codes are in sorted order, so this sorts as the text
    grp = (t.p if pos == 1 else t.c)[rows]
    order = np.lexsort((lex, grp))
    first = order[np.r_[True, grp[order][1:] != grp[order][:-1]]]
    names = t.pv if pos == 1 else t.cv
    return {names[grp[i]]: (t.dv[t.d[rows[i]]], t.pv[t.p[rows[i]]], t.cv[t.c[rows[i]]]) for i in first.tolist()}


ALL = lambda d, p, c: ()          # noqa: E731
BY_PLATFORM = lambda d, p, c: p   # noqa: E731
BY_CITY = lambda d, p, c: c       # noqa: E731


def _with_share(m, base):
    m["share_of_units_pct"] = ratio(m["units_sold"], base, 100)
    return m


# ---------------------------------------------------------------- page-level answers
@per_version
def top_line(conn, f):
    f = normalise(conn, f)
    t = group_totals(cube(conn, f), f, ALL, keys=[()], estimate=is_estimate(conn, f, f.platforms))[()]
    return _with_share(metrics_from_totals(t), _units_base(conn, f).get((), 0))


@per_version
def top_lines_by_platform(conn, f, platforms):
    """topLine for each platform on its own (app.js perPlatform)."""
    f = normalise(conn, f)
    g = with_(f, platforms=platforms)
    est = {p: is_estimate(conn, f, (p,)) for p in platforms}
    totals = group_totals(cube(conn, f), g, BY_PLATFORM, keys=list(platforms), estimate=lambda p: est[p])
    base = _units_base(conn, g, ("platform",))
    return {p: _with_share(metrics_from_totals(totals[p]), base.get((p,), 0)) for p in platforms}


@per_version
def top_lines_by(conn, f, key, keys):
    """topLine with cities narrowed to one region or one city per key (cities in f still apply)."""
    f = normalise(conn, f)
    if key == "region":
        region = dict(conn.execute("SELECT city, region FROM dim_city"))
        keyfn = GroupBy("city", lambda c: region.get(c) or "Other")
    else:
        keyfn = BY_CITY
    totals = group_totals(cube(conn, f), f, keyfn, keys=list(keys), estimate=is_estimate(conn, f, f.platforms))
    # Share of units: over all HUFT units in the same cities as each key (all products).
    every = with_(f, products=None, brands=None, categories=None)
    base = group_totals(cube(conn, every), every, keyfn, keys=list(keys))
    return {k: _with_share(metrics_from_totals(totals[k]), base[k]["units"]) for k in keys}


@per_version
def platform_table(conn, f):
    f = normalise(conn, f)
    cb = cube(conn, f)
    totals = group_totals(cb, f, BY_PLATFORM, estimate=is_estimate(conn, f, f.platforms))
    all_units = sum(t["units"] for t in totals.values())
    seen = _first_seen(cb, f, 1)
    out = []
    for p, t in totals.items():
        if t["units"] <= 0 and not t["net_sales"]:
            continue  # only listed there, nothing sold (fact_sales keeps listed cities)
        m = metrics_from_totals(t)
        m["platform"] = p
        m["share_of_units_pct"] = ratio(m["units_sold"], all_units, 100)
        out.append(m)
    out.sort(key=lambda m: (-m["net_sales"], seen[m["platform"]]))
    return out


@per_version
def city_table(conn, f):
    f = normalise(conn, f)
    cb = cube(conn, f)
    totals = group_totals(cb, f, BY_CITY, estimate=is_estimate(conn, f, f.platforms))
    all_net = sum(t["net_sales"] for t in totals.values())
    t = cb.sales
    rows = t.kept(f.platforms, f.cities)
    rows = rows[t.vals[rows, 2] > 0]
    plats = collections.defaultdict(set)
    for c, p in set(zip(t.c[rows].tolist(), t.p[rows].tolist())):
        plats[t.cv[c]].add(t.pv[p])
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


@per_version
def region_totals(conn, f):
    f = normalise(conn, f)
    region = dict(conn.execute("SELECT city, region FROM dim_city"))
    totals = group_totals(cube(conn, f), f, GroupBy("city", lambda c: region.get(c) or "Other"))
    out = [{"region": r, "net": totals[r]["net_sales"], "units": totals[r]["units"],
            "cities": totals[r]["cities_where_sold"]} for r in REGION_ORDER if r in totals and totals[r]["net_sales"] > 0]
    out.sort(key=lambda x: -x["net"])
    return out


def regions_of_cities(conn, cities):
    """Region per city, 'Other' when the city has no row in dim_city."""
    known = dict(conn.execute("SELECT city, region FROM dim_city"))
    return {c: known.get(c) or "Other" for c in cities}


@per_version
def all_cities(conn):
    out = set()
    have = tables(conn)
    for table in ("rollup_sales_day", "rollup_listing_day", "fact_supply", "fact_stock"):
        if table in have:    # fact_stock is new (27 Dec 2026): an older database has none until its next fill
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
    day_key = lambda d: bucket.get(d) or bucket.setdefault(d, calendar_of(d, grain)["key"])  # noqa: E731
    keyfn = GroupBy("date", day_key)
    keys = [p["key"] for p in ps]
    picked = [p for p in PLATFORM_ORDER if f.platforms is None or p in f.platforms]
    top = group_totals(cb, g, keyfn, keys=keys, estimate=is_estimate(conn, f, f.platforms))
    base = _units_base(conn, g, (grain,))
    est = {p: is_estimate(conn, f, (p,)) for p in picked}
    per = group_totals(cb, with_(g, platforms=picked), GroupBy("date_platform", lambda d, p: (day_key(d), p)),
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


# ---------------------------------------------------------------- stock (27 Dec 2026)
# Stock in hand from the platforms' inventory files (pipeline/stock.py), one file a day. A platform's
# stock is the file of the last day it has on or before the picked end date. Days of cover is that
# stock over the average units sold a day in the 7 days up to that day (fewer when the data has
# fewer), on the same platform and in the cities that hold the stock. Stock follows the platform and
# city filters, not the product filter (the stock files carry no brand or category for every row).
STOCK_SUMS = ("stock_units", "stock_lines", "oos_lines", "open_po_units", "warehouses")
COVER_DAYS = 7


@per_version
def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


@per_version
def stock_platforms(conn):
    if "fact_stock" not in tables(conn):   # a database filled before 27 Dec 2026, until its next fill
        return []
    have = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM fact_stock")}
    return [p for p in PLATFORM_ORDER if p in have]


@per_version
def stock_dates(conn):
    if "fact_stock" not in tables(conn):
        return []
    return [r[0] for r in conn.execute("SELECT DISTINCT date FROM fact_stock ORDER BY date")]


@per_version
def _stock_rows(conn, f):
    """{platform: {"day": d, "cities": {city: totals with sold and sold_days}}} for the picked platforms."""
    out = {}
    for p in stock_platforms(conn):
        if f.platforms is not None and p not in f.platforms:
            continue
        row = conn.execute("SELECT MAX(date) FROM fact_stock WHERE platform=? AND date<=?", (p, f.date_to)).fetchone()
        day = row[0] if row else None
        if day is None:
            continue
        parts, params = ["s.platform=?", "s.date=?"], [p, day]
        _in("s.city", f.cities, parts, params)
        cities = {}
        for r in conn.execute(f"SELECT s.city, {', '.join('s.' + c for c in STOCK_SUMS)} FROM fact_stock s "
                              f"WHERE {' AND '.join(parts)}", params):
            cities[r[0]] = dict(zip(STOCK_SUMS, (int(x or 0) for x in r[1:])))
        if not cities:
            continue
        start = (_d(day) - datetime.timedelta(days=COVER_DAYS - 1)).isoformat()
        names = sorted(cities)
        marks = ",".join("?" * len(names))
        n_days = conn.execute("SELECT COUNT(DISTINCT date) FROM rollup_sales_day WHERE platform=? AND date BETWEEN ? AND ?",
                              (p, start, day)).fetchone()[0] or 0
        sold = dict(conn.execute(f"SELECT city, TOTAL(units) FROM rollup_sales_day WHERE platform=? AND date BETWEEN ? AND ? "
                                 f"AND city IN ({marks}) GROUP BY city", [p, start, day] + names).fetchall())
        for c, t in cities.items():
            t["sold"] = float(sold.get(c, 0.0))
            t["sold_days"] = int(n_days)
        out[p] = {"day": day, "cities": cities}
    return out


def _zero_stock():
    return dict({c: 0 for c in STOCK_SUMS}, daily_sold=0.0)


def _add_stock(acc, t):
    for c in STOCK_SUMS:
        acc[c] += t[c]
    acc["daily_sold"] += (t["sold"] / t["sold_days"]) if t["sold_days"] else 0.0
    return acc


def stock_metrics_from_totals(t):
    return {
        "stock_units": t["stock_units"],
        "days_of_cover": ratio(t["stock_units"], t["daily_sold"]) if t["daily_sold"] else None,
        "oos_lines_pct": ratio(t["oos_lines"], t["stock_lines"], 100),
        "oos_lines": t["oos_lines"],
        "stock_lines": t["stock_lines"],
        "open_po_units": t["open_po_units"],
        "warehouses": t["warehouses"],
        "daily_units_sold": t["daily_sold"],
    }


def stock_groups(conn, f, key=None):
    """Stock totals for the whole pick (key None), or by "platform", "city" or "region"."""
    rows = _stock_rows(conn, f)
    region = regions_of_cities(conn, {c for v in rows.values() for c in v["cities"]}) if key == "region" else {}
    out = {}
    for p, v in rows.items():
        for c, t in v["cities"].items():
            k = None if key is None else p if key == "platform" else c if key == "city" else region[c]
            _add_stock(out.setdefault(k, _zero_stock()), t)
    return out


def stock_top_line(conn, f):
    return stock_metrics_from_totals(stock_groups(conn, f).get(None, _zero_stock()))


def stock_by(conn, f, key, keys):
    groups = stock_groups(conn, f, key)
    return {k: stock_metrics_from_totals(groups.get(k, _zero_stock())) for k in keys}


def stock_days(conn, f):
    return {p: v["day"] for p, v in _stock_rows(conn, f).items()}


def stock_city_table(conn, f):
    rows = _stock_rows(conn, f)
    plats = {}
    for p, v in rows.items():
        for c in v["cities"]:
            plats.setdefault(c, set()).add(p)
    out = []
    for c, t in stock_groups(conn, f, "city").items():
        m = stock_metrics_from_totals(t)
        m["city"] = c
        m["platforms"] = [p for p in PLATFORM_ORDER if p in plats.get(c, ())]
        out.append(m)
    out.sort(key=lambda m: (-m["stock_units"], m["city"]))
    return out
