"""Phase 3 acceptance: api/metrics.py gives the same answers as the page's JavaScript for every
reference case (tests/reference/reference.json), on the real 30-day database."""
import pytest

from api import build_db
from api import db as dbmod
from api import metrics as M
from api.filters import parse_filter
from tests.api import refcheck as rc

pytestmark = rc.SKIP


@pytest.fixture(scope="module")
def ref():
    return rc.load_reference()


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    path = tmp_path_factory.mktemp("real") / "huft.db"
    build_db.build(rc.SUMMARIES, path)
    c = dbmod.open_data_ro(str(path))
    yield c
    c.close()


def known(conn):
    return {"platforms": set(M.PLATFORM_ORDER), "cities": set(M.all_cities(conn)),
            "brands": {r[0] for r in conn.execute("SELECT DISTINCT brand FROM dim_product")},
            "categories": {r[0] for r in conn.execute("SELECT DISTINCT category FROM dim_product")},
            "products": {r[0] for r in conn.execute("SELECT variant FROM dim_product")}}


def cases():
    return [c["name"] for c in rc.load_reference()["cases"]] if rc.HAVE else []


def no_mix(m):
    return {k: v for k, v in m.items() if k != "platform_mix"}


@pytest.mark.parametrize("name", cases())
def test_home_numbers_match(conn, ref, name):
    case = next(c for c in ref["cases"] if c["name"] == name)
    h = case["home"]
    f = parse_filter(case["request"], known(conn))
    plats = M.ordered_platforms(conn, f)
    every = M.all_platforms(conn)
    rc.same(M.top_line(conn, f), no_mix(h["top"]), "top")
    per = M.top_lines_by_platform(conn, f, plats)
    rc.same([{"platform": p, "m": per[p]} for p in plats],
            [{"platform": x["platform"], "m": no_mix(x["m"])} for x in h["perPlatform"]], "perPlatform")
    rc.same(M.top_line(conn, M.with_(f, platforms=every)), h["allSales"], "allSales")
    all_units = M.top_line(conn, M.with_(f, platforms=every))["units_sold"]
    rc.same(M.platform_mix_of(plats, lambda p: per[p]["units_sold"], lambda: all_units), h["mix"], "mix")
    rc.same(M.city_table(conn, f), h["cityRows"], "cityRows")
    rc.same(M.platform_table(conn, f), h["platformTable"], "platformTable")
    rc.same(M.region_totals(conn, f), h["regions"], "regions")
    regions = [x["region"] for x in h["regionTop"]]
    by_region = M.top_lines_by(conn, f, "region", regions)
    rc.same([{"region": r, "m": by_region[r]} for r in regions],
            [{"region": x["region"], "m": x["m"]} for x in h["regionTop"]], "regionTop")
    cities = [x["city"] for x in h["cityTop"]]
    by_city = M.top_lines_by(conn, f, "city", cities)
    rc.same([{"city": c, "m": by_city[c]} for c in cities], h["cityTop"], "cityTop")


@pytest.mark.parametrize("name", cases())
def test_supply_numbers_match(conn, ref, name):
    case = next(c for c in ref["cases"] if c["name"] == name)
    h = case["home"]
    f = parse_filter(case["request"], known(conn))
    sp = M.supply_platforms(conn)
    assert sp == ref["supplyPlatforms"]
    covered = [p for p in M.ordered_platforms(conn, f) if p in sp]
    assert covered == h["covered"]
    g = M.with_(f, platforms=covered)
    rc.same(M.supply_top_line(conn, g), h["supplyTop"], "supplyTop")
    rc.same(M.supply_by(conn, g, "platform", covered), h["supplyPer"], "supplyPer")
    rc.same(M.supply_city_table(conn, g), h["supplyCities"], "supplyCities")
    rc.same(M.supply_platform_table(conn, g), h["supplyPlatformTable"], "supplyPlatformTable")
    regions = [x["region"] for x in h["supplyRegionTop"]]
    by_region = M.supply_by(conn, g, "region", regions)
    rc.same([{"region": r, "m": by_region[r]} for r in regions], h["supplyRegionTop"], "supplyRegionTop")


REFERENCE_MIN_MONTHS = 3
TREND_CASES = [(c["name"], i) for c in (rc.load_reference()["cases"] if rc.HAVE else []) for i in range(len(c["trends"]))]


@pytest.mark.parametrize("name,i", TREND_CASES)
def test_trend_series_match(conn, ref, name, i):
    case = next(c for c in ref["cases"] if c["name"] == name)
    t = case["trends"][i]
    f = parse_filter(case["request"], known(conn))
    sales_dates = [r[0] for r in conn.execute("SELECT DISTINCT date FROM fact_sales ORDER BY date")]
    supply_dates = [r[0] for r in conn.execute("SELECT DISTINCT po_date FROM fact_supply ORDER BY po_date")]
    assert sales_dates == ref["dates"]["sales"] and supply_dates == ref["dates"]["supply"]
    inside = lambda ds: [d for d in ds if t["from"] <= d <= t["to"]]
    assert M.months_covered(inside(sales_dates)) == t["sales_months"]
    # The reference was saved when Monthly needed 3 months, so its cases follow that old rule.
    gated = lambda ds: t["grain"] == "month" and M.months_covered(inside(ds)) < REFERENCE_MIN_MONTHS
    sp = [] if gated(sales_dates) else M.periods(sales_dates, t["grain"], t["from"], t["to"])
    up = [] if gated(supply_dates) else M.periods(supply_dates, t["grain"], t["from"], t["to"])
    rc.same(sp, t["sPeriods"], "sPeriods")
    rc.same(up, t["uPeriods"], "uPeriods")
    nothing = f.platforms == () or f.cities == () or f.products == ()
    sales = [] if nothing else M.sales_series(conn, f, sp, M.all_platforms(conn), t["grain"])
    rc.same(sales, t["sales"], "sales")
    supply_picked = [p for p in M.ordered_platforms(conn, f) if p in M.supply_platforms(conn)]
    supply = M.supply_series(conn, f, up, M.supply_platforms(conn), t["grain"]) if supply_picked else []
    rc.same(supply, t["supply"], "supply")
