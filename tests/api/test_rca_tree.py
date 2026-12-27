import pandas as pd
import pytest

from api import metrics
from api.filters import Filter
from api.rca import expected as ex
from api.rca import scope as sc
from api.rca import tree as tr
from tests.api import rca_db
from tests.api.rca_db import day

WEEK5 = Filter(day(28), day(34))
ENDS = ("orders", "atq", "mrp", "discount", "mix")


def frame(*rows):
    """rows: (back, platform, city, product, gmv, net_sales, units)."""
    return pd.DataFrame(rows, columns=["back", "platform", "city", "product", "gmv", "net_sales", "units"])


def tree_of(rows, backs=(4, 3, 2, 1)):
    e = ex.expected_sales(rows, [sc.Window(b, "", "") for b in backs])
    return tr.net_sales_tree(rows, e, ex.pieces(rows, e)), e


def steady(*now):
    """Four past weeks of 10 cities x 10 units at MRP 200 and 20% off, then the given week."""
    past = [(b, "Blinkit", f"C{i}", "0", 2000.0, 1600.0, 10) for b in (4, 3, 2, 1) for i in range(10)]
    return frame(*past, *now)


def effects(t):
    return {k: t[k].effect for k in ENDS}


# ---------------------------------------------------------------- what each box says
def test_worked_example_from_the_plan():
    t, _ = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 2100.0, 1575.0, 10) for i in range(9)]))
    assert effects(t) == pytest.approx({"orders": -1600, "atq": 0, "mrp": 720, "discount": -945, "mix": 0}, abs=1e-6)
    assert t["net"].effect == pytest.approx(-1825)
    assert (t["asp"].effect, t["aov"].effect) == pytest.approx((-225, -225))
    assert (t["orders"].expected, t["orders"].actual) == (10, 9)
    assert (t["mrp"].expected, t["mrp"].actual) == pytest.approx((200, 210))
    assert (t["discount"].expected, t["discount"].actual) == pytest.approx((20, 25))


def test_cheaper_products_selling_more_is_mix_not_price():
    past = [r for b in (4, 3, 2, 1) for r in [(b, "Blinkit", "Delhi", "0", 1000.0, 1000.0, 10),
                                              (b, "Blinkit", "Delhi", "1", 2000.0, 2000.0, 10)]]
    t, _ = tree_of(frame(*past, (0, "Blinkit", "Delhi", "0", 1500.0, 1500.0, 15), (0, "Blinkit", "Delhi", "1", 1000.0, 1000.0, 5)))
    assert effects(t) == pytest.approx({"orders": 0, "atq": 0, "mrp": 0, "discount": 0, "mix": -500}, abs=1e-6)


def test_fewer_units_in_the_same_cities_is_order_quantity():
    t, _ = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 1000.0, 800.0, 5) for i in range(10)]))
    assert effects(t) == pytest.approx({"orders": 0, "atq": -8000, "mrp": 0, "discount": 0, "mix": 0}, abs=1e-6)


def test_a_new_variant_has_no_price_effect():
    t, _ = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 2000.0, 1600.0, 10) for i in range(10)],
                          (0, "Blinkit", "C0", "9", 5000.0, 2500.0, 10)))
    assert (t["mrp"].effect, t["discount"].effect) == pytest.approx((0, 0), abs=1e-6)
    assert sum(effects(t).values()) == pytest.approx(2500)


def test_nothing_sold_puts_the_whole_fall_on_orders():
    rows = steady()
    t, _ = tree_of(rows)
    assert effects(t) == pytest.approx({"orders": -16000, "atq": 0, "mrp": 0, "discount": 0, "mix": 0}, abs=1e-6)
    assert t["asp"].actual is None and t["discount"].actual is None


