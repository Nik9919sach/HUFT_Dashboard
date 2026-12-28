"""Ask the original database and the small online copy the same questions and compare the answers.

Run from the project root:  python scripts/compare_online_answers.py D:/HUFT_data/huft.db dist/online/huft.db [listed.db held/]

The last two are for a copy that was split by deploy/build.py.

Every widget of Home and Trends over several dates and filters, and RCA cases with their drill down.
Prints each difference, then how long both took. Both files are only read; accounts and cases go to a
temporary folder."""
import json
import secrets
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BASE = {"platforms": ["Blinkit", "Zepto", "Instamart"], "cities": None, "brands": None, "categories": None, "products": None}
CHANGES_EACH_TIME = {"request_id", "took_ms", "csrf", "created_at", "ran_at", "at"}


def questions(conn):
    from api import widgets
    brand, category = conn.execute("SELECT brand, category FROM dim_product GROUP BY 1, 2 ORDER BY COUNT(*) DESC LIMIT 1").fetchone()
    last = conn.execute("SELECT MAX(date) FROM rollup_sales_day").fetchone()[0]
    product = [r[0] for r in conn.execute("SELECT product FROM fact_sales WHERE date=? GROUP BY 1 ORDER BY SUM(net_sales) DESC LIMIT 2", (last,))]
    week, month, year = ({"from": a, "to": b} for a, b in (("2027-03-23", "2027-03-29"), ("2027-05-01", "2027-05-31"), ("2026-10-01", "2027-05-31")))
    picks = [week, year, month | {"platforms": ["Zepto"]}, month | {"brands": [brand]}, year | {"categories": [category]},
             month | {"products": product}, week | {"cities": ["Delhi", "Pune"]}, month | {"brands": [brand], "categories": [category]},
             {"from": "2026-10-01", "to": "2026-10-01"}]
    metrics = {"sales": ["net_sales", "gmv_mrp", "units_sold", "discount_pct", "aov", "atq", "platform_mix", "contribution_pct"],
               "availability": ["ds_listing_pct", "weighted_osa_pct"], "supply": ["units_ordered", "units_received", "grn_fill_rate_pct"]}
    paths = []
    for rule, *_ in widgets.WIDGET_RULES:
        if "<" not in rule:
            paths.append(rule)
        elif rule.startswith("/trends/"):
            paths += [rule.split("<")[0] + m for m in metrics[rule.split("/")[2]]]
        elif "metric" in rule:
            paths += ["/home/detail/metric/net_sales", "/home/detail/metric/units_sold"]
        else:
            paths.append("/home/detail/city/Delhi")
    out = [(p, BASE | pick | ({"grain": g} if g else {})) for p in paths for pick in picks for g in (("week",) if p.startswith("/trends/") else (None,))]
    return out + [("/rca/cases", w) for w in (week, {"from": "2027-05-11", "to": "2027-05-17"}, week | {"platforms": ["Zepto"]}, week | {"brands": [brand]})]


def plain(x):
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items() if k not in CHANGES_EACH_TIME}
    if isinstance(x, list):
        return [plain(v) for v in x]
    return round(x, 6) if isinstance(x, float) else x


def ask(db, folder, listed=None, held=None):
    """Runs in its own process: every answer of one database."""
    from cryptography.fernet import Fernet
    from api import db as dbmod
    from api.app import create_app
    from api.auth import store
    from api.config import Config
    started = time.time()
    cfg = Config(data_db=db, auth_db=str(Path(folder) / "auth.db"), secret_key=Fernet.generate_key(), secure_cookie=False, rate_per_min=10 ** 6,
                 listed_db=listed, held_dir=held)
    word = secrets.token_hex(12)
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "check", word, role="admin", now=time.time())
    conn.close()
    c = create_app(cfg).test_client()
    head = {"X-HUFT-CSRF": c.post("/api/v1/auth/login", json={"username": "check", "password": word}).get_json()["data"]["csrf"]}
    conn = dbmod.open_data_ro(db)
    todo = questions(conn)
    conn.close()
    out = []
    for path, body in todo:
        t = time.time()
        r = c.post("/api/v1" + path, json=body, headers=head)
        out.append((path, body, r.status_code, json.dumps(plain(r.get_json()), sort_keys=True), time.time() - t))
    return out, time.time() - started


def main():
    from concurrent.futures import ProcessPoolExecutor
    if len(sys.argv) not in (3, 5):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, ProcessPoolExecutor(2) as pool:
        for n in "ab":
            (Path(d) / n).mkdir()
        (a, ta), (b, tb) = pool.map(ask, sys.argv[1:3], [str(Path(d) / n) for n in "ab"], *([None, x] for x in (sys.argv[3:5] or (None, None))))
    bad = 0
    for x, y in zip(a, b, strict=True):
        if x[:4] != y[:4]:
            bad += 1
            print("DIFFERENT", x[0], {k: v for k, v in x[1].items() if v}, x[2], y[2])
            if bad == 1:
                i = next((i for i, (p, q) in enumerate(zip(x[3], y[3])) if p != q), 0)
                print("  original:", x[3][max(0, i - 80):i + 80], "\n  copy:    ", y[3][max(0, i - 80):i + 80])
    codes = {}
    for x in a:
        codes[x[2]] = codes.get(x[2], 0) + 1
    print(f"{len(a)} questions, {bad} different. Status codes: {codes}. Original {ta:.0f} s, copy {tb:.0f} s")
    print("Slowest on the copy (copy, original):")
    for x, y in sorted(zip(a, b), key=lambda p: -p[1][4])[:8]:
        print(f"  {y[4]:5.1f} s {x[4]:5.1f} s  {x[0]} {({k: v for k, v in x[1].items() if v and k != 'platforms'})}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
