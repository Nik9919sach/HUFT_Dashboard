"""Stage 4: many people using the dashboard at once.

    python -m scripts.load_test --db D:/HUFT_data/huft_90d.db --users 10 50 150
    python -m scripts.load_test --db D:/HUFT_data/huft_90d.db --users 50 --with-reload

It starts its own copy of the dashboard service (the real API code, waitress with 16 threads,
as api.serve) on port 8099, with a throwaway sign-in file and throwaway users, so your accounts
and your running dashboard are not touched. The database is only read, except with --with-reload,
which works on a temporary copy and reloads the latest day every few seconds while people click.

Each pretend user signs in, then clicks a filter, waits 3 to 8 seconds, and clicks again. A click
sends all the calls of that page as one /batch call, as the page does (--no-batch: one call per
widget, six at a time like a browser), and counts as done when the last answer is back. Reported per user count: the typical and the slowest click, errors, and
clicks whose answers came from two different data loads.
"""
import argparse
import multiprocessing
import random
import shutil
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.fernet import Fernet  # noqa: E402
from waitress.server import create_server  # noqa: E402

from api import db as dbmod  # noqa: E402
from api import loader  # noqa: E402
from api.app import create_app  # noqa: E402
from api.auth import store  # noqa: E402
from api.config import Config  # noqa: E402
from scripts import scale_test as st  # noqa: E402

PORT = 8099
PASSWORD = "load-test-password-1"
CLICK_TARGET_MS = 1000     # a click under load should finish inside a second
WARM_S = 10                # the first seconds, when nothing is worked out yet, are also shown apart
BATCH = True               # send each click as one /batch call, as the page does


def _serve(db, auth_db, connection_limit):
    cfg = Config(data_db=str(db), auth_db=str(auth_db), secret_key=Fernet.generate_key(), secure_cookie=False,
                 port=PORT)
    create_server(create_app(cfg), host="127.0.0.1", port=PORT, threads=16, connection_limit=connection_limit).run()


def start_server(db, auth_db, users, connection_limit=1000):
    """The service runs in its own process, so the pretend users never slow it down."""
    conn = dbmod.open_auth(str(auth_db))
    for i in range(users):
        store.create_user(conn, f"user{i:03d}", PASSWORD, role="viewer", now=time.time())
    conn.close()
    proc = multiprocessing.Process(target=_serve, args=(str(db), str(auth_db), connection_limit), daemon=True)
    proc.start()
    for _ in range(100):
        try:
            requests.get(f"http://127.0.0.1:{PORT}/health", timeout=1)
            return proc
        except requests.RequestException:
            time.sleep(0.2)
    raise RuntimeError("the test service did not start")


def reloader(db, stop, every=5.0):
    """Reload the latest day (same rows) every few seconds, as a daily run would."""
    n = 0
    while not stop.wait(every):
        conn = dbmod.open_data_rw(str(db))
        try:
            day = conn.execute("SELECT MAX(date) FROM fact_sales").fetchone()[0]
            _, cols = loader.TABLES["fact_sales"]
            rows = conn.execute(f"SELECT {','.join(cols)} FROM fact_sales WHERE date=?", (day,)).fetchall()
            loader.replace_day(conn, "fact_sales", day, rows)
            n += 1
        finally:
            conn.close()
    return n


def user(i, clicks, until, out, lock):
    base = f"http://127.0.0.1:{PORT}/api/v1"
    s = requests.Session()
    r = s.post(base + "/auth/login", json={"username": f"user{i:03d}", "password": PASSWORD})
    if r.status_code != 200:
        with lock:
            out["login_fail"] += 1
        return
    h = {"X-HUFT-CSRF": r.json()["data"]["csrf"]}
    rnd = random.Random(i)
    time.sleep(rnd.uniform(0, 3))          # people do not all start in the same second
    with ThreadPoolExecutor(6) as pool:    # a browser sends six at a time to one address
        while time.time() < until:
            name, page, body, _ = rnd.choice(clicks)
            t = time.perf_counter()
            if BATCH:     # as the page sends a click today: one /batch call (site/api.js)
                calls = [{"path": u[len("/api/v1"):], "body": body} for u in st._calls(page)]
                code, v, took, res = _call(s, base + "/batch", {"calls": calls}, h, results=True)
                answers = ([(r.get("status", 200) if not r["ok"] else 200, v, took) for r in res] if code == 200
                           else [(code, v, took)])
            else:         # one call per widget, as before the batch
                answers = list(pool.map(lambda u: _call(s, base + u[len("/api/v1"):], body, h), st._calls(page)))
            ms = (time.perf_counter() - t) * 1000
            codes = [a[0] for a in answers]
            versions = {a[1] for a in answers if a[1] is not None}
            with lock:
                out["clicks"].append(ms)
                out["when"].append(time.time())
                out["server"].append(max(a[2] for a in answers))
                out["errors"] += sum(c >= 500 for c in codes)
                out["limited"] += sum(c == 429 for c in codes)
                out["other"] += sum(c not in (200, 429) and c < 500 for c in codes)
                out["mixed"] += len(versions) > 1
            time.sleep(rnd.uniform(3, 8))


