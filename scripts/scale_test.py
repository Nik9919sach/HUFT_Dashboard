"""Speed test on the server: how long each Home and Trends click takes on 3 months of data.

    # On Nikhil's PC, from the real 90-day database (never changed, it is only read):
    python -m scripts.scale_test --source D:/HUFT_data/huft.db --out D:/HUFT_data/scale

    # Anywhere, with made-up numbers of the same size (no client data):
    python -m scripts.scale_test --synthetic --out scale_out

    # Later, to see whether speed holds as months pile up:
    python -m scripts.scale_test --source D:/HUFT_data/huft.db --months 3 6 12 --out D:/HUFT_data/scale

With one size, a click passes when its slowest call is under CALL_BUDGET_MS.
With several sizes it also checks growth, as below.

For each size it builds a separate database (the source days repeated with later dates, so
6 months = the 90 days twice, 12 months = four times), then times the same clicks on each:
the calls Home and Trends send for one filter change, run in-process against the real API code.

With several sizes, it passes when every fixed-window click (one day, a week, 30 days, one platform, one city, one
brand) at the largest size is within GROWTH_LIMIT of the smallest size. Clicks over all dates are
reported too: those are expected to grow until the weekly and monthly totals are added.

Writes <out>/scale-report.json and prints a table.
"""
import argparse
import datetime as dt
import json
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.fernet import Fernet  # noqa: E402

from api import db as dbmod  # noqa: E402
from api import loader, metrics as M, widgets as W  # noqa: E402
from api.app import create_app  # noqa: E402
from api.auth import store  # noqa: E402
from api.config import Config  # noqa: E402

CALL_BUDGET_MS = 150       # each widget answer, from the design doc
GROWTH_LIMIT = 1.20          # 12 months may be at most 20% slower than 3 months on a fixed window
RUNS = 3                     # each click is timed this many times; the median is kept
HOME_CALLS = list(W.HOME)    # every Home widget
TRENDS_SALES = ["net_sales", "cities_where_sold", "aov", "asp", "atq", "units_sold", "gmv_mrp",
                "discount_pct", "platform_mix"]                       # site/trends.js SALES_NOW
TRENDS_AVAIL = ["weighted_osa_pct", "out_of_stock_pct", "ds_listing_pct"]
TRENDS_SUPPLY = ["units_ordered", "grn_fill_rate_pct", "units_lost"]


# ------------------------------------------------------------------ building the databases
PLATFORMS = {"Blinkit": (344, 294), "Zepto": (78, 175), "Instamart": (134, 126)}  # cities, HUFT variants
BRANDS = ["Brand A", "Brand B", "Brand C", "Brand D", "Brand E", "Brand F"]
CATEGORIES = ["Dog Treats", "Fresh Dog Food", "Wet Cat Food", "Dry Dog Food", "Cat Treats", "Grooming",
              "Toys", "Accessories"]
REGIONS = ["North", "South", "East", "West", "Central"]


