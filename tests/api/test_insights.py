"""The insight rules (api/insights.py) for Home's What stands out and the Trends headline cards.

Runs on a made-up database with planted events (tests/api/insight_db.py). Three kinds of check:
each of the 22 rules writes its card where it should; every number a card writes is the number the
page's own cards and tables show for the same filter; and the cards change when the filter does.
"""
import re

import pytest
from cryptography.fernet import Fernet

from api import db as dbmod
from api import fmt as F
from api import insights as I
from api import metrics as M
from api.app import create_app
from api.auth import store
from api.config import Config
from api.filters import Filter
from tests.api import insight_db
from tests.api.conftest import Clock, csrf, login

WEEK = ("2026-10-25", "2026-10-31")
BEFORE = ("2026-10-18", "2026-10-24")
ALL = list(insight_db.CITIES)
SOUTH = ["Chennai", "Hyderabad"]
BRAND_A = [v for p, v, b, c, g in insight_db.PRODUCTS if b == "Brand A"]
COMPARED = lambda t: "against the previous" in t or "a week before" in t  # noqa: E731
CAT_FOOD = [v for p, v, b, c, g in insight_db.PRODUCTS if c == "Cat Food"]


@pytest.fixture(scope="module")
def db_path(tmp_path_factory):
    M.clear_cache()
    return insight_db.make(tmp_path_factory.mktemp("ins") / "huft.db")


@pytest.fixture(scope="module")
def conn(db_path):
    c = dbmod.open_data_ro(db_path)
    yield c
    c.close()


