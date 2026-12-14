"""The per-day rollups (date x platform x city, no product) are rebuilt with their day, inside
the same transaction, so they always equal the detail rows (design section 3, rollup_day)."""
import pytest

from api import db as dbmod
from api import loader
from tests.api import small_db


@pytest.fixture
def conn(tmp_path):
    small_db.make(tmp_path / "h.db")
    c = dbmod.open_data_rw(str(tmp_path / "h.db"))
    yield c
    c.close()


def detail_vs_rollup(conn):
    a = conn.execute("SELECT date, platform, city, TOTAL(gmv), TOTAL(units), TOTAL(listing_sum) FROM fact_sales "
                     "GROUP BY 1,2,3 ORDER BY 1,2,3").fetchall()
    b = conn.execute("SELECT date, platform, city, gmv, units, listing_sum FROM rollup_sales_day ORDER BY 1,2,3").fetchall()
    c = conn.execute("SELECT date, platform, city, TOTAL(listing_sum), TOTAL(listing_count) FROM fact_listing "
                     "GROUP BY 1,2,3 ORDER BY 1,2,3").fetchall()
    d = conn.execute("SELECT date, platform, city, listing_sum, listing_count FROM rollup_listing_day ORDER BY 1,2,3").fetchall()
    e = conn.execute("SELECT date, platform, city, TOTAL(category_size_sp) FROM fact_size GROUP BY 1,2,3 ORDER BY 1,2,3").fetchall()
    f = conn.execute("SELECT date, platform, city, category_size_sp FROM rollup_size_day ORDER BY 1,2,3").fetchall()
    return (a, c, e), (b, d, f)


def test_rollups_match_detail_after_load(conn):
    detail, rollup = detail_vs_rollup(conn)
    assert detail == rollup and rollup[0]


def test_rollups_follow_a_replaced_day(conn):
    loader.replace_day(conn, "fact_sales", "2026-10-01",
                       [("2026-10-01", "Blinkit", "Delhi", "0", 7.0, 7.0, 1, 1.0, 0.0, 0, 0.0, 0)])
    loader.replace_day(conn, "fact_listing", "2026-10-02", [])
    detail, rollup = detail_vs_rollup(conn)
    assert detail == rollup
    assert conn.execute("SELECT COUNT(*) FROM rollup_sales_day WHERE date='2026-10-01'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM rollup_listing_day WHERE date='2026-10-02'").fetchone()[0] == 0


def test_fact_tables_are_stored_in_key_order(conn):
    for t in ("fact_sales", "fact_listing", "fact_size", "rollup_sales_day"):
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,)).fetchone()[0]
        assert "WITHOUT ROWID" in sql, t