def _synthetic_base(path, days=7, seed=7):
    """A made-up database shaped like the real one: about 6,000 sales rows, 11,000 listing rows
    and 1,500 category size rows a day. Numbers are random, never client data."""
    rnd = random.Random(seed)
    conn = dbmod.open_data_rw(str(path))
    dbmod.init_data_schema(conn)
    products, cities = [], set()
    for plat, (n_city, n_var) in PLATFORMS.items():
        for v in range(n_var):
            products.append((plat, f"{plat[0]}{v}", BRANDS[v % len(BRANDS)], CATEGORIES[v % len(CATEGORIES)]))
        cities |= {f"City {i:03d}" for i in range(n_city)}
    start = dt.date(2026, 10, 1)
    for d in range(days):
        day = (start + dt.timedelta(days=d)).isoformat()
        sales, listing, sizes = [], [], {}
        for plat, (n_city, n_var) in PLATFORMS.items():
            plist = [p for p in products if p[0] == plat]
            share = {"Blinkit": 0.04, "Zepto": 0.045, "Instamart": 0.013}[plat]
            for c in range(n_city):
                city = f"City {c:03d}"
                for _, var, brand, cat in plist:
                    if rnd.random() < share:
                        units = rnd.randint(1, 6)
                        mrp = rnd.choice([99, 149, 249, 399, 649])
                        sp = mrp * (1 - rnd.uniform(0.05, 0.3))
                        osa = rnd.uniform(40, 100)
                        sales.append((day, plat, city, var, units * mrp, round(units * sp, 2), units,
                                      round(units * 0.8, 2), round(osa * units, 2), units, osa, 1))
                        sizes[(day, plat, city, cat)] = sizes.get((day, plat, city, cat), 0) + rnd.uniform(500, 5000)
                for brand in BRANDS[:3 if plat == "Blinkit" else 2]:
                    for cat in CATEGORIES[:5 if plat == "Blinkit" else 4]:
                        n = rnd.randint(1, 20)
                        listing.append((day, plat, city, brand, cat, round(n * rnd.uniform(20, 95), 2), n,
                                        round(rnd.uniform(500, 5000), 2)))
        loader.replace_day(conn, "fact_sales", day, sales)
        loader.replace_day(conn, "fact_listing", day, listing)
        loader.replace_day(conn, "fact_size", day, [k + (round(v, 2),) for k, v in sizes.items()])
        loader.replace_day(conn, "fact_supply", day, [
            (day, plat, f"City {c:03d}", 1, rnd.randint(1, 30), u := rnd.randint(50, 900), u, int(u * 0.85),
             u, int(u * 0.85), u - int(u * 0.85), rnd.uniform(1, 6) * 3, 3)
            for plat in ("Zepto", "Instamart") for c in range(20)])
    conn.executemany("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                     "VALUES(?,?,?,?,?,?,?,?)", [(p, v, v, b, c, "Variant " + v, "1 kg", b + "|" + c)   # a group is one brand x category, as in the real files
                                                for p, v, b, c in products])
    conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)",
                     [(c, f"State {i % 28}", REGIONS[i % len(REGIONS)]) for i, c in enumerate(sorted(cities))])
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('data_version','1')")
    conn.commit()
    conn.close()


def _shift(iso, days):
    return (dt.date.fromisoformat(iso[:10]) + dt.timedelta(days=days)).isoformat()


def _grow(path, target_days):
    """Repeat the days already in the database, with later dates, until it holds target_days."""
    conn = dbmod.open_data_rw(str(path))
    days = [r[0] for r in conn.execute("SELECT DISTINCT date FROM fact_sales ORDER BY date")]
    n, first = len(days), dt.date.fromisoformat(days[0])
    span = (dt.date.fromisoformat(days[-1]) - first).days + 1
    supply_days = [r[0] for r in conn.execute("SELECT DISTINCT po_date FROM fact_supply ORDER BY po_date")]
    copies = 1
    while n * copies < target_days:
        off = span * copies
        for table in ("fact_sales", "fact_listing", "fact_size"):
            day_col, cols = loader.TABLES[table]
            for day in days:
                if n * copies + days.index(day) >= target_days:
                    break
                rows = [(_shift(r[0], off),) + tuple(r[1:]) for r in
                        conn.execute(f"SELECT {','.join(cols)} FROM {table} WHERE {day_col}=?", (day,))]
                loader.replace_day(conn, table, _shift(day, off), rows)
        _, cols = loader.TABLES["fact_supply"]
        for day in supply_days:
            rows = [(_shift(r[0], off),) + tuple(r[1:]) for r in
                    conn.execute(f"SELECT {','.join(cols)} FROM fact_supply WHERE po_date=?", (day,))]
            loader.replace_day(conn, "fact_supply", _shift(day, off), rows)
        copies += 1
    conn.execute("PRAGMA optimize")
    conn.close()


def build_sizes(base, months, out):
    """One database per size: <out>/huft_<m>m.db. base is a database with the starting days."""
    out.mkdir(parents=True, exist_ok=True)
    made = {}
    for m in months:
        target = round(m * 30.4)
        p = out / f"huft_{m}m.db"
        if p.exists():
            p.unlink()
        shutil.copyfile(base, p)
        t = time.perf_counter()
        _grow(p, target)
        c = sqlite3.connect(p)
        made[m] = {"path": str(p), "days": c.execute("SELECT COUNT(DISTINCT date) FROM rollup_sales_day").fetchone()[0],
                   "sales_rows": c.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0],
                   "mb": round(p.stat().st_size / 1e6, 1), "build_s": round(time.perf_counter() - t, 1)}
        c.close()
        print(f"  {m:>2} months: {made[m]['days']} days, {made[m]['sales_rows']:,} sales rows, "
              f"{made[m]['mb']} MB, built in {made[m]['build_s']} s")
    return made


