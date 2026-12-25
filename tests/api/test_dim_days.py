"""A pick of one whole brand or one whole category reads its cube rows from memory
(metrics._DimDays) instead of every variant row in SQL. The rows must be the same as the
SQL read gives, to the last digit, so every number on the page stays the same."""
import pytest

from api import db as dbmod
from api import metrics as M
from api.filters import Filter
from tests.api import insight_db, small_db

SUMS = ", ".join(f"TOTAL(s.{c})" for c in M.SALES_SUMS)


def _sql_rows(conn, products, date_from, date_to):
    marks = ",".join("?" * len(products))
    return conn.execute(f"SELECT s.date, s.platform, s.city, {SUMS} FROM fact_sales s WHERE s.date BETWEEN ? AND ? "
                        f"AND s.product IN ({marks}) GROUP BY 1, 2, 3",
                        [date_from, date_to] + list(products)).fetchall()


def _part_rows(part):
    return [(part.dv[d], part.pv[p], part.cv[c]) + tuple(v) for d, p, c, v in
            zip(part.d.tolist(), part.p.tolist(), part.c.tolist(), part.vals.tolist())]


@pytest.fixture(params=["insight", "small"])
def conn(request, tmp_path):
    M.clear_cache()
    path = (insight_db if request.param == "insight" else small_db).make(tmp_path / "huft.db")
    c = dbmod.open_data_ro(path)
    yield c
    c.close()
    M.clear_cache()


def _picks(conn):
    """Every brand and category, on every platform and on each platform alone."""
    rows = conn.execute("SELECT platform, variant, brand, category FROM dim_product").fetchall()
    plats = sorted({r[0] for r in rows})
    for col, i in (("brand", 2), ("category", 3)):
        for name in sorted({r[i] for r in rows}):
            for keep in [plats] + [[p] for p in plats]:
                vs = sorted(r[1] for r in rows if r[i] == name and r[0] in keep)
                if vs:
                    yield col, name, vs


def _dates(conn):
    d = [r[0] for r in conn.execute("SELECT DISTINCT date FROM fact_sales ORDER BY date")]
    return [(d[0], d[-1]), (d[-1], d[-1]), (d[len(d) // 2], d[-1])]


def test_one_brand_or_category_is_recognised(conn):
    for col, name, vs in _picks(conn):
        got = M._one_dim_pick(conn, tuple(vs))
        assert got is not None and got[:2] in (("brand", name), ("category", name)) or got[0] != col, (col, name, got)


def test_part_of_a_brand_is_not_a_whole_pick(conn):
    rows = conn.execute("SELECT platform, variant, brand FROM dim_product").fetchall()
    seen = 0
    for p, b in {(r[0], r[2]) for r in rows}:
        vs = sorted(v for pp, v, bb in rows if pp == p and bb == b)
        if len(vs) > 1:
            seen += 1
            got = M._one_dim_pick(conn, tuple(vs[:1]))
            assert got is None or got[:2] != ("brand", b), (p, b, got)
    assert seen


def test_memory_rows_equal_the_sql_rows_to_the_last_digit(conn):
    for col, name, vs in _picks(conn):
        one = M._one_dim_pick(conn, tuple(vs))
        for a, b in _dates(conn):
            got = _part_rows(M._dim_days(conn, one[0]).picked(one[1], one[2], a, b))
            assert got == _sql_rows(conn, vs, a, b), (col, name, a, b)


def test_the_cards_of_a_brand_pick_are_unchanged(conn):
    """The cube built from memory gives the same top line as one built from the SQL rows."""
    for col, name, vs in _picks(conn):
        for a, b in _dates(conn):
            f = Filter(a, b, brands=(name,) if col == "brand" else None,
                       categories=(name,) if col == "category" else None, products=tuple(vs))
            if M.is_estimate(conn, f, None):
                continue                      # the one-SKU rule reads SQL, as before
            M.clear_cache()
            fast = M.top_line(conn, f)
            M.clear_cache()
            real = M._one_dim_pick
            try:
                M._one_dim_pick = lambda conn, products: None      # force the SQL read
                slow = M.top_line(conn, f)
            finally:
                M._one_dim_pick = real
            assert fast == slow, (col, name, a, b)
