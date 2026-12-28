"""Build the folder that goes to Vercel: the online copy of the dashboard (api/online.py).

    python -m scripts.build_vercel_folder --db D:/HUFT_data/huft.db [--out dist/vercel]

Puts together, in --out:
  main.py, requirements.txt, vercel.json   from deploy/vercel/
  huft/api, huft/engine, huft/pipeline      the code
  huft/site                                 the pages (latest main), without mock-ups and test pages
  huft/data/huft.db                         a read-only copy of --db, with every module's tables

The folder holds HUFT data, so it lives in dist/ (kept out of Git) and is uploaded straight to
Vercel. It never goes to GitHub. It stops if the database misses a table a page needs, or if the
folder is over Vercel's size limit.
"""
import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "deploy" / "vercel"
CODE = ["api", "engine", "pipeline"]
SITE_SKIP = {"mockups", "summaries", "tests.html", "nav-tests.html", "settings-tests.html", "trends-tests.html",
             "trends-tests.js", "speed.html", "trends-bench.html", "trends-bench.js", "trends-bench.css"}
# Tables every page reads, and must hold rows: Home and Trends (sales, listing, size), Supply and
# the stock block (supply, stock), RCA (supply lines).
NEEDED_TABLES = ["fact_sales", "fact_listing", "fact_size", "fact_supply", "fact_stock", "fact_supply_line",
                 "rollup_sales_day", "dim_product", "dim_city"]
OFFLINE_TEXT = "Not connected to the dashboard service, so Settings cannot be shown. Start it with python -m api.serve."
ONLINE_TEXT = ("This online copy has fixed data, so Settings and Run now work only on the dashboard "
               "service on the team's PC.")
# Vercel's limit for one Python function, uncompressed. The Python packages take about 150 MB.
LIMIT_MB = 500
PACKAGES_MB = 160


def copy_db(src, dest):
    """A clean read-only copy: no WAL (a read-only disk cannot hold its side files), packed small."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(f"file:{Path(src).as_posix()}?mode=ro", uri=True)
    d = sqlite3.connect(dest)
    s.backup(d)
    s.close()
    d.execute("PRAGMA journal_mode=DELETE")
    d.execute("VACUUM")
    names = [r[0] for r in d.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    rows = {t: d.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in names}
    d.close()
    return rows


def build(db, out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("main.py", "requirements.txt", "vercel.json"):
        shutil.copyfile(TEMPLATE / name, out / name)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.db", "*.db-wal", "*.db-shm")
    for pkg in CODE:
        shutil.copytree(ROOT / pkg, out / "huft" / pkg, ignore=ignore)
    site = out / "huft" / "site"
    shutil.copytree(ROOT / "site", site, ignore=lambda d, names: [n for n in names if n in SITE_SKIP])
    index = site / "index.html"
    html = index.read_text(encoding="utf-8")
    if OFFLINE_TEXT in html:
        index.write_text(html.replace(OFFLINE_TEXT, ONLINE_TEXT), encoding="utf-8")
    else:
        print("Note: Settings' offline text changed in site/index.html, so the online copy keeps it as is.")

    rows = copy_db(db, out / "huft" / "data" / "huft.db")
    empty = [t for t in NEEDED_TABLES if not rows.get(t)]
    if empty:
        sys.exit("These tables are missing or empty: " + ", ".join(empty)
                 + ". Press Rebuild everything on the PC first.")

    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1024 / 1024
    db_mb = (out / "huft" / "data" / "huft.db").stat().st_size / 1024 / 1024
    print(f"Wrote {out}: {size:.0f} MB (database {db_mb:.0f} MB), about {size + PACKAGES_MB:.0f} MB "
          f"with the Python packages, limit {LIMIT_MB} MB")
    if size + PACKAGES_MB > LIMIT_MB:
        sys.exit("Too big for Vercel. Build the database with fewer months.")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="the dashboard's database (config.toml [api] data_db)")
    ap.add_argument("--out", default=str(ROOT / "dist" / "vercel"), help="target folder (default dist/vercel)")
    args = ap.parse_args(argv)
    build(args.db, args.out)


if __name__ == "__main__":
    main()