# ------------------------------------------------------------------ timing the clicks
def _client(db_path, tmp):
    cfg = Config(data_db=str(db_path), auth_db=str(Path(tmp) / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, rate_per_min=10 ** 9)
    app = create_app(cfg)
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "scale", "scale-test-password", role="admin", now=time.time())
    conn.close()
    c = app.test_client()
    r = c.post("/api/v1/auth/login", json={"username": "scale", "password": "scale-test-password"})
    assert r.status_code == 200, r.get_json()
    c.h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}
    return c


def _clicks(conn):
    last = conn.execute("SELECT MAX(date) FROM rollup_sales_day").fetchone()[0]
    first = conn.execute("SELECT MIN(date) FROM rollup_sales_day").fetchone()[0]
    city = conn.execute("SELECT city FROM rollup_sales_day WHERE date=? GROUP BY city ORDER BY TOTAL(net_sales) DESC "
                        "LIMIT 1", (last,)).fetchone()[0]
    brand = conn.execute("SELECT brand FROM dim_product GROUP BY brand ORDER BY COUNT(*) DESC LIMIT 1").fetchone()[0]
    products = [r[0] for r in conn.execute("SELECT variant FROM dim_product WHERE brand=?", (brand,))]
    back = lambda n: _shift(last, -(n - 1))  # noqa: E731
    base = {"platforms": None, "cities": None, "brands": None, "categories": None, "products": None}
    win = lambda n, **kw: dict(base, **{"from": back(n), "to": last}, **kw)  # noqa: E731
    return [  # name, page, body, fixed window (should not grow with history)
        ("Home, latest day", "home", win(1), True),
        ("Home, last 7 days", "home", win(7), True),
        ("Home, last 30 days", "home", win(30), True),
        ("Home, last 30 days, Zepto", "home", win(30, platforms=["Zepto"]), True),
        ("Home, last 30 days, top city", "home", win(30, cities=[city]), True),
        ("Home, last 30 days, one brand", "home", win(30, brands=[brand], products=products), True),
        ("Home, all dates", "home", dict(base, **{"from": first, "to": last}), False),
        ("Trends, daily, last 30 days", "trends", dict(win(30), grain="day"), True),
        ("Trends, weekly, last 90 days", "trends", dict(win(90), grain="week"), True),
        ("Trends, daily, all dates", "trends", dict(base, **{"from": first, "to": last}, grain="day"), False),
        ("Trends, monthly, all dates", "trends", dict(base, **{"from": first, "to": last}, grain="month"), False),
    ]


def _calls(page):
    if page == "home":
        return [f"/api/v1/home/{p}" for p in HOME_CALLS]
    return ([f"/api/v1/trends/sales/{m}" for m in TRENDS_SALES] + [f"/api/v1/trends/availability/{m}" for m in TRENDS_AVAIL]
            + [f"/api/v1/trends/supply/{m}" for m in TRENDS_SUPPLY] + ["/api/v1/trends/coverage", "/api/v1/trends/insights"])


def _batch_click(c, page, body):
    """The click as the page sends it: one /batch call. Returns ms."""
    t = time.perf_counter()
    r = c.post("/api/v1/batch", json={"calls": [{"path": u[len("/api/v1"):], "body": body} for u in _calls(page)]},
               headers=c.h)
    ms = (time.perf_counter() - t) * 1000
    bad = [x for x in r.get_json()["data"]["results"] if not x["ok"]] if r.status_code == 200 else [r.status_code]
    if bad:
        raise RuntimeError(f"batch answered {bad[:2]}")
    return ms


def _one_click(c, page, body):
    """Every call of one click, in turn. Returns total ms and the slowest call."""
    per = {}
    t0 = time.perf_counter()
    for url in _calls(page):
        t = time.perf_counter()
        r = c.post(url, json=body, headers=c.h)
        per[url] = (time.perf_counter() - t) * 1000
        if r.status_code != 200:
            raise RuntimeError(f"{url} answered {r.status_code}: {r.get_data(as_text=True)[:200]}")
    total = (time.perf_counter() - t0) * 1000
    slow = max(per, key=per.get)
    return total, slow, per[slow]


