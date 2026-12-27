"""Stage 1: load the 90 days into a test database and time it.

First press Run now in Settings, so the engine copies the 90 day folders from Drive into its
data folder (Settings shows how long that took). Then:

    python -m scripts.load_90_days --data-dir D:/HUFT_data --db D:/HUFT_data/huft_90d.db

It rebuilds the numbers from the engine's data folder (the same step as Run now), fills the
test database, then fills it a second time and checks nothing changed. It never touches the
live huft.db unless you pass that path as --db yourself.
"""
import argparse
import sqlite3
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import build_db, build_supply  # noqa: E402
from pipeline import build as pipeline_build  # noqa: E402

TABLES = ("fact_sales", "fact_listing", "fact_size", "fact_supply", "rollup_sales_day", "dim_product", "dim_city")


def fingerprint(db):
    """Row counts and money totals, to compare one load with the next."""
    c = sqlite3.connect(db)
    try:
        out = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
        out["net_sales"] = round(c.execute("SELECT TOTAL(net_sales) FROM fact_sales").fetchone()[0], 2)
        out["gmv"] = round(c.execute("SELECT TOTAL(gmv) FROM fact_sales").fetchone()[0], 2)
        out["units"] = c.execute("SELECT TOTAL(units) FROM fact_sales").fetchone()[0]
        days = [r[0] for r in c.execute("SELECT DISTINCT date FROM rollup_sales_day ORDER BY date")]
        out["days"], out["first"], out["last"] = len(days), days[0] if days else None, days[-1] if days else None
        return out
    finally:
        c.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, help="the engine's data folder (data_dir in config.toml)")
    ap.add_argument("--db", required=True, help="test database to fill, for example D:/HUFT_data/huft_90d.db")
    ap.add_argument("--summaries", default=None, help="where the rebuilt numbers go (default: next to --db)")
    ap.add_argument("--expect-days", type=int, default=90)
    args = ap.parse_args()
    db = Path(args.db)
    summaries = Path(args.summaries) if args.summaries else db.parent / (db.stem + "_summaries")
    summaries.mkdir(parents=True, exist_ok=True)
    rows = []

    print("Rebuilding the numbers from the raw files")
    tracemalloc.start()
    t = time.perf_counter()
    pipeline_build.build(args.data_dir, summaries)
    rebuild_s = time.perf_counter() - t
    peak_mb = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    rows.append(("Rebuild the numbers", f"{rebuild_s:.1f} s, peak memory about {peak_mb:.0f} MB", True))

    print("Filling the test database")
    t = time.perf_counter()
    build_db.build(summaries, db)
    rows.append(("Fill the database", f"{time.perf_counter() - t:.1f} s, {db.stat().st_size / 1e6:.0f} MB", True))
    t, mb = time.perf_counter(), db.stat().st_size / 1e6
    s = build_supply.fill(args.data_dir, db)
    rows.append(("Fill the supply lines", f"{time.perf_counter() - t:.1f} s, {db.stat().st_size / 1e6 - mb:.0f} MB more, "
                 f"{s['lines']:,} PO lines, {s['dispatch']:,} dispatch lines", s["lines"] > 0))
    first = fingerprint(db)
    rows.append(("Sales days in the database", f"{first['days']} ({first['first']} to {first['last']})",
                 first["days"] == args.expect_days))
    rows.append(("Sales rows", f"{first['fact_sales']:,}", first["fact_sales"] > 0))

    print("Filling it a second time")
    t = time.perf_counter()
    build_db.build(summaries, db)
    again = fingerprint(db)
    rows.append(("Second fill changes nothing", f"{time.perf_counter() - t:.1f} s",
                 again == first))

    w = max(len(r[0]) for r in rows)
    print(f"\n{'Step'.ljust(w)}  Result  Detail")
    for name, detail, ok in rows:
        print(f"{name.ljust(w)}  {'PASS' if ok else 'FAIL':<6}  {detail}")
    if again != first:
        print("Changed between the two fills:", {k: (first[k], again[k]) for k in first if first[k] != again[k]})
    sys.exit(0 if all(r[2] for r in rows) else 1)


if __name__ == "__main__":
    main()
