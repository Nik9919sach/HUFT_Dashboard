"""Where it happened: each planted problem must be found, and nothing else blamed."""
import numpy as np
import pandas as pd
import pytest

from api.filters import Filter
from api.rca import drill as dr
from api.rca import expected as ex
from api.rca import scope as sc
from tests.api import rca_db
from tests.api.rca_db import day

BACKS = (4, 3, 2, 1)
REGION = {"Delhi": "North", "Agra": "North", "Hyderabad": "South", "Bengaluru": "South", "Kochi": "South",
          "Pune": "West", "Mumbai": "West", "Surat": "West", "Kolkata": "East", "Patna": "East"}
PRODUCT = {str(i): (f"Brand {i // 4}", f"Category {i // 2}", f"Variant {i}", "1 kg") for i in range(12)}
NAMES = dr.Names(REGION, PRODUCT)
WEEK5 = Filter(day(28), day(34))


def grid(change=lambda city, product: 1.0, platform="Blinkit", net=10000.0):
    """Every city sells every variant, the same each week, then the last week times change()."""
    out = []
    for back in (*BACKS, 0):
        for c in REGION:
            for p in PRODUCT:
                k = change(c, p) if back == 0 else 1.0
                out.append((back, platform, c, p, net * k / 0.8, net * k, 50 * k))
    return pd.DataFrame(out, columns=["back", "platform", "city", "product", "gmv", "net_sales", "units"])


def drilled(rows):
    e = ex.expected_sales(rows, [sc.Window(b, "", "") for b in BACKS])
    t = dr.table(rows, e, NAMES)
    return t, dr.path(t, e), e


def followed(path, level):
    return [i for lv in path.levels if lv.by == level for i in lv.followed]


# ---------------------------------------------------------------- one level
def test_level_gives_gap_change_share_and_weight():
    t, _, _ = drilled(grid(lambda c, p: 0.5 if c == "Delhi" else 1.0))
    row = dr.level(t, "city").set_index("city").loc["Delhi"]
    assert (row.n0, row.n1, row.gap) == pytest.approx((120000, 60000, -60000))
    assert (row.change_pct, row.share_pct, row.weight) == pytest.approx((-50, 100, 10))


@pytest.mark.parametrize("by", ["platform", "region", "city", "brand", "category", "variant"])
def test_every_level_adds_up_to_the_gap(by):
    t, _, e = drilled(grid(lambda c, p: 0.7 if c == "Pune" else 1.1))
    lv = dr.level(t, by)
    assert lv.gap.sum() == pytest.approx(e.actual - e.expected)
    assert lv.n0.sum() == pytest.approx(e.expected)


def test_shares_stay_within_0_and_100_when_rises_and_falls_cancel():
    t, _, _ = drilled(grid(lambda c, p: {"Delhi": 0.5, "Pune": 1.49}.get(c, 1.0)))
    lv = dr.level(t, "city").set_index("city")
    assert lv.share_pct.between(0, 100).all()
    assert (lv.share_pct["Delhi"], lv.share_pct["Pune"]) == pytest.approx((100, 100))


def test_level_within_looks_only_inside_that_item():
    t, _, _ = drilled(grid(lambda c, p: 0.5 if c == "Kochi" else 1.0))
    lv = dr.level(t, "city", within={"region": "South"})
    assert set(lv.city) == {"Hyderabad", "Bengaluru", "Kochi"}
    assert lv.set_index("city").weight["Kochi"] == pytest.approx(3)


def test_a_variant_keeps_its_platform_and_name():
    t, _, _ = drilled(grid())
    first = dr.level(t, "variant").iloc[0]
    assert {"platform", "product", "name", "size"} <= set(first.index)


def test_an_unknown_level_is_refused():
    t, _, _ = drilled(grid())
    with pytest.raises(ValueError):
        dr.level(t, "warehouse")


def test_a_city_or_variant_without_a_name_is_other():
    rows = pd.concat([grid(), pd.DataFrame([(0, "Blinkit", "Nowhere", "99", 100.0, 80.0, 1)], columns=grid().columns)])
    t, _, _ = drilled(rows)
    assert "Other" in set(dr.level(t, "region").region) and "Other" in set(dr.level(t, "brand").brand)


