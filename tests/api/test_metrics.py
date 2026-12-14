"""Phase 3: one test per formula, on tests/api/small_db.py, worked out by hand.
Every ratio comes from totals after filtering, never from averaging ratios (rulebook step 6)."""
import pytest

from api import db as dbmod
from api import metrics as M
from api.filters import Filter
from tests.api import small_db

ALL = ("2026-10-01", "2026-10-02")


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    path = small_db.make(tmp_path_factory.mktemp("m") / "huft.db")
    c = dbmod.open_data_ro(path)
    yield c
    c.close()


def F(platforms=None, cities=None, products=None, brands=None, categories=None, dates=ALL):
    t = lambda v: None if v is None else tuple(v)
    return Filter(dates[0], dates[1], t(platforms), t(cities), t(brands), t(categories), t(products))


def test_gmv_net_units_are_sums(conn):
    m = M.top_line(conn, F())
    assert (m["gmv_mrp"], m["net_sales"], m["units_sold"], m["units_without_discount"]) == (2000, 1690, 20, 16.5)


def test_discount_is_from_totals(conn):
    assert M.top_line(conn, F())["discount_pct"] == pytest.approx(15.5)
    # Blinkit alone: 1 - 1250/1500
    assert M.top_line(conn, F(["Blinkit"]))["discount_pct"] == pytest.approx(100 / 6)


def test_asp_atq_aov_and_cities(conn):
    m = M.top_line(conn, F())
    assert m["cities_where_sold"] == 2
    assert m["asp"] == pytest.approx(84.5)
    assert m["atq"] == pytest.approx(10)
    assert m["aov"] == pytest.approx(845)


def test_a_city_selling_on_two_platforms_counts_once(conn):
    assert M.top_line(conn, F(dates=("2026-10-01", "2026-10-01")))["cities_where_sold"] == 2
    assert M.top_line(conn, F(["Zepto"]))["cities_where_sold"] == 2


def test_weighted_osa_and_out_of_stock(conn):
    m = M.top_line(conn, F())
    assert m["weighted_osa_pct"] == pytest.approx(85)
    assert m["out_of_stock_pct"] == pytest.approx(15)


def test_listing_counts_rows_where_nothing_sold(conn):
    assert M.top_line(conn, F())["ds_listing_pct"] == pytest.approx(390 / 7)
    assert M.top_line(conn, F(["Blinkit"]))["ds_listing_pct"] == pytest.approx(55)


def test_single_variant_listing_is_an_estimate_from_selling_rows(conn):
    m = M.top_line(conn, F(products=["0"]))
    assert m["ds_listing_estimate"] is True
    assert m["ds_listing_pct"] == pytest.approx(90)


def test_whole_group_on_its_platform_uses_the_exact_rule(conn):
    m = M.top_line(conn, F(["Blinkit"], products=["0", "1"]))
    assert m["ds_listing_estimate"] is False
    assert m["ds_listing_pct"] == pytest.approx(55)


def test_group_part_picked_across_platforms_is_an_estimate(conn):
    m = M.top_line(conn, F(products=["0", "1"]))
    assert m["ds_listing_estimate"] is True
    assert m["ds_listing_pct"] == pytest.approx(70)


def test_whole_brand_listing_is_scoped_to_the_brand(conn):
    m = M.top_line(conn, F(products=["3"], brands=["B2"]))
    assert m["ds_listing_estimate"] is False
    assert m["ds_listing_pct"] == pytest.approx(40)


def test_brand_without_products_means_that_brands_variants(conn):
    assert M.top_line(conn, F(brands=["B2"]))["units_sold"] == 2


def test_contribution_uses_category_size_only_where_the_picked_products_sold(conn):
    assert M.top_line(conn, F())["contribution_pct"] == pytest.approx(1690 / 19000 * 100)
    assert M.top_line(conn, F(products=["0"]))["contribution_pct"] == pytest.approx(8)


def test_share_of_units_is_over_all_cities_and_products(conn):
    assert M.top_line(conn, F(products=["0"]))["share_of_units_pct"] == pytest.approx(50)
    assert M.top_line(conn, F(cities=["Pune"]))["share_of_units_pct"] == pytest.approx(35)


def test_empty_ratios_are_none(conn):
    m = M.top_line(conn, F(["Instamart"]))
    assert m["units_sold"] == 0 and m["asp"] is None and m["discount_pct"] is None and m["atq"] is None


def test_nothing_picked_returns_zeros(conn):
    assert M.top_line(conn, F([]))["units_sold"] == 0
    assert M.top_line(conn, F(cities=[]))["units_sold"] == 0


