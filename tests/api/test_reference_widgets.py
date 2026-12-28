"""Phase 4 acceptance: every Home and Trends endpoint gives the JavaScript's answers for every
reference case, through HTTP with a signed-in user (tests/reference/reference.json)."""
import pytest
from cryptography.fernet import Fernet

from api import build_db
from api import db as dbmod
from api import metrics as M
from api.app import create_app
from api.auth import store
from api.config import Config
from tests.api import refcheck as rc
from tests.api.conftest import Clock, csrf, login

pytestmark = rc.SKIP
AV = ("out_of_stock_pct", "weighted_osa_pct", "ds_listing_pct")


@pytest.fixture(scope="module")
def ref():
    return rc.load_reference()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    d = tmp_path_factory.mktemp("w")
    build_db.build(rc.SUMMARIES, d / "huft.db")
    cfg = Config(data_db=str(d / "huft.db"), auth_db=str(d / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, rate_per_min=100000, clock=Clock())
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "viewer1", "correct-horse-battery", role="viewer", now=cfg.clock())
    conn.close()
    c = create_app(cfg).test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def data(c, path, body):
    r = c.post("/api/v1" + path, json=body, headers=c.h)
    assert r.status_code == 200, (path, r.get_json())
    return r.get_json()["data"]


def pick(m, keys):
    return {k: m[k] for k in keys}


NAMES = [c["name"] for c in rc.load_reference()["cases"]] if rc.HAVE else []


@pytest.mark.parametrize("name", NAMES)
def test_home_endpoints(client, ref, name):
    case = next(c for c in ref["cases"] if c["name"] == name)
    h, body = case["home"], case["request"]
    d = data(client, "/home/cards/sales", body)
    rc.same(d["top"], h["top"], "cards.top")
    rc.same(d["per_platform"], h["perPlatform"], "cards.per_platform")
    rc.same(d["all_platforms"], h["allSales"], "cards.all_platforms")
    rc.same(d["mix"], h["mix"], "cards.mix")
    d = data(client, "/home/cards/availability", body)
    rc.same(d["top"], pick(h["top"], AV), "avail.top")
    rc.same(d["per_platform"], [{"platform": p["platform"], "m": pick(p["m"], AV)} for p in h["perPlatform"]], "avail.per")
    rc.same(d["all_platforms"], pick(h["allSales"], AV), "avail.all")
    d = data(client, "/home/cards/supply", body)
    rc.same(d["covered"], h["covered"], "supply.covered")
    rc.same(d["top"], h["supplyTop"], "supply.top")
    rc.same(d["per_platform"], [{"platform": p, "m": h["supplyPer"][p]} for p in h["covered"]], "supply.per")
    rc.same(data(client, "/home/platform-table", body)["rows"], h["platformTable"], "platform-table")
    rc.same(rc.by_sales(data(client, "/home/city-table", body)["rows"]), rc.by_sales(h["cityRows"]), "city-table")
    rc.same(data(client, "/home/charts/platforms", body)["rows"],
            [p for p in h["perPlatform"] if p["m"]["net_sales"] > 0], "charts.platforms")
    rc.same(data(client, "/home/charts/regions", body)["rows"], h["regions"], "charts.regions")
    rc.same(data(client, "/home/charts/top-cities", body)["rows"], h["cityRows"][:10], "charts.top-cities")
    rc.same(data(client, "/home/availability/by-platform", body)["rows"],
            [{"platform": p["platform"], "m": pick(p["m"], AV)} for p in h["perPlatform"]], "avail.by-platform")
    by_region = sorted([x for x in h["regionTop"] if x["m"]["out_of_stock_pct"] is not None],
                       key=lambda x: -x["m"]["out_of_stock_pct"])
    rc.same(data(client, "/home/availability/by-region", body)["rows"],
            [{"region": x["region"], "m": x["m"]} for x in by_region], "avail.by-region")
    low = sorted([c for c in h["cityRows"] if c["out_of_stock_pct"] is not None and c["units_sold"] >= 20],
                 key=lambda c: -c["out_of_stock_pct"])
    rc.same(data(client, "/home/availability/low-cities", body)["rows"], low, "avail.low-cities")
    d = data(client, "/home/supply/by-platform", body)
    rc.same(d["rows"], [{"platform": p, "m": h["supplyPer"][p]} for p in h["covered"]], "supply.by-platform")
    rc.same(data(client, "/home/supply/by-warehouse", body)["rows"], h["supplyCities"], "supply.by-warehouse")
    # Insights changed on purpose on 23 Dec 2026 (one rule set for Home and Trends, api/insights.py),
    # so they are no longer compared with the old page. Their numbers are checked in test_insights.py.
    assert len(data(client, "/home/insights", body)["items"]) <= 4