def time_size(db_path):
    with tempfile.TemporaryDirectory() as tmp:
        c = _client(db_path, tmp)
        conn = sqlite3.connect(db_path)
        clicks = _clicks(conn)
        conn.close()
        # meta calls the page makes on open
        t = time.perf_counter()
        for name in ("platforms", "dates", "locations", "products"):
            assert c.get(f"/api/v1/meta/{name}", headers=c.h).status_code == 200
        meta_ms = (time.perf_counter() - t) * 1000
        # what the service does once after each data load: read the day totals into memory
        M.clear_cache()
        conn = dbmod.open_data_ro(str(db_path))
        t = time.perf_counter()
        M.warm(conn)
        warm_ms = (time.perf_counter() - t) * 1000
        out = {"meta_first_open_ms": round(meta_ms, 1), "warm_after_load_ms": round(warm_ms, 1), "clicks": {}}
        for name, page, body, fixed in clicks:
            cold, warm, slow = [], [], None
            for _ in range(RUNS):
                M.clear_cache()            # first time this filter is clicked (day totals already in memory)
                M.warm(conn)
                total, s_url, s_ms = _one_click(c, page, body)
                cold.append(total)
                slow = (s_url.rsplit("/api/v1/", 1)[1], round(s_ms, 1))
                total, _, _ = _one_click(c, page, body)   # same click again, answers already worked out
                warm.append(total)
            batch = []
            for _ in range(RUNS):
                M.clear_cache()
                M.warm(conn)
                batch.append(_batch_click(c, page, body))
            out["clicks"][name] = {"fixed": fixed, "calls": len(_calls(page)), "cold_ms": round(statistics.median(cold), 1),
                                   "batch_ms": round(statistics.median(batch), 1),
                                   "warm_ms": round(statistics.median(warm), 1), "slowest_call": slow}
        conn.close()
        return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--source", help="a real huft.db to start from (only read, never changed)")
    src.add_argument("--synthetic", action="store_true", help="start from made-up numbers of the real size")
    ap.add_argument("--months", type=int, nargs="+", default=[3])
    ap.add_argument("--out", default=str(ROOT / "scale_out"), help="folder for the test databases and the report")
    ap.add_argument("--reuse", action="store_true", help="time the databases already in --out, do not rebuild")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print("Building the test databases")
    if args.reuse:
        made = {m: {"path": str(out / f"huft_{m}m.db")} for m in args.months}
    else:
        base = out / "base.db"
        if args.synthetic:
            if base.exists():
                base.unlink()
            _synthetic_base(base)
        else:
            if Path(args.source).resolve() == base.resolve():
                sys.exit("--out must not hold the source database")
            shutil.copyfile(args.source, base)
        made = build_sizes(base, args.months, out)

    report = {"made": made, "sizes": {}, "growth_limit": GROWTH_LIMIT}
    for m in args.months:
        print(f"Timing {m} months")
        report["sizes"][m] = time_size(made[m]["path"])

    small, big = min(args.months), max(args.months)
    names = list(report["sizes"][small]["clicks"])
    w = max(len(n) for n in names)
    head = "".join(f"{str(m) + ' mo':>10}" for m in args.months)
    print(f"\nFirst time a filter is clicked, all calls of the click one after another, ms (server only)\n"
          f"{'Click'.ljust(w)}{head}  Growth  Slowest call (ms)  As one batch (ms)  Result")
    fails = 0
    for n in names:
        row = [report["sizes"][m]["clicks"][n]["cold_ms"] for m in args.months]
        growth = row[-1] / row[0] if row[0] else 0
        fixed = report["sizes"][small]["clicks"][n]["fixed"]
        slow_ms = report["sizes"][big]["clicks"][n]["slowest_call"][1]
        ok = slow_ms <= CALL_BUDGET_MS and (small == big or not fixed or growth <= GROWTH_LIMIT)
        res = "PASS" if ok else "FAIL"
        fails += res == "FAIL"
        b_ms = report["sizes"][big]["clicks"][n]["batch_ms"]
        print(n.ljust(w) + "".join(f"{v:>10.0f}" for v in row) + f"  {growth:>5.2f}x  {slow_ms:>17.0f}  {b_ms:>17.0f}  {res}")
    print("Read data into memory after a load, ms".ljust(w) + "".join(
        f"{report['sizes'][m]['warm_after_load_ms']:>10.0f}" for m in args.months))
    print("Page open (meta calls), ms".ljust(w) + "".join(f"{report['sizes'][m]['meta_first_open_ms']:>10.0f}"
                                                         for m in args.months))
    report["fails"] = fails
    (out / "scale-report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\n{'Every click is within budget.' if not fails else f'{fails} clicks are over budget.'} "
          f"Report: {out / 'scale-report.json'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
