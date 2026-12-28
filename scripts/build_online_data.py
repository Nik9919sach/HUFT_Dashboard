"""Make the small copy of the sales database that the online dashboard reads.

Run from the project root:  python scripts/build_online_data.py D:/HUFT_data/huft.db dist/online

dist/online/huft.db   the same tables, about a quarter of the size. Dates, platforms, cities and products
                      are numbers inside; a view with the old table name turns them back into words, so
                      every query of the API works as it is. Money is kept as whole 1/10,000ths.
dist/online/held/     the tables the API keeps in memory, ready made, so a start does not work them out.

The last step compares every row with the original and stops if one differs. The original is only read.
Client data: dist/ is kept out of Git."""
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import db as dbmod                    # noqa: E402
from api import insights, metrics              # noqa: E402,F401  (insights adds its table to metrics.WARMERS)

SCALE = 10000
# table: its key columns in the order rows are stored. fact_listed is asked for by product, so product comes first.
CODED = {"fact_sales": ("date", "platform", "city", "product"), "fact_listed": ("product", "platform", "date", "city"),
         "fact_size": ("date", "platform", "city", "category")}
WHOLE = {"units", "osa_units", "listing_count", "osa_count"}        # already whole numbers
EMPTY = {"fact_listing", "fill_days", "supply_files"}               # not read online (fact_listing is in held/)


def _columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA src.table_info({table})")]


def _names(conn):
    """k_date, k_city...: every word once, numbered in sorted order."""
    kinds = {}
    for table, keys in CODED.items():
        for k in keys:
            kinds.setdefault(k, []).append(table)
    out = {}
    for k, tables in kinds.items():
        words = sorted({r[0] for t in tables for r in conn.execute(f"SELECT DISTINCT {k} FROM src.{t}")})
        conn.execute(f"CREATE TABLE k_{k}(i INTEGER PRIMARY KEY, v TEXT NOT NULL UNIQUE)")
        conn.executemany(f"INSERT INTO k_{k}(v) VALUES(?)", [(w,) for w in words])
        out[k] = {w: i for i, w in conn.execute(f"SELECT i, v FROM k_{k}")}
        conn.create_function("c_" + k, 1, out[k].__getitem__, deterministic=True)
    return out


def _coded_table(conn, table, keys):
    cols = _columns(conn, table)
    values = [c for c in cols if c not in keys]
    conn.execute(f"CREATE TABLE {table}_c({', '.join(k + ' INTEGER NOT NULL' for k in keys)}, {', '.join(values)}, "
                 f"PRIMARY KEY({', '.join(keys)})) WITHOUT ROWID")
    exprs = [f"c_{k}({k})" for k in keys] + [v if v in WHOLE else f"CAST(ROUND({v} * {SCALE}) AS INTEGER)" for v in values]
    conn.execute("BEGIN")
    conn.execute(f"INSERT INTO {table}_c SELECT {', '.join(exprs)} FROM src.{table} ORDER BY {', '.join(keys)}")
    conn.execute("COMMIT")
    if table == "fact_sales":
        conn.execute("CREATE INDEX ix_sales_ppd ON fact_sales_c(platform, product, date)")
    shown = [f"k_{c}.v AS {c}" if c in keys else f"t.{c}" if c in WHOLE else f"t.{c} / {SCALE}.0 AS {c}" for c in cols]
    conn.execute(f"CREATE VIEW {table} AS SELECT {', '.join(shown)} FROM {table}_c t "
                 + " ".join(f"JOIN k_{k} ON k_{k}.i = t.{k}" for k in keys))


def _differs(conn, table):
    """True when any row of the original is missing from the copy or has another value. Keys are unique, so
    the same number of rows and every row found with the same values means the two are equal."""
    keys, cols = CODED.get(table), _columns(conn, table)
    count = lambda sql: conn.execute(f"SELECT COUNT(*) FROM {sql}").fetchone()[0]      # noqa: E731
    total = count(f"src.{table}")
    if keys is None:
        return count(f"main.{table}") != total or count(f"(SELECT * FROM src.{table} EXCEPT SELECT * FROM main.{table})") > 0
    same = [f"t.{k} = c_{k}(s.{k})" for k in keys]
    same += [f"t.{v} IS s.{v}" if v in WHOLE else f"t.{v} / {SCALE}.0 IS s.{v}" for v in cols if v not in keys]
    # CROSS JOIN: go through the original in its own order and look each row up in the copy.
    return count(f"main.{table}_c") != total or count(f"src.{table} s CROSS JOIN main.{table}_c t ON {' AND '.join(same)}") != total


def build(src, out, say=lambda text: None):
    out, started = Path(out), time.time()
    small = out / "huft.db"
    out.mkdir(parents=True, exist_ok=True)
    small.unlink(missing_ok=True)
    shutil.rmtree(out / "held", ignore_errors=True)
    tell = lambda text: say(f"{time.time() - started:4.0f}s  {text}")     # noqa: E731
    conn = sqlite3.connect(small, isolation_level=None, uri=True)
    for pragma in ("page_size=16384", "journal_mode=OFF", "synchronous=OFF", "cache_size=-400000"):
        conn.execute("PRAGMA " + pragma)
    conn.execute("ATTACH ? AS src", (f"file:{Path(src).as_posix()}?mode=ro",))
    _names(conn)
    things = conn.execute("SELECT type, name, tbl_name, sql FROM src.sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'").fetchall()
    copied = [name for kind, name, _, _ in things if kind == "table" and name not in CODED]
    for kind, name, _, sql in things:
        if kind == "table" and name not in CODED:
            conn.execute(sql)
            if name not in EMPTY:
                conn.execute(f"INSERT INTO main.{name} SELECT * FROM src.{name}")
    for table, keys in CODED.items():
        _coded_table(conn, table, keys)
        tell(f"{table} written")
    for kind, _, table, sql in things:
        if kind == "index" and table not in CODED and table not in EMPTY:
            conn.execute(sql)
    wrong = [t for t in [*CODED, *(t for t in copied if t not in EMPTY)] if _differs(conn, t)]
    if wrong:
        conn.close()
        small.unlink()
        sys.exit("The copy is not the same as the original in: " + ", ".join(wrong))
    tell("every row is the same as the original")
    conn.execute(f"PRAGMA user_version={dbmod.DATA_VERSION}")
    conn.execute("DETACH src")
    conn.execute("ANALYZE")
    conn.close()

    conn = dbmod.open_data_ro(src)
    try:
        metrics.clear_cache()
        metrics.warm(conn)
        metrics.save_held(conn, out / "held")
    finally:
        conn.close()
        metrics.clear_cache()
    tell("ready made tables saved")
    return small


def main(argv=None):
    args = (argv if argv is not None else sys.argv)[1:]
    if len(args) != 2:
        sys.exit(__doc__)
    small = build(args[0], args[1], print)
    mb = lambda p: p.stat().st_size / 1e6       # noqa: E731
    print(f"{small}: {mb(small):.0f} MB, ready made tables {sum(mb(p) for p in (small.parent / 'held').iterdir()):.0f} MB")


if __name__ == "__main__":
    main()