def test_nothing_expected_puts_the_whole_rise_on_orders():
    past = [(b, "Blinkit", "Delhi", "0", 0.0, 0.0, 0) for b in (4, 3, 2, 1)]
    t, _ = tree_of(frame(*past, (0, "Blinkit", "Delhi", "0", 2000.0, 1600.0, 10)))
    assert effects(t) == pytest.approx({"orders": 1600, "atq": 0, "mrp": 0, "discount": 0, "mix": 0})
    assert t["discount"].effect_pct is None


def test_units_with_no_mrp_do_not_crash():
    t, _ = tree_of(steady((0, "Blinkit", "C0", "0", 0.0, 0.0, 10)))
    assert sum(effects(t).values()) == pytest.approx(-16000)


# ---------------------------------------------------------------- normal ranges
def test_a_price_that_keeps_rising_is_normal():
    rows = frame(*[(b, "Blinkit", "Delhi", "0", 10 * m, 10 * m, 10)
                   for b, m in ((4, 100.0), (3, 104.0), (2, 108.0), (1, 112.0), (0, 116.0))])
    t, _ = tree_of(rows)
    assert (t["asp"].expected, t["asp"].actual) == pytest.approx((116, 116))
    assert not t["asp"].outside and not t["mrp"].outside


def test_discount_is_outside_after_more_than_2_points():
    def week(off):
        return steady(*[(0, "Blinkit", f"C{i}", "0", 2000.0, 2000.0 * (1 - off), 10) for i in range(10)])
    assert tree_of(week(0.215))[0]["discount"].outside is False
    assert tree_of(week(0.225))[0]["discount"].outside is True


def test_net_box_uses_the_range_of_step_1():
    t, e = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 2000.0, 1600.0, 10) for i in range(8)]))
    assert (t["net"].low, t["net"].high, t["net"].outside) == (e.low, e.high, True)


def test_order_value_and_quantity_never_start_an_alert():
    t, _ = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 1000.0, 800.0, 5) for i in range(10)]))
    assert {k for k, b in t.items() if b.can_alert} == {"net", "orders", "asp", "mrp", "discount"}
    assert t["atq"].outside and t["aov"].outside


# ---------------------------------------------------------------- what leaves the server
def test_discount_effect_goes_out_as_a_percent_never_in_inr():
    t, _ = tree_of(steady(*[(0, "Blinkit", f"C{i}", "0", 2100.0, 1575.0, 10) for i in range(9)]))
    out = {b["key"]: b for b in tr.as_list(t)}
    assert "effect" not in out["discount"]
    assert out["discount"]["effect_pct"] == pytest.approx(-5.90625)
    assert out["mrp"]["effect"] == pytest.approx(720)
    assert [b["key"] for b in tr.as_list(t)] == ["net", "orders", "aov", "atq", "asp", "mrp", "discount", "mix"]


def test_boxes_match_the_dashboard_for_the_same_filters(tmp_path):
    conn = rca_db.make(tmp_path / "h.db", rca_db.weekly("Blinkit", "Delhi", "0", [100e3] * 5)
                       + rca_db.weekly("Zepto", "Delhi", "2", [50e3, 52e3, 49e3, 51e3, 30e3], mrp=300, off=0.1)
                       + rca_db.weekly("Blinkit", "Pune", "1", [40e3] * 5))
    wins = sc.windows(WEEK5, sc.days_with_data(conn, WEEK5))
    rows = ex.read_sales(conn, WEEK5, wins)
    e = ex.expected_sales(rows, wins)
    t = tr.net_sales_tree(rows, e, ex.pieces(rows, e))
    home = metrics.top_line(conn, metrics.normalise(conn, WEEK5))
    for box, name in (("net", "net_sales"), ("orders", "cities_where_sold"), ("aov", "aov"), ("atq", "atq"),
                      ("asp", "asp"), ("discount", "discount_pct")):
        assert t[box].actual == pytest.approx(home[name]), box
    assert sum(effects(t).values()) == pytest.approx(e.actual - e.expected, abs=0.01)
