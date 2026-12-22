"""Fill huft.db from the summary files the pipeline already writes (site/summaries/).

Run from the project root:  python -m api.build_db [summaries_dir] [huft.db]

The summary files have the same grains as the database tables, so the numbers are the ones
the page shows today. Each day is replaced inside its own transaction (api/loader.py), so a
rebuild never doubles a day, and a day no longer in the files is emptied.
"""
import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

from . import db as dbmod
from . import loader

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = ROOT / "site" / "summaries"
FILES = {"fact_sales": "sales.json", "fact_listed": "listed.json", "fact_listing": "listing.json", "fact_size": "sizes.json", "fact_supply": "supply.json"}


def _records(path):
    """Decode the compact summary format (columns + rows, coded text columns) into dicts."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cols, lists = data["columns"], data.get("lists", {})
    decode = [lists.get(c) for c in cols]
    for r in data["rows"]:
        yield {c: (d[v] if d else v) for c, d, v in zip(cols, decode, r)}


def _set_meta(conn, key, value):
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))


def build(src, db_path):
    src = Path(src)
    conn = dbmod.open_data_rw(str(db_path))
    try:
        dbmod.init_data_schema(conn)
        for table, name in FILES.items():
            if table == "fact_listed" and not (src / name).exists():
                continue  # summaries built before 22 Dec 2026 have no listed.json; a rebuild adds it
            day_col, cols = loader.TABLES[table]
            by_day = defaultdict(list)
            for rec in _records(src / name):
                if "product" in rec:
                    rec["product"] = str(rec["product"])
                rec.setdefault("category_size_sp", 0.0)   # listing.json from before 22 Dec 2026 has no size
                by_day[str(rec[day_col])].append(tuple(rec[c] for c in cols))
            old = {r[0] for r in conn.execute(f"SELECT DISTINCT {day_col} FROM {table}")}
            for day in sorted(old | set(by_day)):
                loader.replace_day(conn, table, day, by_day.get(day, []))

        products = json.loads((src / "products.json").read_text(encoding="utf-8"))
        geo = json.loads((src / "geo.json").read_text(encoding="utf-8"))
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM dim_product")
            conn.executemany(
                "INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                "VALUES(?,?,?,?,?,?,?,?)",
                [(r["platform"], str(r["product"]), str(r["product"]), r["brand"], r["category"], r["variant"],
                  r["size"], str(r["group"]))
                 for r in (dict(zip(products["columns"], row)) for row in products["rows"])])
            conn.execute("DELETE FROM dim_city")
            conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)",
                             [(c, v[0], v[1]) for c, v in geo["cities"].items()])
            _set_meta(conn, "last_run_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
            _set_meta(conn, "data_version", loader.data_version(conn) + 1)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA optimize")
    finally:
        conn.close()
    return db_path


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("D:/HUFT_data/huft.db")
    t = time.perf_counter()
    build(src, out)
    c = sqlite3.connect(out)
    for table in list(FILES) + ["dim_product", "dim_city"]:
        print(f"{table}: {c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:,} rows")
    print(f"Built {out} in {time.perf_counter() - t:.1f} s")


if __name__ == "__main__":
    main()