# ---------------------------------------------------------------- the path
def test_one_variant_missing_in_south_is_named():
    _, path, _ = drilled(grid(lambda c, p: 0.0 if REGION[c] == "South" and p == "5" else 1.0))
    assert path.verdict == "normal"      # 3 of 120 pieces is 2.5% of sales, inside the normal range
    _, path, _ = drilled(grid(lambda c, p: 0.0 if REGION[c] == "South" and p in ("4", "5") else 0.99))
    assert path.verdict == "found"
    assert followed(path, "region") == ["South"]
    assert followed(path, "brand") == ["Brand 1"]
    assert followed(path, "category") == ["Category 2"]
    assert sorted(followed(path, "variant")) == [("Blinkit", "4"), ("Blinkit", "5")]


def test_a_fall_everywhere_is_spread_evenly():
    _, path, _ = drilled(grid(lambda c, p: 0.8))
    assert path.verdict == "spread evenly"
    assert not any(lv.followed for lv in path.levels)


def test_a_normal_week_is_within_the_normal_range():
    _, path, _ = drilled(grid(lambda c, p: 0.7 if c == "Delhi" else 1.0))
    assert path.verdict == "normal"
    assert not any(lv.followed for lv in path.levels)


def test_a_problem_in_one_city_shows_even_when_its_region_looks_fine():
    _, path, _ = drilled(grid(lambda c, p: {"Hyderabad": 0.0, "Bengaluru": 1.4, "Kochi": 1.4}.get(c, 0.93)))
    assert followed(path, "region") == [] and followed(path, "city") == ["Hyderabad"]


def test_a_level_with_one_item_is_skipped():
    _, path, _ = drilled(grid(lambda c, p: 0.8))
    assert [lv.by for lv in path.levels if lv.skipped] == ["platform"]


def test_a_rise_is_followed_the_same_way():
    _, path, _ = drilled(grid(lambda c, p: 2.0 if c == "Mumbai" else 1.0))
    assert path.verdict == "found" and followed(path, "city") == ["Mumbai"]


def test_items_too_small_to_judge_are_not_followed():
    rows = grid(lambda c, p: 0.0 if c == "Patna" else 1.0)
    rows["units"] /= 100          # 6 units a city
    _, path, _ = drilled(rows)
    assert followed(path, "city") == []


def test_a_new_variant_that_makes_the_rise_is_followed():
    rows = pd.concat([grid(), pd.DataFrame([(0, "Blinkit", c, "99", 12500.0, 10000.0, 50) for c in REGION],
                                           columns=grid().columns)])
    _, path, _ = drilled(rows)
    assert followed(path, "variant") == [("Blinkit", "99")]


# ---------------------------------------------------------------- the short list
def test_short_list_marks_the_crossed_places_and_variants_as_standing_out():
    t, path, _ = drilled(grid(lambda c, p: 0.0 if REGION[c] == "South" and p in ("4", "5") else 0.99))
    s = dr.short_list(t, path)
    crossed = {(c, p) for c in ("Hyderabad", "Bengaluru", "Kochi") for p in "45"}
    assert s.why == "found" and len(s.rows) == 10
    assert {(r.city, r.product) for r in s.rows.head(6).itertuples()} == crossed
    assert {(r.city, r.product) for r in s.rows.itertuples() if r.stands_out} == crossed


def test_short_list_keeps_a_big_pair_outside_the_places_that_stand_out():
    """Client review C2: Bengaluru was 30% of the Zepto gap but sat just under the cutoff, so it was left out.
    The short list now takes the biggest pairs across every place and product."""
    t, path, _ = drilled(grid(lambda c, p: 0.0 if REGION[c] == "South" and p in ("4", "5") else 0.2 if (c, p) == ("Mumbai", "7") else 1.0))
    assert "Mumbai" not in followed(path, "city")
    s = dr.short_list(t, path)
    row = s.rows[(s.rows.city == "Mumbai") & (s.rows["product"] == "7")]
    assert len(row) == 1 and not row.stands_out.iloc[0]
    assert list(s.rows.gap.abs()) == sorted(s.rows.gap.abs(), reverse=True)


def test_short_list_drops_a_cross_that_misses_most_of_the_gap():
    # Pune fell a little on everything and variant 3 fell everywhere. Together they are one small piece.
    t, path, e = drilled(grid(lambda c, p: 0.5 if p == "3" else 0.8 if c == "Pune" else 1.0))
    assert followed(path, "city") == ["Pune"] and followed(path, "variant") == [("Blinkit", "3")]
    s = dr.short_list(t, path)
    assert s.why == "found" and set(s.rows["product"]) == {"3"} and len(s.rows) == 10
    assert s.rows.gap.sum() / (e.actual - e.expected) > 0.5


