"""The small copy of huft.db for the online dashboard gives the same rows and the same held tables."""
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from api import db as dbmod
from api import insights, metrics as M
from scripts import build_online_data as online
from scripts.split_online_data import split
from tests.api import small_db


@pytest.fixture
def pair(tmp_path):
    src = small_db.make(tmp_path / "huft.db")
    conn = dbmod.open_data_rw(src)
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('data_version', '7')")
    conn.close()
    out = tmp_path / "online"
    online.build(src, out)
    M.clear_cache()
    yield src, str(out / "huft.db")
    M.clear_cache()


def rows(path, table):
    conn = dbmod.open_data_ro(path)
    try:
        return sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
    finally:
        conn.close()


@pytest.mark.parametrize("table", ["fact_sales", "fact_listed", "fact_size", "fact_supply", "rollup_sales_day", "rollup_listing_day",
                                   "rollup_size_day", "dim_product", "dim_city", "meta"])
def test_every_row_is_the_same(pair, table):
    src, small = pair
    assert rows(src, table) == rows(small, table)


def held(path):
    conn = dbmod.open_data_ro(path)
    try:
        return {"sales": M._full(conn, "rollup_sales_day"), "brand": M._dim_days(conn, "brand"), "category": M._dim_days(conn, "category"),
                "listing": M._listing_rows(conn), "product": insights._product_days(conn)}
    finally:
        conn.close()


def test_the_ready_made_tables_are_the_same(pair):
    a, b = held(pair[0]), held(pair[1])
    for name in a:
        x, y = a[name], b[name]
        assert type(x) is type(y)
        fields = x if isinstance(x, dict) else getattr(type(x), "__slots__", None) or vars(x)
        for k in fields:
            p, q = (x[k], y[k]) if isinstance(x, dict) else (getattr(x, k), getattr(y, k))
            if isinstance(p, np.ndarray):
                np.testing.assert_array_equal(p, q), (name, k)
                assert p.dtype == q.dtype, (name, k)
            else:
                assert p == q, (name, k)


def test_the_ready_made_tables_are_read_not_worked_out_again(pair, monkeypatch):
    monkeypatch.setattr(M, "_read", lambda *a, **k: pytest.fail("worked out again"))
    conn = dbmod.open_data_ro(pair[1])
    assert len(M._full(conn, "rollup_sales_day")) == 4
    conn.close()


def test_ready_made_tables_of_other_data_are_not_used(pair):
    conn = sqlite3.connect(pair[1])
    conn.execute("UPDATE meta SET value='8' WHERE key='data_version'")
    conn.commit()
    conn.close()
    conn = dbmod.open_data_ro(pair[1])
    assert M.held_file(conn, "rollup_sales_day") is None
    conn.close()


def test_a_value_that_would_change_stops_the_build(tmp_path):
    src = small_db.make(tmp_path / "huft.db")
    conn = dbmod.open_data_rw(src)
    conn.execute("UPDATE fact_sales SET net_sales = 1.0/3")
    conn.close()
    with pytest.raises(SystemExit, match="fact_sales"):
        online.build(src, tmp_path / "online")


@pytest.mark.parametrize("in_memory", [False, True])
def test_the_listed_table_can_sit_apart(pair, tmp_path, monkeypatch, in_memory):
    small = pair[1]
    before = rows(small, "fact_listed")
    size = Path(small).stat().st_size
    other = tmp_path / "listed.db"
    split(small, other)
    assert Path(small).stat().st_size < size and before
    held_open = None
    where = str(other)
    if in_memory:
        where, held_open = dbmod.hold_in_memory(other.read_bytes(), "listed_test")
        other.unlink()
    monkeypatch.setattr(dbmod, "LISTED_DB", where)
    conn = dbmod.open_data_ro(str(small))
    got = sorted(conn.execute("SELECT * FROM fact_listed").fetchall())
    assert got == sorted(before)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM fact_sales_c")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM listed.fact_listed_c")
    conn.close()
    if held_open:
        held_open.close()
