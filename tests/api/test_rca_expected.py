import pytest

from api import metrics
from api.filters import Filter
from api.rca import expected as ex
from api.rca import scope as sc
from tests.api import rca_db
from tests.api.rca_db import day

WEEK5 = Filter(day(28), day(34))


def run(tmp_path, sales, scope=WEEK5):
    conn = rca_db.make(tmp_path / "h.db", sales)
    wins = sc.windows(scope, sc.days_with_data(conn, scope))
    rows = ex.read_sales(conn, scope, wins)
    return conn, rows, ex.expected_sales(rows, wins)


# ---------------------------------------------------------------- the line and the band
def test_a_steady_rise_is_carried_forward():
    assert ex.trend([(-4, 100), (-3, 103), (-2, 106), (-1, 109)]) == pytest.approx((112, 0))


def test_one_odd_week_does_not_bend_the_line():
    value, spread = ex.trend([(-4, 100), (-3, 103), (-2, 60), (-1, 109)])
    assert value == pytest.approx(112, abs=3)
    assert spread > 10


def test_a_skipped_week_keeps_its_place_on_the_line():
    assert ex.trend([(-5, 100), (-4, 110), (-1, 140)])[0] == pytest.approx(150)


def test_band_is_never_narrower_than_the_floor():
    assert ex.band(112, 0, 0.05) == pytest.approx((106.4, 117.6))


def test_band_widens_with_the_spread():
    assert ex.band(100, 10, 0.05) == pytest.approx((80, 120))


def test_band_does_not_go_below_zero():
    assert ex.band(100, 80, 0.05)[0] == 0


# ---------------------------------------------------------------- expected sales
def test_week_that_continues_the_trend_is_normal(tmp_path):
    _, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3, 103e3, 106e3, 109e3, 112e3]))
    assert (e.expected, e.actual) == pytest.approx((112e3, 112e3))
    assert (e.low, e.high) == pytest.approx((106.4e3, 117.6e3))
    assert e.outside is False


def test_week_that_drops_back_is_outside(tmp_path):
    _, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3, 103e3, 106e3, 109e3, 100e3]))
    assert e.outside is True


def test_expected_is_the_sum_of_the_platforms(tmp_path):
    _, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3, 103e3, 106e3, 109e3, 112e3])
                  + rca_db.weekly("Zepto", "Delhi", "2", [50e3, 48e3, 46e3, 44e3, 42e3]))
    assert e.platforms["Blinkit"].expected == pytest.approx(112e3)
    assert e.platforms["Zepto"].expected == pytest.approx(42e3)
    assert e.expected == pytest.approx(154e3)


def test_a_platform_with_no_past_sales_expects_zero(tmp_path):
    new = [r for r in rca_db.weekly("Zepto", "Delhi", "2", [50e3] * 5) if r[0] >= day(28)]
    _, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5) + new)
    assert e.platforms["Zepto"].expected == 0
    assert (e.expected, e.actual) == pytest.approx((100e3, 150e3))


def test_a_falling_line_never_expects_less_than_zero(tmp_path):
    _, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [90e3, 60e3, 30e3, 1e3, 1e3]))
    assert e.expected == 0


# ---------------------------------------------------------------- small pieces
def test_pieces_add_up_to_the_total(tmp_path):
    sales = (rca_db.weekly("Blinkit", "Delhi", "0", [100e3, 103e3, 106e3, 109e3, 90e3])
             + rca_db.weekly("Blinkit", "Pune", "1", [30e3, 33e3, 31e3, 39e3, 41e3])
             + rca_db.weekly("Zepto", "Delhi", "2", [50e3, 48e3, 46e3, 44e3, 42e3]))
    _, rows, e = run(tmp_path, sales)
    p = ex.pieces(rows, e)
    assert len(p) == 3
    assert p["n0"].sum() == pytest.approx(e.expected, abs=0.01)
    assert p["n1"].sum() == pytest.approx(e.actual, abs=0.01)


def test_a_variant_that_stopped_selling_stays_in_the_pieces(tmp_path):
    _, rows, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5)
                     + rca_db.weekly("Blinkit", "Pune", "1", [40e3] * 4))
    gone = ex.pieces(rows, e).set_index("product").loc["1"]
    assert (gone.n0, gone.n1) == pytest.approx((40e3, 0))


def test_a_variant_sold_in_one_week_only_counts_the_other_weeks_as_zero(tmp_path):
    _, rows, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5)
                     + rca_db.weekly("Blinkit", "Pune", "1", [40e3]))
    p = ex.pieces(rows, e)
    share = p.set_index("product").n0
    assert share["1"] / share["0"] == pytest.approx(0.1)      # 40 over 4 weeks against 400


def test_actual_matches_the_home_card_for_the_same_filters(tmp_path):
    scope = Filter(day(28), day(34), cities=("Delhi",), brands=("B1",))
    conn, _, e = run(tmp_path, rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5)
                     + rca_db.weekly("Blinkit", "Delhi", "1", [70e3] * 5)
                     + rca_db.weekly("Zepto", "Pune", "2", [60e3] * 5)
                     + rca_db.weekly("Zepto", "Delhi", "2", [20e3] * 5), scope)
    assert e.actual == pytest.approx(120e3)
    assert e.actual == pytest.approx(metrics.top_line(conn, metrics.normalise(conn, scope))["net_sales"])


@pytest.mark.parametrize("picked", [{}, {"platforms": ("Blinkit",)}, {"products": ("0",)}, {"brands": ("B1",)}])
def test_reading_goes_by_date_not_through_a_whole_platform(tmp_path, picked):
    """Through the platform index one Blinkit week took 46 s on 90 days. By date it takes under 1 s."""
    conn = rca_db.make(tmp_path / "h.db", rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5))
    sql, params = ex.sales_sql(Filter(day(28), day(34), **picked))
    plan = " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params))
    assert "fact_sales USING PRIMARY KEY (date>" in plan
