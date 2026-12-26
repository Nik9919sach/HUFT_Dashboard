"""Maths check for the 90 days: the dashboard against sums worked out straight from the raw files.

    python -m scripts.check_90_days --days-dir "G:/My Drive/HUFT_Generated_Data" --db D:/HUFT_data/huft.db

--days-dir holds one folder per day (2026-10-01/, 2026-10-02/, ...), as the generator writes them.
--db is only read. Mismatches go to <out>/check-90-days-mismatches.csv, kept out of Git.

This file does its own sums with plain pandas and shares no code with the pipeline or the API,
so a mistake in either shows up here. It checks:

  1. Every day folder is in the database, and the database has no day without a folder.
  2. GMV at MRP, net sales, units, cities where sold and discount for every day, week, month and
     the whole range: all platforms, each platform, Blinkit with Zepto, the top 3 cities, one brand.
     Money to the paisa, units and cities exactly, discount to 0.01 points.
  3. Trends equals Home: each day, week and month point is the number Home shows for those dates.
  4. Kshitij's approved 1 Oct numbers (tests/golden) still come out, with their rounding.
  5. Rules: net sales never above GMV, whole units, a city on two platforms counted once.
"""
import argparse
import csv
import datetime as dt
import json
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OFFTAKE = ["QC_Offtake_Fact_Blinkit_Dog.csv", "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
           "QC_Offtake_Fact_Zepto.csv", "QC_Offtake_Fact_Instamart.csv"]
MASTER = "QC_Product_Master.csv"
CLIENT_FILE = "QC Category Offtake & Share - All Platforms.csv"   # the client's one sales file (Dec 2026)
RAW_COLS = {"Platform": "platform", "Date": "date", "City": "city", "Product ID": "product",
            "Offtake (MRP)": "gmv", "Offtake (SP)": "net_sales", "Offtake (Qty)": "units"}
KEY = ["platform", "date", "city", "product"]
PLATFORMS = ["Blinkit", "Zepto", "Instamart"]
GOLDEN = ROOT / "tests" / "golden" / "check_numbers_1oct2026.json"
METRICS = ["gmv_mrp", "net_sales", "units_sold", "cities_where_sold", "discount_pct"]
TOL = {"gmv_mrp": 0.01, "net_sales": 0.01, "units_sold": 0, "cities_where_sold": 0, "discount_pct": 0.01}


# ------------------------------------------------------------------ raw side (independent)
def _clean_day(df):
    for c in ("platform", "city", "product"):
        df[c] = df[c].str.strip()
    df["date"] = df["date"].str.strip().str.slice(0, 10)
    return df


def _client_day(path):
    """HUFT rows of the client's one sales file: a row with an Item ID, brand from the row."""
    cols = dict(RAW_COLS, **{"Brand": "brand", "Item ID": "item_id"})
    df = pd.read_csv(path, usecols=list(cols), dtype={"Platform": str, "Date": str, "City": str, "Product ID": str,
                                                      "Brand": str, "Item ID": str}).rename(columns=cols)
    df = df[df["item_id"].fillna("").str.strip() != ""].drop(columns="item_id")
    df["brand"] = df["brand"].fillna("").str.strip()
    return _clean_day(df)


