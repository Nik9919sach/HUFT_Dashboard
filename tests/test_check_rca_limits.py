"""The alert limits check (plan step 10): planted changes, false alerts, and the band versions."""
import pandas as pd
import pytest

from api.filters import Filter
from api.rca import expected as ex
from api.rca import scope as sc
from api.rca import tree
from scripts import check_rca_limits as cl
from tests.api import rca_db
from tests.api.rca_db import day, weekly

NOW = [r for r in cl.RULES if r.name == cl.NOW][0]


def steady(blinkit, zepto=None):
    zepto = zepto or [50e3] * len(blinkit)
    return (weekly("Blinkit", "Delhi", "0", blinkit) + weekly("Blinkit", "Pune", "1", [40e3] * len(blinkit))
            + weekly("Zepto", "Delhi", "2", zepto))


def bounds(tmp_path, sales, events=()):
    return cl.bounds(rca_db.make(tmp_path / "h.db", sales), events)


def pick(b, rule=cl.NOW, scope="Blinkit", box="net", week=day(28)):
    got = b[(b.rule == rule) & (b.scope == scope) & (b.box == box) & (b.week == week)]
    assert len(got) == 1
    return got.iloc[0]


# ---------------------------------------------------------------- the limits can be changed
def test_limits_can_be_given_to_the_real_code(tmp_path):
    scope = Filter(day(28), day(34))
    conn = rca_db.make(tmp_path / "h.db", steady([100e3] * 5))
    wins = sc.windows(scope, sc.days_with_data(conn, scope))
    rows = ex.read_sales(conn, scope, wins)
    wide = ex.Limits(sales_floor=0.10, price_floor=0.06, discount_floor=4.0)
    e = ex.expected_sales(rows, wins, wide)
    assert (e.low, e.high) == pytest.approx((0.9 * 190e3, 1.1 * 190e3))
    t = tree.net_sales_tree(rows, e, ex.pieces(rows, e), wide)
    assert t["discount"].high - t["discount"].expected == pytest.approx(4.0)
    assert t["mrp"].high == pytest.approx(1.06 * t["mrp"].expected)


# ---------------------------------------------------------------- the normal range of each version
def test_the_rule_in_use_gives_the_same_range_as_a_case(tmp_path):
    sales = steady([100e3, 104e3, 103e3, 109e3, 112e3])
    conn = rca_db.make(tmp_path / "h.db", sales)
    b = cl.bounds(conn, ())
    for name, platforms in (("Total", None), ("Blinkit", ("Blinkit",))):
        scope = Filter(day(28), day(34), platforms=platforms)
        wins = sc.windows(scope, sc.days_with_data(conn, scope))
        rows = ex.read_sales(conn, scope, wins)
        e = ex.expected_sales(rows, wins)
        for key, box in tree.net_sales_tree(rows, e, ex.pieces(rows, e)).items():
            if box.can_alert:
                got = pick(b, scope=name, box=key)
                assert (got.low, got.high, got.actual) == pytest.approx((box.low, box.high, box.actual)), (name, key)


def test_lowest_to_highest_is_the_range_of_the_four_weeks(tmp_path):
    got = pick(bounds(tmp_path, steady([100e3, 104e3, 103e3, 109e3, 112e3])), rule="Lowest to highest")
    assert (got.low, got.high) == pytest.approx((140e3, 149e3))


def test_flat_band_sits_around_the_middle_of_the_four_weeks(tmp_path):
    got = pick(bounds(tmp_path, steady([100e3, 104e3, 103e3, 109e3, 112e3])), rule="Flat, 5%")
    assert (got.low, got.high) == pytest.approx((0.95 * 143.5e3, 1.05 * 143.5e3))


# ---------------------------------------------------------------- which weeks are checked
def test_only_weeks_with_all_days_on_all_platforms_are_checked(tmp_path):
    sales = [r for r in steady([100e3] * 7) if not (r[1] == "Zepto" and r[0] == day(36))]
    assert sorted(set(bounds(tmp_path, sales).week)) == [day(21), day(28), day(42)]


def test_a_week_with_a_marked_event_is_flagged_and_not_compared_with(tmp_path):
    sales = steady([100e3] * 5 + [200e3, 100e3])
    b = bounds(tmp_path, sales, [(day(36), day(37), "Sale")])
    assert set(b[b.event].week) == {day(35)}
    after = pick(b, rule="Lowest to highest", week=day(42))
    assert after.high == pytest.approx(140e3)


# ---------------------------------------------------------------- false alerts
def test_false_alerts_count_each_check_once_a_week_and_leave_event_weeks_out(tmp_path):
    b = bounds(tmp_path, steady([100e3] * 4 + [60e3, 100e3, 200e3]), [(day(43), day(43), "Sale")])
    got = cl.false_alerts(b).set_index("rule").loc[cl.NOW]
    assert got["weeks"] == 3                 # weeks 4, 5 and 6. Week 7 has the event
    assert got["alerts"] == 2                # Blinkit and the total, however many boxes were outside
    assert got["cases"] == 1                 # one week, so one case
    assert got["per_8_weeks"] == pytest.approx(2 * 8 / 3)


