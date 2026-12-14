import sqlite3
import pytest
from api import db as dbmod
from api import loader

SALES = ("date", "platform", "city", "product", "gmv", "net_sales", "units",
         "units_without_discount", "osa_x_units", "osa_units", "listing_sum", "listing_count")


def row(day, city="Delhi", gmv=100.0):
    return (day, "Blinkit", city, "V1", gmv, 80.0, 2, 1, 1.0, 2, 3.0, 4)


@pytest.fixture
def conn(tmp_path):
    c = dbmod.open_data_rw(str(tmp_path / "h.db"))
    dbmod.init_data_schema(c)
    return c


def test_all_tables_and_indexes_exist(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"fact_sales", "fact_listing", "fact_size", "fact_supply",
            "dim_product", "dim_city", "meta"} <= tables
    for t in ("fact_sales", "fact_listing", "fact_size", "fact_supply"):
        assert conn.execute(f"PRAGMA index_list({t})").fetchall(), f"{t} has no index"


def test_schema_is_versioned_and_init_twice_is_safe(conn):
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    assert v >= 1
    dbmod.init_data_schema(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == v


def test_day_loaded_twice_does_not_double(conn):
    rows = [row("2026-10-01"), row("2026-10-01", "Pune")]
    loader.replace_day(conn, "fact_sales", "2026-10-01", rows)
    loader.replace_day(conn, "fact_sales", "2026-10-01", rows)
    assert conn.execute("SELECT COUNT(*), SUM(gmv) FROM fact_sales").fetchone() == (2, 200.0)


def test_replace_day_only_touches_that_day(conn):
    loader.replace_day(conn, "fact_sales", "2026-10-01", [row("2026-10-01")])
    loader.replace_day(conn, "fact_sales", "2026-10-02", [row("2026-10-02")])
    loader.replace_day(conn, "fact_sales", "2026-10-02", [row("2026-10-02", gmv=5.0)])
    assert conn.execute("SELECT date, gmv FROM fact_sales ORDER BY date").fetchall() == [
        ("2026-10-01", 100.0), ("2026-10-02", 5.0)]


def test_failed_load_leaves_data_as_it_was(conn):
    loader.replace_day(conn, "fact_sales", "2026-10-01", [row("2026-10-01")])
    bad = [row("2026-10-01", gmv=999.0), ("short", "row")]
    with pytest.raises(Exception):
        loader.replace_day(conn, "fact_sales", "2026-10-01", bad)
    assert conn.execute("SELECT gmv FROM fact_sales").fetchall() == [(100.0,)]


def test_data_version_goes_up_per_load(conn):
    loader.replace_day(conn, "fact_sales", "2026-10-01", [row("2026-10-01")])
    a = loader.data_version(conn)
    loader.replace_day(conn, "fact_sales", "2026-10-01", [row("2026-10-01")])
    assert loader.data_version(conn) == a + 1


def test_meta_tracks_min_and_max_date(conn):
    loader.replace_day(conn, "fact_sales", "2026-10-03", [row("2026-10-03")])
    loader.replace_day(conn, "fact_sales", "2026-10-01", [row("2026-10-01")])
    m = dict(conn.execute("SELECT key, value FROM meta"))
    assert m["min_date"] == "2026-10-01" and m["max_date"] == "2026-10-03"


def test_unknown_table_refused(conn):
    with pytest.raises(ValueError):
        loader.replace_day(conn, "users; DROP TABLE meta", "2026-10-01", [])


def test_api_connection_is_read_only(conn, tmp_path):
    conn.commit()
    ro = dbmod.open_data_ro(str(tmp_path / "h.db"))
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("DELETE FROM meta")