@pytest.fixture(scope="module")
def client(db_path, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("auth")
    cfg = Config(data_db=db_path, auth_db=str(tmp / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, clock=Clock(), rate_per_min=10 ** 9)
    app = create_app(cfg)
    a = dbmod.open_auth(cfg.auth_db)
    store.create_user(a, "viewer1", "correct-horse-battery", role="viewer", pages=["home", "trends"], now=cfg.clock())
    store.create_user(a, "homeonly", "correct-horse-battery", role="viewer", pages=["home"], now=cfg.clock())
    a.close()
    c = app.test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def body(dates=WEEK, **kw):
    b = {"from": dates[0], "to": dates[1], "platforms": None, "cities": None, "brands": None,
         "categories": None, "products": None}
    b.update(kw)
    return b


def flt(b):
    return Filter(b["from"], b["to"], **{k: (None if b[k] is None else tuple(sorted(b[k])))
                                         for k in ("platforms", "cities", "brands", "categories", "products")})


def api(client, path, b):
    r = client.post("/api/v1" + path, json=b, headers=client.h)
    assert r.status_code == 200, (path, r.get_json())
    return r.get_json()["data"]


def cands(conn, b, page="home", compare=True, grain="day"):
    return I.candidates(conn, flt(b), page, compare, grain)


def by_rule(cards, rule):
    return [c for c in cards if c["rule"] == rule]


# ---------------------------------------------------------------- dates
def test_one_day_is_compared_with_the_same_weekday_a_week_before():
    assert I.previous_range("2026-10-31", "2026-10-31") == ("2026-10-24", "2026-10-24")
    assert "a week before (Sat 24 Oct)" in I.period_words("2026-10-31", "2026-10-31")


def test_a_range_is_compared_with_the_same_number_of_days_before_it():
    assert I.previous_range(*WEEK) == BEFORE
    assert I.previous_range("2026-10-01", "2026-10-31") == ("2026-08-31", "2026-09-30")
    assert I.period_words(*WEEK) == "the previous 7 days"


def test_no_change_cards_before_the_data_starts(conn):
    first = cands(conn, body(("2026-07-01", "2026-07-07")))
    assert first and not any(COMPARED(c["text"]) for c in first)


# ---------------------------------------------------------------- every rule writes its card
CASES = [
    # rule, the filter, page / compare / grain, words the card must hold
    (1, body(), {}, "Net sales fell 15.7% to "),
    (2, body(), {}, "Units per city went from"),
    (3, body(), {}, "Best day was "),
    (4, body(), {}, "and Zepto moved it the most"),
    (5, body(cities=["Hyderabad"]), {}, "Weighted OSA slipped 20.0 points on Blinkit"),
    (6, body(), {}, "Blinkit brings "),
    (7, body(), {}, "Zepto gives 28.0% off MRP against 10.0% on Instamart"),
    (8, body(), {}, "Instamart was down"),
    (9, body(platforms=["Zepto"]), {}, "of HUFT net sales across all platforms"),
    (10, body(), {}, "Mumbai makes "),
    (11, body(cities=["Hyderabad"]), {}, "and ranks 5 of 6 cities. It fell 45.1% while all cities fell 15.7%"),
    (11, body(cities=SOUTH), {}, "South is "),
    (12, body(), {}, "OSA in Chennai is "),
    (13, body(), {}, "West brings "),
    (14, body(brands=["Brand A"], products=BRAND_A), {}, "while the other HUFT brands fell"),
    (15, body(brands=["Brand A"], products=BRAND_A), {}, "below the other HUFT brands"),
    (14, body(platforms=["Zepto"], brands=["Brand A"], products=["4"]), {}, "Brand A is "),
    (16, body(categories=["Cat Food"], products=CAT_FOOD), {}, "HUFT has 50.0% of Cat Food sales"),
    (17, body(), {}, "Variant 3 brought "),
    (18, body(), {}, "Variant 3 net sales fell"),
    (18, body(platforms=["Instamart"]), {}, "Noida net sales fell 50."),
    (18, body(platforms=["Instamart"], cities=["Mumbai", "Delhi", "Noida", "Pune"]), {}, "That's the biggest drop of any city."),
    (19, body(), {}, "In Hyderabad OSA fell 20.3 points"),
    (20, body(), {}, "Zepto received 80.0% of units ordered"),
    (21, body(), {}, "Instamart is out of stock"),
    (21, body(), {}, "HUFT is listed in 30.0% of Instamart dark stores"),
    (22, body(("2026-07-01", "2026-10-31")), {"page": "trends", "grain": "month"}, "Net sales rose 3 months in a row"),
    (22, body(("2026-07-01", "2026-10-31")), {"page": "trends", "grain": "month"}, "October brought "),
]


@pytest.mark.parametrize("rule,b,opts,words", CASES, ids=[f"rule{c[0]}-{i}" for i, c in enumerate(CASES)])
def test_each_rule_writes_its_card(conn, rule, b, opts, words):
    cards = by_rule(cands(conn, b, **opts), rule)
    assert any(words in c["text"] for c in cards), [c["text"] for c in cards]


def test_every_rule_is_covered():
    assert {c[0] for c in CASES} == set(range(1, 23))


def test_trend_lines_only_on_trends_and_only_weekly_or_monthly(conn):
    four = body(("2026-07-01", "2026-10-31"))
    assert not by_rule(cands(conn, four, "home"), 22)
    assert not by_rule(cands(conn, four, "trends", True, "day"), 22)


def test_one_city_drop_with_a_stock_drop_gets_one_card_not_two(conn):
    cards = cands(conn, body(platforms=["Instamart"]))
    assert [c["title"] for c in by_rule(cards, 19)] == ["Stock may have cost sales in Hyderabad"]
    drop = [c["text"] for c in by_rule(cards, 18) if c.get("action")]
    assert len(drop) == 1 and drop[0].startswith("Noida") and drop[0].endswith("biggest drop after Hyderabad."), drop


# ---------------------------------------------------------------- the cards shown
SWEEP = [
    body(), body(("2026-10-31", "2026-10-31")), body(("2026-10-01", "2026-10-31")), body(("2026-07-01", "2026-10-31")),
    body(platforms=["Blinkit"]), body(platforms=["Zepto"]), body(platforms=["Zepto", "Instamart"]),
    body(cities=["Hyderabad"]), body(cities=["Mumbai"]), body(cities=SOUTH), body(cities=["Mumbai", "Pune"]),
    body(cities=["Mumbai", "Delhi", "Chennai"]), body(brands=["Brand A"], products=BRAND_A),
    body(brands=["Brand B"], products=[v for p, v, b, c, g in insight_db.PRODUCTS if b == "Brand B"]),
    body(categories=["Cat Food"], products=CAT_FOOD),
    body(categories=["Dog Food"], products=[v for p, v, b, c, g in insight_db.PRODUCTS if c == "Dog Food"]),
    body(products=["3"]), body(platforms=["Blinkit"], cities=["Hyderabad"]),
    body(("2026-10-31", "2026-10-31"), cities=SOUTH, platforms=["Blinkit", "Zepto"]),
    body(("2026-09-01", "2026-09-30"), brands=["Brand A"], categories=["Dog Food"],
         products=[v for p, v, b, c, g in insight_db.PRODUCTS if b == "Brand A" and c == "Dog Food"]),
]


@pytest.mark.parametrize("i", range(len(SWEEP)))
def test_at_most_four_cards_two_watch_one_standing(client, i):
    items = api(client, "/home/insights", SWEEP[i])["items"]
    assert 1 <= len(items) <= I.MAX_CARDS
    assert sum(x["tone"] == "watch" for x in items) <= I.MAX_WATCH
    assert sum(x["rule"] in I.STANDING for x in items if x["tone"] == "watch") <= I.MAX_STANDING
    tones = [x["tone"] for x in items]
    assert tones == sorted(tones, key=lambda t: t != "watch")     # watch cards first


def test_cards_change_with_the_filter(client):
    seen = {}
    for b in SWEEP:
        texts = tuple(x["text"] for x in api(client, "/home/insights", b)["items"])
        net = api(client, "/home/cards/sales", b)["top"]["net_sales"]
        for other_net, other in seen.values():
            if other_net != net:
                assert texts != other
        seen[repr(b)] = (net, texts)
    assert len({t for _, t in seen.values()}) == len(SWEEP)


def _nums(text):
    return re.findall(r"₹\d[\d,]*\d|\d[\d,]*\.\d%", text)


@pytest.mark.parametrize("i", range(len(SWEEP)))
def test_every_number_matches_the_page(client, conn, i):
    """A card's numbers are the ones the page's cards, charts and tables show for the same filter."""
    b = SWEEP[i]
    cards_now = api(client, "/home/cards/sales", b)
    top, per = cards_now["top"], {p["platform"]: p["m"] for p in cards_now["per_platform"]}
    pb = dict(b, **dict(zip(("from", "to"), I.previous_range(b["from"], b["to"]))))
    for c in cands(conn, b):
        t = c["text"]
        if c["rule"] == 1 and "fell" in t or c["rule"] == 1 and "rose" in t:
            prev = api(client, "/home/cards/sales", pb)["top"]
            assert "to " + F.money(top["net_sales"]) in t and "were " + F.money(prev["net_sales"]) in t, t
        elif c["rule"] == 1:
            assert F.money(top["net_sales"]) in t
        if c["rule"] == 3:
            daily = api(client, "/trends/sales/net_sales", dict(b, grain="day"))
            vals = {F.money(v) for v in daily["all"] if v}
            assert all(n in vals for n in _nums(t)), (t, vals)
        if c["rule"] == 4:
            assert "to " + F.pct(top["discount_pct"]) in t
        if c["rule"] == 6:
            lead = max(per, key=lambda p: per[p]["net_sales"])
            assert F.money(per[lead]["net_sales"]) in t and t.startswith(lead)
        if c["rule"] == 7:
            for p in per:
                if t.startswith(p) or ("on " + p) in t:
                    assert F.pct(per[p]["discount_pct"]) in t
        if c["rule"] == 9:
            every = api(client, "/home/cards/sales", dict(b, platforms=None))["top"]
            assert F.pct(100 * top["net_sales"] / every["net_sales"]) in t
        if c["rule"] == 10:
            row = api(client, "/home/city-table", b)["rows"][0]
            assert t.startswith(row["city"]) and F.pct(row["share_of_net_sales_pct"]) in t
        if c["rule"] == 11:
            every = api(client, "/home/cards/sales", dict(b, cities=None))["top"]
            assert F.pct(100 * top["net_sales"] / every["net_sales"]) in t
        if c["rule"] == 12 and b["cities"] is None:
            city = c["action"]["value"]
            row = next(r for r in api(client, "/home/city-table", b)["rows"] if r["city"] == city)
            assert F.pct(row["weighted_osa_pct"]) in t and F.pct(top["weighted_osa_pct"]) in t
        if c["rule"] == 13:
            r = api(client, "/home/charts/regions", b)["rows"][0]
            assert t.startswith(r["region"]) and F.money(r["net"]) in t
        if c["rule"] == 16:
            assert F.pct(top["contribution_pct"]) in t
        if c["rule"] == 20:
            sup = {p["platform"]: p["m"] for p in api(client, "/home/cards/supply", b)["per_platform"]}
            p = c["action"]["value"]
            assert F.pct(sup[p]["grn_fill_rate_pct"]) in t and F.whole(sup[p]["units_lost"]) in t
        if c["rule"] == 21 and c["icon"] == "shelf":
            av = {p["platform"]: p["m"] for p in api(client, "/home/cards/availability", b)["per_platform"]}
            p = c["action"]["value"]
            assert F.pct(av[p]["weighted_osa_pct"]) in t
        if c["rule"] == 21 and c["icon"] == "store":
            av = {p["platform"]: p["m"] for p in api(client, "/home/cards/availability", b)["per_platform"]}
            p = c["action"]["value"]
            assert F.pct(av[p]["ds_listing_pct"]) in t


def test_trend_line_numbers_match_the_monthly_chart(client, conn):
    b = body(("2026-07-01", "2026-10-31"))
    chart = api(client, "/trends/sales/net_sales", dict(b, grain="month"))
    vals = {F.money(v) for v in chart["all"]}
    for c in by_rule(cands(conn, b, "trends", True, "month"), 22):
        assert all(n in vals for n in _nums(c["text"])), (c["text"], vals)


# ---------------------------------------------------------------- the two endpoints
def test_home_and_trends_give_the_same_cards_when_compare_is_on(client):
    for b in SWEEP[:6]:
        assert api(client, "/home/insights", b) == api(client, "/trends/insights", dict(b, compare=True, grain="day"))


def test_trends_with_compare_off_compares_nothing(client):
    items = api(client, "/trends/insights", dict(body(), compare=False))["items"]
    assert items and not any(COMPARED(x["text"]) for x in items)


def test_trends_insights_checks_its_body(client):
    r = client.post("/api/v1/trends/insights", json=dict(body(), compare="yes"), headers=client.h)
    assert r.status_code == 422
    r = client.post("/api/v1/trends/insights", json=dict(body(), grain="year"), headers=client.h)
    assert r.status_code == 422


def test_trends_insights_needs_the_trends_page(client):
    c = client.application.test_client()
    c.h = csrf(login(c, "homeonly", "correct-horse-battery"))
    assert c.post("/api/v1/trends/insights", json=body(), headers=c.h).status_code == 403
    assert c.post("/api/v1/home/insights", json=body(), headers=c.h).status_code == 200


def test_nothing_picked_gives_no_cards(client):
    assert api(client, "/home/insights", body(platforms=[]))["items"] == []


def test_insights_in_a_batch(client):
    r = client.post("/api/v1/batch", json={"calls": [{"path": "/home/insights", "body": body()},
                                                     {"path": "/trends/insights", "body": dict(body(), compare=True)}]},
                    headers=client.h)
    res = r.get_json()["data"]["results"]
    assert all(x["ok"] for x in res) and res[0]["data"] == res[1]["data"]
