"""Writes one day into huft.db. A day loaded twice never doubles; a failed load changes nothing."""
from .db import open_data_rw  # noqa: F401  (engine imports it from here too)

TABLES = {
    "fact_sales": ("date", ("date", "platform", "city", "product", "gmv", "net_sales", "units",
                            "units_without_discount", "osa_x_units", "osa_units",
                            "listing_sum", "listing_count")),
    "fact_listed": ("date", ("date", "platform", "city", "product", "listing_sum", "listing_count",
                             "osa_sum", "osa_count")),
    "fact_listing": ("date", ("date", "platform", "city", "brand", "category",
                              "listing_sum", "listing_count", "category_size_sp")),
    "fact_size": ("date", ("date", "platform", "city", "category", "category_size_sp")),
    "fact_supply": ("po_date", ("po_date", "platform", "city", "pos_raised", "po_lines",
                                "units_ordered", "units_dispatched", "units_received",
                                "closed_ordered", "closed_received", "units_lost",
                                "days_sum", "days_lines")),
    "fact_stock": ("date", ("date", "platform", "city", "stock_units", "stock_lines", "oos_lines",
                            "open_po_units", "warehouses")),
}


SALES_ROLLUP_COLS = ("gmv", "net_sales", "units", "units_without_discount", "osa_x_units", "osa_units",
                     "listing_sum", "listing_count")
# Rebuilt for the same day, in the same transaction, whenever a fact day is replaced.
ROLLUPS = {
    "fact_sales": ("rollup_sales_day",
                   "SELECT date, platform, city, " + ", ".join(f"TOTAL({c})" for c in SALES_ROLLUP_COLS)
                   + " FROM fact_sales WHERE date=? GROUP BY date, platform, city"),
    "fact_listing": ("rollup_listing_day", "SELECT date, platform, city, TOTAL(listing_sum), TOTAL(listing_count) "
                     "FROM fact_listing WHERE date=? GROUP BY date, platform, city"),
    "fact_size": ("rollup_size_day", "SELECT date, platform, city, TOTAL(category_size_sp) "
                  "FROM fact_size WHERE date=? GROUP BY date, platform, city"),
}


def data_version(conn):
    row = conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()
    return int(row[0]) if row else 0


def _set(conn, key, value):
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def replace_day(conn, table, day, rows):
    if table not in TABLES:
        raise ValueError(f"unknown table: {table!r}")
    day_col, cols = TABLES[table]
    marks = ",".join("?" * len(cols))
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"DELETE FROM {table} WHERE {day_col}=?", (day,))
        conn.executemany(f"INSERT INTO {table}({','.join(cols)}) VALUES({marks})", rows)
        if table in ROLLUPS:
            rollup, select = ROLLUPS[table]
            conn.execute(f"DELETE FROM {rollup} WHERE date=?", (day,))
            conn.execute(f"INSERT INTO {rollup} {select}", (day,))
        if table == "fact_sales":
            lo, hi = conn.execute("SELECT MIN(date), MAX(date) FROM fact_sales").fetchone()
            _set(conn, "min_date", lo)
            _set(conn, "max_date", hi)
        _set(conn, "data_version", data_version(conn) + 1)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
