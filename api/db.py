"""Opens the two SQLite files. huft.db is read-only for the API; the engine is its only writer."""
import sqlite3
import threading
from pathlib import Path

DATA_VERSION = 1

DATA_SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_sales(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, product TEXT NOT NULL,
  gmv REAL, net_sales REAL, units INTEGER, units_without_discount REAL,
  osa_x_units REAL, osa_units INTEGER, listing_sum REAL, listing_count INTEGER);
CREATE INDEX IF NOT EXISTS ix_sales_dpc ON fact_sales(date, platform, city);
CREATE INDEX IF NOT EXISTS ix_sales_ppd ON fact_sales(platform, product, date);
CREATE TABLE IF NOT EXISTS fact_listing(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, brand TEXT NOT NULL,
  category TEXT NOT NULL, listing_sum REAL, listing_count INTEGER);
CREATE INDEX IF NOT EXISTS ix_listing ON fact_listing(date, platform, city, brand, category);
CREATE TABLE IF NOT EXISTS fact_size(
  date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL, category TEXT NOT NULL,
  category_size_sp REAL);
CREATE INDEX IF NOT EXISTS ix_size ON fact_size(date, platform, city, category);
CREATE TABLE IF NOT EXISTS fact_supply(
  po_date TEXT NOT NULL, platform TEXT NOT NULL, city TEXT NOT NULL,
  pos_raised INTEGER, po_lines INTEGER, units_ordered INTEGER, units_dispatched INTEGER,
  units_received INTEGER, closed_ordered INTEGER, closed_received INTEGER,
  units_lost INTEGER, days_sum REAL, days_lines INTEGER);
CREATE INDEX IF NOT EXISTS ix_supply ON fact_supply(po_date, platform, city);
CREATE TABLE IF NOT EXISTS dim_product(
  platform TEXT NOT NULL, variant TEXT NOT NULL, variant_no TEXT, brand TEXT, category TEXT,
  variant_name TEXT, grp TEXT, PRIMARY KEY(platform, variant));
CREATE TABLE IF NOT EXISTS dim_city(
  city TEXT PRIMARY KEY, state TEXT, region TEXT, latitude REAL, longitude REAL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""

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


def open_data_ro(path):
    """For the API: refuses writes, and fails if the file is missing."""
    conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    return conn


def init_data_schema(conn):
    conn.executescript(DATA_SCHEMA)
    conn.execute(f"PRAGMA user_version={DATA_VERSION}")


_auth_ready = set()
_lock = threading.Lock()


def open_auth(path):
    """auth.db is the only file the API writes. Created on first use."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    with _lock:
        if path not in _auth_ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(AUTH_SCHEMA)
            _auth_ready.add(path)
    return conn