def _call(s, url, body, h, results=False):
    try:
        r = s.post(url, json=body, headers=h, timeout=30)
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        out = (r.status_code, j.get("data_version"), j.get("took_ms") or 0)
        return out + (((j.get("data") or {}).get("results") or [],) if results else ())
    except requests.RequestException:
        return (599, None, 0) + (([],) if results else ())


def run_level(db, users, seconds, reload, connection_limit=1000):
    with tempfile.TemporaryDirectory() as tmp:
        work = db
        if reload:
            work = Path(tmp) / "copy.db"
            shutil.copyfile(db, work)
        server = start_server(work, Path(tmp) / "auth.db", users, connection_limit)
        import sqlite3
        c = sqlite3.connect(work)
        clicks = st._clicks(c)
        c.close()
        out = {"clicks": [], "when": [], "server": [], "errors": 0, "limited": 0, "other": 0, "mixed": 0, "login_fail": 0}
        lock, stop = threading.Lock(), threading.Event()
        rt = None
        if reload:
            rt = threading.Thread(target=lambda: out.__setitem__("reloads", reloader(work, stop)), daemon=True)
            rt.start()
        start = time.time()
        until = start + seconds
        threads = [threading.Thread(target=user, args=(i, clicks, until, out, lock)) for i in range(users)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        stop.set()
        if rt:
            rt.join()
        server.terminate()
        server.join()
        ms = sorted(out["clicks"])
        p95 = ms[int(0.95 * (len(ms) - 1))] if ms else 0
        sv = sorted(out["server"])
        later = sorted(m for m, w in zip(out["clicks"], out["when"]) if w - start >= WARM_S)
        return {"users": users, "clicks": len(ms), "median_ms": statistics.median(ms) if ms else 0, "p95_ms": p95,
                "later_p95_ms": later[int(0.95 * (len(later) - 1))] if later else 0,
                "server_median_ms": statistics.median(sv) if sv else 0,
                "server_p95_ms": sv[int(0.95 * (len(sv) - 1))] if sv else 0,
                "max_ms": ms[-1] if ms else 0, "errors": out["errors"], "rate_limited": out["limited"],
                "other": out["other"], "mixed_versions": out["mixed"], "login_fail": out["login_fail"],
                "reloads": out.get("reloads", 0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--users", type=int, nargs="+", default=[10, 50, 150])
    ap.add_argument("--seconds", type=int, default=60, help="how long each user count runs")
    ap.add_argument("--connection-limit", type=int, default=1000,
                    help="open connections the service accepts (1,000, as api.serve; waitress's own default is 100)")
    ap.add_argument("--no-batch", action="store_true", help="one call per widget, as the page did before /batch")
    ap.add_argument("--with-reload", action="store_true", help="reload the latest day while people click")
    args = ap.parse_args()
    global BATCH
    BATCH = not args.no_batch
    results = []
    for n in args.users:
        print(f"{n} users for {args.seconds} s{' while data reloads' if args.with_reload else ''}")
        results.append(run_level(Path(args.db), n, args.seconds, args.with_reload, args.connection_limit))
    print(f"\n{'Users':>5} {'Clicks':>7} {'Typical':>9} {'Slowest 5%':>11} {'Slowest':>9} {'Errors':>7} "
          f"{'Limited':>8} {'Mixed':>6} {'Server work':>12} {'Slowest 5% after 10 s':>22}  Result")
    bad = 0
    for r in results:
        ok = (r["p95_ms"] <= CLICK_TARGET_MS and r["errors"] == 0 and r["login_fail"] == 0 and r["other"] == 0
              and r["rate_limited"] == 0)
        bad += not ok
        print(f"{r['users']:>5} {r['clicks']:>7} {r['median_ms']:>7.0f}ms {r['p95_ms']:>9.0f}ms {r['max_ms']:>7.0f}ms "
              f"{r['errors']:>7} {r['rate_limited']:>8} {r['mixed_versions']:>6} "
              f"{r['server_median_ms']:>4.0f}/{r['server_p95_ms']:<5.0f}ms {r['later_p95_ms']:>20.0f}ms  {'PASS' if ok else 'FAIL'}")
    print("Server work = the service's own time for the click's longest call (typical/slowest 5%).\n"
          "A click much slower than that waited in line for the service.")
    if args.with_reload:
        print(f"Reloads during the run: {[r['reloads'] for r in results]}. "
              "Mixed = clicks whose answers came from two loads; the page waits for all answers, so check it shows one.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