def test_short_list_is_only_the_biggest_when_spread_evenly():
    t, path, _ = drilled(grid(lambda c, p: 0.8))
    s = dr.short_list(t, path)
    assert s.why == "biggest" and len(s.rows) == 10 and not s.rows.stands_out.any()


def test_short_list_is_empty_in_a_normal_week():
    t, path, _ = drilled(grid(lambda c, p: 0.99))
    assert dr.short_list(t, path).rows.empty


def test_short_list_never_lists_a_rise_when_sales_fell():
    t, path, _ = drilled(grid(lambda c, p: (0.3 if p != "0" else 1.5) if c == "Delhi" else 1.0))
    s = dr.short_list(t, path)
    assert (s.rows.gap < 0).all() and "0" not in set(s.rows["product"])


# ---------------------------------------------------------------- hidden movers and days
def test_hidden_movers_show_in_a_normal_week():
    t, path, _ = drilled(grid(lambda c, p: {"Hyderabad": 0.8, "Pune": 1.2}.get(c, 1.0)))
    movers = dr.hidden_movers(t)
    assert path.verdict == "normal"
    assert set(movers["city"].city) == {"Hyderabad", "Pune"}
    assert movers["variant"].empty


def test_an_item_that_always_swings_is_not_a_mover():
    rows = grid()
    swing = {4: 0.6, 3: 1.4, 2: 0.7, 1: 1.3, 0: 0.8}
    at = rows.city == "Kochi"
    for col in ("gmv", "net_sales", "units"):
        rows.loc[at, col] *= rows.loc[at, "back"].map(swing)
    t, _, _ = drilled(rows)
    assert dr.hidden_movers(t)["city"].empty


def noisy(seed, planted=None):
    """80 cities that swing by about 8% a week for no reason."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(80):
        for back in (*BACKS, 0):
            net = 10000 * rng.normal(1, 0.08) * (0.4 if back == 0 and i == planted else 1)
            out.append((back, "Blinkit", f"C{i}", str(i % 12), net / 0.8, net, net / 160))
    return drilled(pd.DataFrame(out, columns=grid().columns))[0]


def test_random_swings_do_not_fill_the_hidden_movers():
    """Under one false mark a week. A plain range from each city's own four weeks marks 10 a week."""
    assert sum(len(dr.hidden_movers(noisy(seed))["city"]) for seed in range(5)) < 5


def test_a_real_drop_still_stands_out_from_the_swings():
    for seed in range(5):
        assert dr.hidden_movers(noisy(seed, planted=7))["city"].iloc[0].city == "C7"


def test_days_add_up_and_the_bad_day_is_marked(tmp_path):
    sales = rca_db.weekly("Blinkit", "Delhi", "0", [70e3] * 5) + rca_db.weekly("Zepto", "Delhi", "2", [35e3] * 5)
    sales = [(d, p, c, v, g / 2, n / 2, u // 2) if d == day(30) else (d, p, c, v, g, n, u) for d, p, c, v, g, n, u in sales]
    conn = rca_db.make(tmp_path / "h.db", sales)
    wins = sc.windows(WEEK5, sc.days_with_data(conn, WEEK5))
    e = ex.expected_sales(ex.read_sales(conn, WEEK5, wins), wins)
    d = dr.days(dr.read_days(conn, WEEK5, wins), e, WEEK5, wins)
    assert list(d.day) == [day(n) for n in range(28, 35)]
    assert d.gap.sum() == pytest.approx(e.actual - e.expected)
    assert list(d.day[d.outside]) == [day(30)]


def test_days_keep_a_day_that_sold_nothing(tmp_path):
    sales = [s for s in rca_db.weekly("Blinkit", "Delhi", "0", [70e3] * 5) if s[0] != day(30)]
    sales += rca_db.weekly("Blinkit", "Pune", "1", [70e3] * 5)
    conn = rca_db.make(tmp_path / "h.db", sales)
    f = Filter(day(28), day(34), cities=("Delhi",))
    wins = sc.windows(f, sc.days_with_data(conn, f))
    e = ex.expected_sales(ex.read_sales(conn, f, wins), wins)
    d = dr.days(dr.read_days(conn, f, wins), e, f, wins).set_index("day")
    assert (d.n0[day(30)], d.n1[day(30)]) == pytest.approx((10000, 0))
    assert d.outside[day(30)]


def test_names_come_from_the_database(tmp_path):
    n = dr.read_names(rca_db.make(tmp_path / "h.db", rca_db.weekly("Blinkit", "Delhi", "0", [70e3])))
    assert n.region["Pune"] == "West" and n.product["1"] == ("B2", "Cat Food", "Var 1", "1 kg")
