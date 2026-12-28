"""Opens the two SQLite files. huft.db is read-only for the API; the engine is its only writer."""
import sqlite3
import threading
from pathlib import Path

from . import pg

DATA_VERSION = 5

# Fact tables are stored in key order (WITHOUT ROWID), so a date range is read in one sweep.
# rollup_*_day: the same rows added up to date x platform x city (no product), rebuilt with their
# day by api/loader.py. The API reads them whenever no product is picked.
DATA_SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_sales(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, product TEXT NOT NULL,
  gmv REAL, net_sales REAL, units INTEGER, units_without_discount REAL,
  osa_x_units REAL, osa_units INTEGER, listing_sum REAL, listing_count INTEGER,
  PRIMARY KEY(date, platform, city, product)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_sales_ppd ON fact_sales(platform, product, date);
CREATE TABLE IF NOT EXISTS fact_listed(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, product TEXT NOT NULL,
  listing_sum REAL, listing_count INTEGER, osa_sum REAL, osa_count INTEGER,
  PRIMARY KEY(date, platform, city, product)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_listed_ppd ON fact_listed(platform, product, date);
CREATE TABLE IF NOT EXISTS fact_listing(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, brand TEXT NOT NULL,
  category TEXT NOT NULL, listing_sum REAL, listing_count INTEGER, category_size_sp REAL,
  PRIMARY KEY(date, platform, city, brand, category)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fact_size(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, category TEXT NOT NULL,
  category_size_sp REAL, PRIMARY KEY(date, platform, city, category)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fact_supply(
  po_date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL,
  pos_raised INTEGER, po_lines INTEGER, units_ordered INTEGER, units_dispatched INTEGER,
  units_received INTEGER, closed_ordered INTEGER, closed_received INTEGER,
  units_lost INTEGER, days_sum REAL, days_lines INTEGER,
  PRIMARY KEY(po_date, platform, city)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fact_stock(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL,
  stock_units INTEGER, stock_lines INTEGER, oos_lines INTEGER, open_po_units INTEGER, warehouses INTEGER,
  PRIMARY KEY(date, platform, city)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rollup_sales_day(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL,
  gmv REAL, net_sales REAL, units INTEGER, units_without_discount REAL,
  osa_x_units REAL, osa_units INTEGER, listing_sum REAL, listing_count INTEGER,
  PRIMARY KEY(date, platform, city)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rollup_listing_day(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, listing_sum REAL, listing_count INTEGER,
  PRIMARY KEY(date, platform, city)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rollup_size_day(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, category_size_sp REAL,
  PRIMARY KEY(date, platform, city)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dim_product(
  platform TEXT NOT NULL, variant TEXT NOT NULL, variant_no TEXT, brand TEXT, category TEXT,
  variant_name TEXT, size TEXT, grp TEXT, product_id TEXT, item_id TEXT, PRIMARY KEY(platform, variant));
CREATE INDEX IF NOT EXISTS ix_product_item ON dim_product(platform, item_id);
CREATE INDEX IF NOT EXISTS ix_product_grp ON dim_product(grp);
CREATE TABLE IF NOT EXISTS dim_city(
  city TEXT PRIMARY KEY, state TEXT, region TEXT, latitude REAL, longitude REAL);
CREATE TABLE IF NOT EXISTS dim_warehouse(
  platform TEXT NOT NULL, warehouse TEXT NOT NULL, city TEXT NOT NULL, PRIMARY KEY(platform, warehouse)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_warehouse_city ON dim_warehouse(platform, city);
CREATE TABLE IF NOT EXISTS fact_supply_line(
  platform TEXT NOT NULL, po_number TEXT NOT NULL, warehouse TEXT NOT NULL, item_id TEXT NOT NULL,
  po_date TEXT, grn_date TEXT, ordered INTEGER, received INTEGER, status TEXT, seen TEXT NOT NULL,
  PRIMARY KEY(platform, po_number, warehouse, item_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_line_item ON fact_supply_line(platform, item_id, warehouse, po_date);
CREATE TABLE IF NOT EXISTS fact_dispatch(
  platform TEXT, warehouse TEXT, item_id TEXT NOT NULL, indent_date TEXT NOT NULL, po_number TEXT,
  asked INTEGER, delivered INTEGER, status TEXT, stock_status TEXT, remark TEXT, seen TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_dispatch_item ON fact_dispatch(platform, item_id, warehouse, indent_date);
CREATE INDEX IF NOT EXISTS ix_dispatch_date ON fact_dispatch(indent_date);
CREATE TABLE IF NOT EXISTS supply_files(name TEXT PRIMARY KEY, size INTEGER, mtime INTEGER);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""
DATA_TABLES = ("fact_sales", "fact_listed", "fact_listing", "fact_size", "fact_supply", "fact_stock", "rollup_sales_day",
               "rollup_listing_day", "rollup_size_day", "dim_product", "dim_city",
               "dim_warehouse", "fact_supply_line", "fact_dispatch", "supply_files")

AUTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL,
  role TEXT NOT NULL, pages TEXT NOT NULL, disabled INTEGER NOT NULL DEFAULT 0,
  must_change INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf TEXT NOT NULL,
  created_at REAL NOT NULL, last_seen REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, username TEXT, ip TEXT, ok INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ix_attempts ON attempts(username, ts);
CREATE INDEX IF NOT EXISTS ix_attempts_ip ON attempts(ip, ts);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, event TEXT NOT NULL, username TEXT,
  ip TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit(ts);
"""


def open_data_rw(path):
    """For the engine only. Autocommit mode, so loaders control transactions themselves."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


LISTED_DB = None        # set by create_app from Config.listed_db: fact_listed in a file of its own, or in memory (online)


def hold_in_memory(raw, name):
    """Keep a database (its bytes) in memory, shared by every connection of this process. Returns its
    address, for LISTED_DB, and the connection that must stay open to keep it."""
    address = f"file:/{name}?vfs=memdb"
    keep = sqlite3.connect(address, uri=True, check_same_thread=False)
    src = sqlite3.connect(":memory:")
    src.deserialize(raw)
    src.backup(keep)
    src.close()
    return address, keep


def open_data_ro(path):
    """For the API: refuses writes, and fails if the file is missing."""
    conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    if LISTED_DB:
        conn.execute("ATTACH ? AS listed", (LISTED_DB if LISTED_DB.startswith("file:")
                                             else f"file:{Path(LISTED_DB).as_posix()}?mode=ro&immutable=1",))
        conn.execute(conn.execute("SELECT sql FROM listed.listed_view").fetchone()[0])
    conn.execute("PRAGMA query_only=ON")
    return conn


def init_data_schema(conn):
    old = conn.execute("PRAGMA user_version").fetchone()[0]
    if 0 < old < DATA_VERSION:
        # Older layout: the data is rebuilt from the summary files (api/build_db.py), so drop and recreate.
        for t in DATA_TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.executescript(DATA_SCHEMA)
    conn.execute(f"PRAGMA user_version={DATA_VERSION}")


_auth_ready = set()
_lock = threading.Lock()


def open_auth(path):
    """auth.db is the only file the API writes. Created on first use. Online it is Postgres (api/pg.py)."""
    if pg.is_pg(path):
        return pg.open_pg(path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    with _lock:
        if path not in _auth_ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(AUTH_SCHEMA)
            _auth_ready.add(path)
    return conn
