"""Fill huft.db from the summary files the pipeline already writes (site/summaries/).

Run from the project root:  python -m api.build_db [summaries_dir] [huft.db]

The summary files have the same grains as the database tables, so the numbers are the ones
the page shows today. Each day is replaced inside its own transaction (api/loader.py), so a
rebuild never doubles a day, and a day no longer in the files is emptied.

A day whose rows are exactly the same as the last time they were written is left as it is: the
fill_days table keeps a fingerprint of each day's rows. So after a new day arrives only that day
(and any day whose numbers really changed) is written. forget_days() makes the next fill write
every day again.
"""
import hashlib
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
FILES = {"fact_sales": "sales.json", "fact_listed": "listed.json", "fact_listing": "listing.json", "fact_size": "sizes.json", "fact_supply": "supply.json",
         "fact_stock": "stock.json"}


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


FILL_DAYS = "CREATE TABLE IF NOT EXISTS fill_days(tbl TEXT NOT NULL, day TEXT NOT NULL, hash TEXT NOT NULL, " \
            "PRIMARY KEY(tbl, day))"


def _fingerprint(rows):
    return hashlib.sha1(repr(rows).encode("utf-8")).hexdigest()


def _prepare_fill_days(conn):
    conn.execute(FILL_DAYS)
    row = conn.execute("SELECT value FROM meta WHERE key='fill_days_layout'").fetchone()
    if not row or row[0] != str(dbmod.DATA_VERSION):     # new table layout: write every day once
        conn.execute("DELETE FROM fill_days")
        _set_meta(conn, "fill_days_layout", dbmod.DATA_VERSION)
    conn.commit()


def forget_days(db_path):
    """Rebuild everything: the next fill writes every day again."""
    if not Path(db_path).exists():
        return
    conn = dbmod.open_data_rw(str(db_path))
    try:
        conn.execute(FILL_DAYS)
        conn.execute("DELETE FROM fill_days")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='supply_files'").fetchone():
            conn.execute("DELETE FROM supply_files")
        conn.commit()
    finally:
        conn.close()


def build(src, db_path, stats=None):
    """Fill db_path from src. stats (a dict), if given, gets days_written and days_kept."""
    src = Path(src)
    written = kept = 0
    conn = dbmod.open_data_rw(str(db_path))
    try:
        dbmod.init_data_schema(conn)
        _prepare_fill_days(conn)
        for table, name in FILES.items():
            if table in ("fact_listed", "fact_stock") and not (src / name).exists():
                continue  # older summaries have no listed.json (22 Dec) or stock.json (27 Dec); a rebuild adds them
            day_col, cols = loader.TABLES[table]
            by_day = defaultdict(list)
            for rec in _records(src / name):
                if "product" in rec:
                    rec["product"] = str(rec["product"])
                if table == "fact_listed":
                    rec.setdefault("osa_sum", None)       # listed.json from before 25 Dec 2026 has no availability
                    rec.setdefault("osa_count", None)
                rec.setdefault("category_size_sp", 0.0)   # listing.json from before 22 Dec 2026 has no size
                by_day[str(rec[day_col])].append(tuple(rec[c] for c in cols))
            old = {r[0] for r in conn.execute(f"SELECT DISTINCT {day_col} FROM {table}")}
            marks = dict(conn.execute("SELECT day, hash FROM fill_days WHERE tbl=?", (table,)).fetchall())
            for day in sorted(old | set(by_day)):
                rows = by_day.get(day, [])
                mark = _fingerprint(rows)
                if rows and day in old and marks.get(day) == mark:
                    kept += 1
                    continue
                loader.replace_day(conn, table, day, rows)
                if rows:
                    conn.execute("INSERT INTO fill_days(tbl, day, hash) VALUES(?,?,?) "
                                 "ON CONFLICT(tbl, day) DO UPDATE SET hash=excluded.hash", (table, day, mark))
                else:
                    conn.execute("DELETE FROM fill_days WHERE tbl=? AND day=?", (table, day))
                conn.commit()
                written += 1

        products = json.loads((src / "products.json").read_text(encoding="utf-8"))
        geo = json.loads((src / "geo.json").read_text(encoding="utf-8"))
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM dim_product")
            conn.executemany(
                "INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp, "
                "product_id, item_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                [(r["platform"], str(r["product"]), str(r["product"]), r["brand"], r["category"], r["variant"],
                  r["size"], str(r["group"]), r.get("product_id"), r.get("item_id") or None)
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
    if stats is not None:
        stats.update(days_written=written, days_kept=kept)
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
