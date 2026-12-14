import pytest
from api.envelope import ApiError
from api.filters import parse_filter, build_where

KNOWN = {
    "platforms": {"Blinkit", "Zepto", "Instamart"},
    "cities": {"Delhi", "Pune"},
    "brands": {"KAGEN NATIT"},
    "categories": {"Dog Food"},
    "products": {"V1", "V2"},
}
BODY = {"from": "2026-10-01", "to": "2026-10-01", "platforms": ["Blinkit"], "cities": None}


def test_null_means_no_filter_and_empty_list_means_nothing():
    f = parse_filter({**BODY, "cities": None, "brands": []}, KNOWN)
    assert f.cities is None and f.brands == () and f.nothing_picked is True
    assert parse_filter(BODY, KNOWN).nothing_picked is False


def test_missing_keys_are_no_filter():
    f = parse_filter({"from": "2026-10-01", "to": "2026-10-02"}, KNOWN)
    assert f.platforms is None and f.products is None


def test_unknown_value_is_422_with_name():
    with pytest.raises(ApiError) as e:
        parse_filter({**BODY, "cities": ["Dehli"]}, KNOWN)
    assert e.value.status == 422 and e.value.code == "BAD_FILTER" and "Dehli" in e.value.message


@pytest.mark.parametrize("frm,to", [("2026-13-01", "2026-10-01"), ("x", "y"), ("2026-10-05", "2026-10-01")])
def test_bad_dates(frm, to):
    with pytest.raises(ApiError) as e:
        parse_filter({**BODY, "from": frm, "to": to}, KNOWN)
    assert e.value.status == 422


def test_list_caps():
    big = {**KNOWN, "cities": {f"c{i}" for i in range(500)}}
    with pytest.raises(ApiError):
        parse_filter({**BODY, "cities": [f"c{i}" for i in range(401)]}, big)
    big["products"] = {f"p{i}" for i in range(2500)}
    with pytest.raises(ApiError):
        parse_filter({**BODY, "products": [f"p{i}" for i in range(2001)]}, big)


def test_wrong_types_rejected():
    with pytest.raises(ApiError):
        parse_filter({**BODY, "platforms": "Blinkit"}, KNOWN)
    with pytest.raises(ApiError):
        parse_filter("not a dict", KNOWN)


def test_duplicates_collapse_and_order_is_stable():
    f = parse_filter({**BODY, "platforms": ["Zepto", "Blinkit", "Zepto"]}, KNOWN)
    assert f.platforms == ("Blinkit", "Zepto")


def test_where_uses_bound_parameters_only():
    f = parse_filter({**BODY, "platforms": ["Blinkit", "Zepto"], "cities": ["Delhi"]}, KNOWN)
    sql, params = build_where(f)
    assert "Blinkit" not in sql and "Delhi" not in sql and "2026" not in sql
    assert sql.count("?") == len(params)
    assert params[:2] == ["2026-10-01", "2026-10-01"]
    assert "Delhi" in params and "Zepto" in params


def test_where_without_filters_is_just_dates():
    sql, params = build_where(parse_filter({"from": "2026-10-01", "to": "2026-10-01"}, KNOWN))
    assert sql.count("?") == 2 and len(params) == 2


def test_where_works_in_sqlite():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE fact_sales(date, platform, city, product, units)")
    c.executemany("INSERT INTO fact_sales VALUES(?,?,?,?,?)", [
        ("2026-10-01", "Blinkit", "Delhi", "V1", 2), ("2026-10-01", "Zepto", "Pune", "V2", 3),
        ("2026-10-02", "Blinkit", "Delhi", "V1", 7)])
    f = parse_filter({**BODY, "platforms": ["Blinkit"]}, KNOWN)
    sql, params = build_where(f)
    assert c.execute(f"SELECT SUM(units) FROM fact_sales WHERE {sql}", params).fetchone()[0] == 2