# ---------------------------------------------------------------- planted changes
def test_a_planted_drop_moves_sales_and_leaves_prices_alone():
    v = {"net": 80.0, "gmv": 100.0, "units": 10.0}
    assert cl.planted(v, "sales", -10) == pytest.approx({"net": 72, "asp": 8, "mrp": 10, "discount": 20})


def test_a_planted_price_rise_moves_mrp_and_asp():
    v = {"net": 80.0, "gmv": 100.0, "units": 10.0}
    assert cl.planted(v, "mrp", 10) == pytest.approx({"net": 88, "asp": 8.8, "mrp": 11, "discount": 20})


def test_a_planted_discount_change_is_in_points():
    v = {"net": 80.0, "gmv": 100.0, "units": 10.0}
    assert cl.planted(v, "discount", 5) == pytest.approx({"net": 75, "asp": 7.5, "mrp": 10, "discount": 25})


def test_caught_needs_the_right_box_on_the_right_side():
    row = dict(rule="r", scope="Total", week="w", event=False, gmv=100.0, units=10.0)
    b = pd.DataFrame([row | dict(box="net", low=76.0, high=84.0, actual=80.0),
                      row | dict(box="asp", low=0.0, high=99.0, actual=8.0),
                      row | dict(box="mrp", low=9.7, high=10.3, actual=10.0),
                      row | dict(box="discount", low=18.0, high=22.0, actual=20.0)])
    got = cl.caught(b).set_index(["change", "size"])["caught"]
    assert got["sales", -10] == 100 and got["sales", 10] == 100
    assert got["mrp", 5] == 100 and got["discount", 3] == 100
    row_above = b.assign(actual=[95.0, 8.0, 10.0, 20.0])     # already too high, so a 10% drop looks normal
    assert cl.caught(row_above).set_index(["change", "size"])["caught"]["sales", -10] == 0


# ---------------------------------------------------------------- the verdict
@pytest.mark.parametrize("drops, false, ok", [(90, 1, True), (89.9, 0, False), (100, 1.01, False)])
def test_a_version_passes_only_with_both_targets(drops, false, ok):
    assert cl.passes(drops, false) is ok


# ---------------------------------------------------------------- noisier weeks
def test_more_wobble_gives_more_false_alerts_and_the_same_seed_gives_the_same_answer(tmp_path):
    conn = rca_db.make(tmp_path / "h.db", steady([100e3] * 12))
    wide = [r for r in cl.RULES if r.name == "Trend line, 10%"][0]
    got = cl.wobble(conn, (), [NOW, wide], sizes=(0, 8), draws=5)
    five, ten = got[got["rule"] == NOW.name], got[got["rule"] == wide.name]
    assert list(five["per_8_weeks"])[0] == 0 and list(five["drops_caught"])[0] == 100
    assert list(five["per_8_weeks"])[1] > list(ten["per_8_weeks"])[1] > 0
    pd.testing.assert_frame_equal(got, cl.wobble(conn, (), [NOW, wide], sizes=(0, 8), draws=5))


# ---------------------------------------------------------------- the answer file
def answers(tmp_path):
    p = tmp_path / "e.csv"
    p.write_text("event,kind,start,end,platform\nHoli,sale,2027-03-20,2027-03-22,all\n"
                 "MRP rise,price,2027-04-01,,Instamart\nLate POs,supply,2027-03-01,2027-03-31,all\n")
    return p


def test_events_come_from_the_sale_rows_of_the_answer_file(tmp_path):
    assert cl.read_events(answers(tmp_path)) == [("2027-03-20", "2027-03-22", "Holi")]


def test_a_real_change_in_the_answer_file_is_not_a_false_alert(tmp_path):
    changes = cl.read_changes(answers(tmp_path))
    assert changes == [("2027-04-01", "price", "Instamart")]
    row = dict(rule="r", event=False, low=1.0, high=2.0, actual=3.0)
    b = pd.DataFrame([row | dict(week="2027-03-29", scope="Instamart", box="mrp"),
                      row | dict(week="2027-03-29", scope="Zepto", box="mrp"),         # another platform
                      row | dict(week="2027-04-05", scope="Instamart", box="mrp"),     # another week
                      row | dict(week="2027-04-05", scope="Total", box="net")])        # a price is no reason for this
    got = cl.false_alerts(b, changes).iloc[0]
    assert (got["alerts"], got["real"]) == (4, 1)
    assert got["per_8_weeks"] == pytest.approx(3 * 8 / 2)