def read_day(folder):
    """HUFT rows of one day folder: platform, date, city, product, brand, gmv, net_sales, units.
    The folder holds the client's one sales file or the old offtake files with the product master."""
    if (folder / CLIENT_FILE).exists():
        day = _client_day(folder / CLIENT_FILE).drop_duplicates(KEY, keep="last")
        for c in ("gmv", "net_sales", "units"):
            day[c] = pd.to_numeric(day[c], errors="coerce").fillna(0.0)
        return day
    if not (folder / MASTER).exists():
        return pd.DataFrame(columns=KEY + ["brand", "gmv", "net_sales", "units"])
    master = pd.read_csv(folder / MASTER, dtype=str)
    own = master[master["Own Brand SKU (has Item ID)"].fillna("").str.strip().str.lower() == "yes"]
    own = own[["Platform", "Product ID", "Brand"]].rename(
        columns={"Platform": "platform", "Product ID": "product", "Brand": "brand"})
    for c in own:
        own[c] = own[c].fillna("").str.strip()
    own = own.drop_duplicates(["platform", "product"])
    parts = []
    for name in OFFTAKE:
        p = folder / name
        if not p.exists():
            continue
        df = pd.read_csv(p, usecols=list(RAW_COLS), dtype={"Platform": str, "Date": str, "City": str,
                                                           "Product ID": str}).rename(columns=RAW_COLS)
        df = _clean_day(df)
        parts.append(df.merge(own, on=["platform", "product"], how="inner"))
    if not parts:
        return pd.DataFrame(columns=KEY + ["brand", "gmv", "net_sales", "units"])
    day = pd.concat(parts, ignore_index=True).drop_duplicates(KEY, keep="last")
    for c in ("gmv", "net_sales", "units"):
        day[c] = pd.to_numeric(day[c], errors="coerce").fillna(0.0)
    return day


def read_all(days_dir, log=print):
    folders = sorted(p for p in Path(days_dir).iterdir() if p.is_dir() and _is_date(p.name))
    frames, t = [], time.perf_counter()
    for i, f in enumerate(folders, 1):
        frames.append(read_day(f))
        if i % 10 == 0 or i == len(folders):
            log(f"  read {i} of {len(folders)} day folders ({time.perf_counter() - t:.0f} s)")
    raw = pd.concat(frames, ignore_index=True) if frames else read_day(Path(tempfile.mkdtemp()))
    return [f.name for f in folders], raw


def _is_date(s):
    try:
        dt.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def expected(raw, date_from, date_to, platforms=None, cities=None, brands=None):
    r = raw[(raw["date"] >= date_from) & (raw["date"] <= date_to)]
    if platforms is not None:
        r = r[r["platform"].isin(platforms)]
    if cities is not None:
        r = r[r["city"].isin(cities)]
    if brands is not None:
        r = r[r["brand"].isin(brands)]
    gmv, net, units = float(r["gmv"].sum()), float(r["net_sales"].sum()), float(r["units"].sum())
    return {"gmv_mrp": gmv, "net_sales": net, "units_sold": units,
            "cities_where_sold": int(r.loc[r["units"] > 0, "city"].nunique()),
            "discount_pct": 100 * (1 - net / gmv) if gmv else None}


# ------------------------------------------------------------------ dashboard side (through the API)
class Api:
    def __init__(self, db_path, tmp):
        from cryptography.fernet import Fernet
        from api import db as dbmod
        from api.app import create_app
        from api.auth import store
        from api.config import Config
        cfg = Config(data_db=str(db_path), auth_db=str(Path(tmp) / "auth.db"), secret_key=Fernet.generate_key(),
                     secure_cookie=False, rate_per_min=10 ** 9)
        conn = dbmod.open_auth(cfg.auth_db)
        store.create_user(conn, "check", "check-90-days-pass", role="admin", now=time.time())
        conn.close()
        self.c = create_app(cfg).test_client()
        r = self.c.post("/api/v1/auth/login", json={"username": "check", "password": "check-90-days-pass"})
        assert r.status_code == 200, r.get_json()
        self.h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}

    def get(self, path):
        r = self.c.get("/api/v1" + path, headers=self.h)
        assert r.status_code == 200, (path, r.get_json())
        return r.get_json()["data"]

    def post(self, path, body):
        r = self.c.post("/api/v1" + path, json=body, headers=self.h)
        assert r.status_code == 200, (path, body, r.get_json())
        return r.get_json()["data"]


def body(date_from, date_to, platforms=None, cities=None, products=None, brands=None, **kw):
    return {"from": date_from, "to": date_to, "platforms": platforms, "cities": cities, "brands": brands,
            "categories": None, "products": products, **kw}