@pytest.mark.parametrize("name", NAMES)
def test_detail_endpoints(client, ref, name):
    case = next(c for c in ref["cases"] if c["name"] == name)
    h, body = case["home"], case["request"]
    d = data(client, "/home/detail/metric/net_sales", body)
    rc.same(d["value"], h["top"]["net_sales"], "detail.value")
    rc.same(d["by_platform"], [{"name": p["platform"], "v": p["m"]["net_sales"]} for p in h["perPlatform"]], "detail.platforms")
    want = [{"name": x["region"], "v": x["m"]["net_sales"]} for x in h["regionTop"] if x["m"]["net_sales"]]
    rc.same(d["by_region"], want, "detail.regions")
    rc.same(d["top_cities"], [{"name": x["city"], "v": x["m"]["net_sales"]} for x in h["cityTop"]], "detail.cities")
    d = data(client, "/home/detail/metric/units_ordered", body)
    rc.same(d["value"], h["supplyTop"]["units_ordered"], "detail.supply.value")
    rc.same(d["by_platform"], [{"name": p, "v": h["supplyPer"][p]["units_ordered"]} for p in h["covered"]], "detail.supply.platforms")
    want = [{"name": x["region"], "v": x["m"]["units_ordered"]} for x in h["supplyRegionTop"] if x["m"]["units_ordered"]]
    rc.same(d["by_region"], want, "detail.supply.regions")
    if h["cityRows"]:
        city = h["cityRows"][0]["city"]
        d = data(client, "/home/detail/city/" + city, body)
        rc.same(d["all"], next(x["m"] for x in h["cityTop"] if x["city"] == city), "city.all")
        rc.same(d["row"], h["cityRows"][0], "city.row")


TRENDS = [(c["name"], i) for c in (rc.load_reference()["cases"] if rc.HAVE else []) for i in range(len(c["trends"]))]
SALES = ("gmv_mrp", "net_sales", "units_sold", "discount_pct", "aov", "atq", "asp", "cities_where_sold",
         "units_without_discount", "contribution_pct")
AVAIL = ("weighted_osa_pct", "out_of_stock_pct", "ds_listing_pct")
SUPPLY = ("units_ordered", "grn_fill_rate_pct", "units_lost")


def val(m, k):
    v = m.get(k) if m else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


@pytest.mark.parametrize("name,i", TRENDS)
def test_trend_endpoints(client, ref, name, i):
    case = next(c for c in ref["cases"] if c["name"] == name)
    t = case["trends"][i]
    body = dict(case["request"], **{"from": t["from"], "to": t["to"], "grain": t["grain"]})
    picked = [p["platform"] for p in case["home"]["perPlatform"]]
    # Months the old page did not draw yet have nothing to compare with.
    old_gate = lambda months: t["grain"] == "month" and months < rc.REFERENCE_MIN_MONTHS  # noqa: E731
    for group, metrics in (("sales", SALES), ("availability", AVAIL)):
        for k in metrics:
            if k in rc.CHANGED_BY_EXCEL_CHECK or old_gate(t["sales_months"]):
                continue
            d = data(client, f"/trends/{group}/{k}", body)
            rc.same(d["periods"], t["sPeriods"] if t["sales"] else (t["sPeriods"] if not d["nothing"] else []), f"{k}.periods")
            rc.same(d["all"], [val(s["top"], k) for s in t["sales"]], f"{k}.all")
            rc.same(d["by_platform"], {p: [val(s["perPlatform"][p], k) for s in t["sales"]] for p in picked}, f"{k}.by_platform")
    d = data(client, "/trends/sales/platform_mix", body)
    if not old_gate(t["sales_months"]):
        rc.same(d["by_platform"], {p: [s["mix"]["shares"].get(p) for s in t["sales"]] for p in picked}, "mix")
    d = data(client, "/trends/availability/ds_listing_pct", body)
    assert "estimate" not in d   # no estimate flag since 22 Dec 2026
    supply_picked = [p for p in picked if p in ref["supplyPlatforms"]]
    for k in SUPPLY:
        d = data(client, f"/trends/supply/{k}", body)
        rc.same(d["platforms"], supply_picked, "supply.platforms")
        if old_gate(t["supply_months"]):
            continue
        rc.same(d["by_platform"], {p: [val(s["perPlatform"][p], k) for s in t["supply"]] for p in supply_picked}, f"supply.{k}")
        if t["supply"]:
            rc.same(d["periods"], t["uPeriods"], "supply.periods")
    d = data(client, "/trends/coverage", body)
    assert (d["sales_months"], d["supply_months"]) == (t["sales_months"], t["supply_months"])