def test_city_table_sorted_by_net_sales_with_shares(conn):
    rows = M.city_table(conn, F())
    assert [r["city"] for r in rows] == ["Delhi", "Pune"]
    assert rows[0]["net_sales"] == 1040 and rows[0]["platforms"] == ["Blinkit", "Zepto"]
    assert rows[0]["share_of_net_sales_pct"] == pytest.approx(1040 / 1690 * 100)


def test_platform_table_has_share_of_units(conn):
    rows = M.platform_table(conn, F())
    assert [r["platform"] for r in rows] == ["Blinkit", "Zepto"]
    assert rows[0]["share_of_units_pct"] == pytest.approx(75)


def test_region_totals(conn):
    assert M.region_totals(conn, F()) == [{"region": "North", "net": 1040, "units": 13, "cities": 1},
                                          {"region": "West", "net": 650, "units": 7, "cities": 1}]


def test_platform_mix(conn):
    mix = M.platform_mix_of(["Blinkit", "Zepto"], {"Blinkit": 15, "Zepto": 5}.get, lambda: 20)
    assert mix == {"shares": {"Blinkit": 75.0, "Zepto": 25.0}, "headline": 75.0, "lead": "Blinkit", "scope": "picked"}
    one = M.platform_mix_of(["Zepto"], {"Zepto": 5}.get, lambda: 20)
    assert one == {"shares": {"Zepto": 25.0}, "headline": 25.0, "lead": "Zepto", "scope": "all"}


def test_supply_metrics(conn):
    s = M.supply_top_line(conn, F(dates=("2026-09-01", "2026-10-31")))
    assert (s["pos_raised"], s["units_ordered"], s["units_received"], s["units_lost"]) == (3, 150, 130, 20)
    assert s["grn_fill_rate_pct"] == pytest.approx(130 / 150 * 100)
    assert s["avg_days_dispatch_to_grn"] == pytest.approx(3)


def test_supply_city_table_sorted_by_units_ordered(conn):
    rows = M.supply_city_table(conn, F(dates=("2026-09-01", "2026-10-31")))
    assert [(r["city"], r["platforms"]) for r in rows] == [("Pune", ["Zepto"]), ("Delhi", ["Instamart"])]


def test_trend_periods_are_clipped_and_labelled():
    p = M.periods(["2026-10-01", "2026-10-02", "2026-10-06"], "week", "2026-10-01", "2026-10-31")
    assert p == [{"key": "2026-09-28", "label": "Week of 28 Sep", "from": "2026-10-01", "to": "2026-10-04", "part": True},
                 {"key": "2026-10-05", "label": "Week of 5 Oct", "from": "2026-10-05", "to": "2026-10-06", "part": True}]


def test_sales_series_values_equal_top_line_over_each_period(conn):
    f = F()
    ps = M.periods(["2026-10-01", "2026-10-02"], "day", *ALL)
    series = M.sales_series(conn, f, ps, ["Blinkit", "Zepto", "Instamart"], "day")
    for s in series:
        g = F(dates=(s["period"]["from"], s["period"]["to"]))
        assert s["top"] == M.top_line(conn, g)
        assert s["perPlatform"]["Zepto"] == M.top_line(conn, F(["Zepto"], dates=(s["period"]["from"], s["period"]["to"])))


def test_concurrent_calls_build_the_cube_once(tmp_path, monkeypatch):
    import threading
    path = small_db.make(tmp_path / "c.db")
    M.clear_cache()
    calls = []
    real = M._build_cube

    def slow(conn, f):
        calls.append(1)
        import time
        time.sleep(0.2)
        return real(conn, f)

    monkeypatch.setattr(M, "_build_cube", slow)
    out = []

    def work():
        c = dbmod.open_data_ro(path)
        out.append(M.top_line(c, F())["units_sold"])
        c.close()

    ts = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == [20] * 6 and len(calls) == 1


def test_charts_of_one_click_work_out_the_series_once(tmp_path, monkeypatch):
    # Trends asks one call per chart; they all need the same per-period series, worked out once.
    import threading
    path = small_db.make(tmp_path / "s.db")
    M.clear_cache()
    calls = []
    real = M._sales_series

    def slow(*a):
        calls.append(1)
        import time
        time.sleep(0.2)
        return real(*a)

    monkeypatch.setattr(M, "_sales_series", slow)
    ps = M.periods(["2026-10-01", "2026-10-02"], "day", *ALL)
    out = []

    def work():
        c = dbmod.open_data_ro(path)
        out.append(M.sales_series(c, F(), ps, ["Blinkit", "Zepto", "Instamart"], "day")[0]["top"]["units_sold"])
        c.close()

    ts = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    first = out[0]
    assert out == [first] * 6 and len(calls) == 1
    # Another pick is worked out afresh.
    c = dbmod.open_data_ro(path)
    M.sales_series(c, F(["Zepto"]), ps, ["Blinkit", "Zepto", "Instamart"], "day")
    c.close()
    assert len(calls) == 2