def home_top(api, b):
    return api.post("/home/cards/sales", b)["top"]


# ------------------------------------------------------------------ the checks
def periods(days):
    """(label, from, to) for every day, ISO week and month in the data, and the whole range."""
    out = [("day " + d, d, d) for d in days]
    weeks, months = {}, {}
    for d in days:
        x = dt.date.fromisoformat(d)
        weeks.setdefault(x - dt.timedelta(days=x.weekday()), []).append(d)
        months.setdefault(d[:7], []).append(d)
    out += [("week of " + w.isoformat(), v[0], v[-1]) for w, v in sorted(weeks.items())]
    out += [("month " + m, v[0], v[-1]) for m, v in sorted(months.items())]
    out.append(("all dates", days[0], days[-1]))
    return out


def same(metric, want, got):
    if want is None or got is None:
        return want is None and got is None
    return abs(float(want) - float(got)) <= TOL[metric] + 1e-9


class Results:
    def __init__(self):
        self.rows, self.bad = [], []

    def add(self, group, n_ok, n_all, note=""):
        self.rows.append((group, n_ok, n_all, note))

    def compare(self, group, label, want, got, metrics=METRICS):
        ok = True
        for m in metrics:
            if not same(m, want[m], got.get(m)):
                ok = False
                self.bad.append({"check": group, "view": label, "metric": m, "raw_files": want[m], "dashboard": got.get(m)})
        return ok


