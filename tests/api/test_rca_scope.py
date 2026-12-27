import datetime as dt

import pytest

from api.envelope import ApiError
from api.filters import Filter
from api.rca import scope as sc
from tests.api import rca_db
from tests.api.rca_db import day

KNOWN = {"platforms": {"Blinkit", "Zepto"}, "cities": {"Delhi", "Pune"}}


def days(first, last):
    return {day(n) for n in range(first, last + 1)}


def test_scope_keeps_the_dashboard_filters():
    s = sc.parse_scope({"from": "2026-11-02", "to": "2026-11-08", "platforms": ["Zepto"]}, KNOWN)
    assert s == Filter("2026-11-02", "2026-11-08", platforms=("Zepto",))


def test_scope_can_be_14_days_but_not_15():
    sc.parse_scope({"from": "2026-11-02", "to": "2026-11-15"}, KNOWN)
    with pytest.raises(ApiError) as e:
        sc.parse_scope({"from": "2026-11-02", "to": "2026-11-16"}, KNOWN)
    assert (e.value.status, e.value.code) == (422, "BAD_SCOPE")
    assert "14 days" in e.value.message


def test_a_cleared_filter_is_refused():
    with pytest.raises(ApiError) as e:
        sc.parse_scope({"from": "2026-11-02", "to": "2026-11-08", "cities": []}, KNOWN)
    assert e.value.code == "BAD_SCOPE"


def test_a_week_is_compared_with_the_4_weeks_before_it():
    got = sc.windows(Filter(day(28), day(34)), days(0, 34))
    assert [(w.back, w.date_from, w.date_to) for w in got] == [
        (4, day(0), day(6)), (3, day(7), day(13)), (2, day(14), day(20)), (1, day(21), day(27))]


def test_one_day_is_compared_with_the_same_weekday():
    got = sc.windows(Filter(day(29), day(29)), days(0, 34))
    assert [w.date_from for w in got] == [day(1), day(8), day(15), day(22)]
    assert {dt.date.fromisoformat(w.date_from).weekday() for w in got} == {1}


def test_ten_days_step_back_two_weeks_so_windows_never_overlap():
    got = sc.windows(Filter(day(56), day(65)), days(0, 65))
    assert [w.date_from for w in got] == [day(0), day(14), day(28), day(42)]


def test_a_window_with_a_missing_day_is_replaced_by_an_older_one():
    got = sc.windows(Filter(day(35), day(41)), days(0, 41) - {day(23)})
    assert [w.back for w in got] == [5, 4, 3, 1]


def test_a_window_touching_an_event_is_skipped():
    got = sc.windows(Filter(day(35), day(41)), days(0, 41), events=[(day(20), day(21), "Diwali")])
    assert [w.back for w in got] == [5, 4, 1]


def test_looks_back_8_windows_at_most():
    have = days(0, 20) | days(70, 90)      # old weeks 10 or more steps back do not count
    with pytest.raises(ApiError) as e:
        sc.windows(Filter(day(84), day(90)), have)
    assert e.value.code == "NOT_ENOUGH_HISTORY"


def test_under_3_windows_says_how_many_more_are_needed():
    with pytest.raises(ApiError) as e:
        sc.windows(Filter(day(14), day(20)), days(0, 20))
    assert e.value.status == 422
    assert "found 2" in e.value.message and "1 more" in e.value.message


def test_days_with_data_needs_every_platform_that_sold_before(tmp_path):
    sales = rca_db.weekly("Blinkit", "Delhi", "0", [700] * 5)
    sales += [r for r in rca_db.weekly("Zepto", "Delhi", "2", [700] * 5) if r[0] != day(10)]
    conn = rca_db.make(tmp_path / "h.db", sales)
    assert sc.days_with_data(conn, Filter(day(28), day(34))) == days(0, 34) - {day(10)}
    assert sc.days_with_data(conn, Filter(day(28), day(34), platforms=("Blinkit",))) == days(0, 34)


def test_a_platform_that_is_new_does_not_block_the_history(tmp_path):
    sales = rca_db.weekly("Blinkit", "Delhi", "0", [700] * 5)
    sales += [r for r in rca_db.weekly("Zepto", "Delhi", "2", [700] * 5) if r[0] >= day(28)]
    conn = rca_db.make(tmp_path / "h.db", sales)
    assert day(3) in sc.days_with_data(conn, Filter(day(28), day(34)))


def test_a_day_missing_inside_the_scope_is_named_not_read_as_a_fall(tmp_path):
    sales = rca_db.weekly("Blinkit", "Delhi", "0", [700] * 5)
    sales += [r for r in rca_db.weekly("Zepto", "Delhi", "2", [700] * 5) if r[0] != day(30)]
    conn = rca_db.make(tmp_path / "h.db", sales)
    with pytest.raises(ApiError) as e:
        sc.windows(Filter(day(28), day(34)), sc.days_with_data(conn, Filter(day(28), day(34))))
    assert e.value.code == "NO_DATA" and day(30) in e.value.message


def test_a_platform_that_launches_inside_the_scope_is_not_missing_data(tmp_path):
    sales = rca_db.weekly("Blinkit", "Delhi", "0", [700] * 5)
    sales += [r for r in rca_db.weekly("Zepto", "Delhi", "2", [700] * 5) if r[0] >= day(30)]
    conn = rca_db.make(tmp_path / "h.db", sales)
    scope = Filter(day(28), day(34))
    assert len(sc.windows(scope, sc.days_with_data(conn, scope))) == 4