def run(days_dir, db_path, out_dir, log=print):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = Results()
    log("Reading the raw day folders")
    folders, raw = read_all(days_dir, log)
    with tempfile.TemporaryDirectory() as tmp:
        api = Api(db_path, tmp)

        # 1. coverage
        db_days = api.get("/meta/dates")["sales"]
        missing, extra = sorted(set(folders) - set(db_days)), sorted(set(db_days) - set(folders))
        res.add("1. Every day folder is in the database", len(folders) - len(missing), len(folders),
                f"missing {missing[:5]}" if missing else "")
        res.add("1. No day in the database without a folder", len(db_days) - len(extra), len(db_days),
                f"extra {extra[:5]}" if extra else "")
        days = sorted(set(folders) & set(db_days))
        if not days:
            return res, out_dir
        last = days[-1]
        last30 = [d for d in days if d >= (dt.date.fromisoformat(last) - dt.timedelta(days=29)).isoformat()]

        # 2. numbers against the raw files
        by_city = raw.groupby("city")["net_sales"].sum()
        top = by_city[by_city > 0].sort_values(ascending=False).index[:3].tolist()
        brand = raw.groupby("brand")["net_sales"].sum().sort_values(ascending=False).index[0] if len(raw) else None
        products = [r["product"] for r in api.get("/meta/products")["rows"] if r["brand"] == brand]
        views = [("all platforms", {}), *[(p, {"platforms": [p]}) for p in PLATFORMS],
                 ("Blinkit with Zepto", {"platforms": ["Blinkit", "Zepto"]})]
        n = ok = 0
        for label, d0, d1 in periods(days):
            for vname, kw in views:
                n += 1
                ok += res.compare("2. Totals", f"{label}, {vname}", expected(raw, d0, d1, **kw),
                                  home_top(api, body(d0, d1, **kw)))
        res.add("2. Every day, week, month and all dates, by platform", ok, n)
        n = ok = 0
        for city in top:
            for label, d0, d1 in [("last 30 days", last30[0], last), ("all dates", days[0], last)]:
                n += 1
                ok += res.compare("2. One city", f"{city}, {label}", expected(raw, d0, d1, cities=[city]),
                                  home_top(api, body(d0, d1, cities=[city])))
        if brand:
            for label, d0, d1 in [("latest day", last, last), ("last 30 days", last30[0], last), ("all dates", days[0], last)]:
                n += 1
                ok += res.compare("2. One brand", f"{brand}, {label}", expected(raw, d0, d1, brands=[brand]),
                                  home_top(api, body(d0, d1, products=products, brands=[brand])))
        res.add("2. Top 3 cities and the biggest brand", ok, n)

        # 3. Trends = Home
        n = ok = 0
        for grain in ("day", "week", "month"):
            got = {m: api.post(f"/trends/sales/{m}", body(days[0], last, grain=grain)) for m in METRICS
                   if m != "units_sold"} | {"units_sold": api.post("/trends/sales/units_sold", body(days[0], last, grain=grain))}
            ps = got["net_sales"]["periods"]
            if got["net_sales"]["gated"]:
                res.add(f"3. Trends {grain}ly is shown", 0, 1, "gated: needs more months")
                continue
            for i, p in enumerate(ps):
                n += 1
                home = home_top(api, body(p["from"], p["to"]))
                point = {m: got[m]["all"][i] for m in METRICS}
                ok += res.compare("3. Trends = Home", f"{grain} {p['from']} to {p['to']}", home, point)
        res.add("3. Every Trends point equals Home for its dates", ok, n)

        # 4. golden 1 Oct
        if "2026-10-01" in days and GOLDEN.exists():
            g = json.loads(GOLDEN.read_text(encoding="utf-8"))
            places, n, ok = g["rounding"], 0, 0
            old_layout = g.get("old_layout", {}).get("platforms", {})   # the rounded old files give these
            for plats, want in [(None, g["all_platforms"])] + [([p], v) for p, v in g["platforms"].items()]:
                got = home_top(api, body("2026-10-01", "2026-10-01", platforms=plats))
                alt = old_layout.get(plats[0], {}) if plats else {}
                for m, w in want.items():
                    n += 1
                    v = got.get(m)
                    if v is not None and round(float(v), places[m]) in (w, alt.get(m, w)):
                        ok += 1
                    else:
                        res.bad.append({"check": "4. 1 Oct check numbers", "view": str(plats or "all platforms"),
                                        "metric": m, "raw_files": w, "dashboard": v})
            res.add("4. Kshitij's approved 1 Oct numbers", ok, n)

        # 5. rules, on the raw side and the dashboard side
        n = ok = 0
        for label, d0, d1 in periods(days):
            if not label.startswith("day "):
                continue
            n += 1
            per = [expected(raw, d0, d1, platforms=[p])["cities_where_sold"] for p in PLATFORMS]
            allp = home_top(api, body(d0, d1))
            union = expected(raw, d0, d1)["cities_where_sold"]
            ok += (allp["net_sales"] <= allp["gmv_mrp"] + 0.01 and float(allp["units_sold"]).is_integer()
                   and allp["cities_where_sold"] == union and union <= sum(per))
        res.add("5. Net sales within GMV, whole units, cities counted once", ok, n)

    if res.bad:
        with open(out_dir / "check-90-days-mismatches.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["check", "view", "metric", "raw_files", "dashboard"])
            w.writeheader()
            w.writerows(res.bad)
    return res, out_dir


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days-dir", required=True, help="folder with one subfolder per day")
    ap.add_argument("--db", required=True, help="the dashboard database (only read)")
    ap.add_argument("--out", default=str(ROOT / "scale_out"), help="where the mismatch list goes")
    args = ap.parse_args()
    t = time.perf_counter()
    res, out = run(args.days_dir, args.db, args.out)
    w = max(len(r[0]) for r in res.rows)
    print(f"\n{'Check'.ljust(w)}  Passed  Result")
    for name, ok, n, note in res.rows:
        print(f"{name.ljust(w)}  {ok:>3}/{n:<3} {'PASS' if ok == n else 'FAIL'}  {note}")
    bad = sum(1 for r in res.rows if r[1] != r[2])
    print(f"\n{'Every check passed.' if not bad else f'{bad} checks failed. Details: ' + str(out / 'check-90-days-mismatches.csv')}"
          f" ({time.perf_counter() - t:.0f} s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
