"""RCA cases: run one, save it, open it again, and who may do that."""
import json
import os
import sqlite3

import pytest

from api import db as dbmod
from api.app import create_app
from api.auth import store as users
from api.rca import run as rca_run
from tests.api import rca_db
from tests.api.conftest import csrf, login
from tests.api.rca_db import day

WEEK = {"from": day(28), "to": day(34)}


def sales(last=1.0):
    out = []
    for city in ("Delhi", "Pune"):
        for product in ("0", "1"):
            out += rca_db.weekly("Blinkit", city, product, [70e3] * 4 + [70e3 * (last if city == "Pune" else 1)])
    return out + rca_db.weekly("Zepto", "Delhi", "2", [35e3] * 5)


def fill(cfg, rows, version):
    rca_db.make(cfg.data_db, rows).close()
    set_version(cfg, version)


def set_version(cfg, version, sql=None):
    conn = dbmod.open_data_rw(cfg.data_db)
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('data_version',?)", (str(version),))
    if sql:
        conn.execute(sql)
    conn.close()


@pytest.fixture
def rca_app(cfg):
    fill(cfg, sales(last=0.3), 7)
    conn = dbmod.open_auth(cfg.auth_db)
    for name, pages in (("nina", ["home", "rca"]), ("omar", ["home", "trends"])):
        users.create_user(conn, name, "correct-horse-battery", pages=pages, now=cfg.clock())
    conn.close()
    app = create_app(cfg)
    app.testing = False
    return app


@pytest.fixture
def nina(rca_app):
    return signed(rca_app, "nina")


def signed(app, name):
    c = app.test_client()
    c.h = csrf(login(c, name, "correct-horse-battery"))
    return c


def start(c, **body):
    return c.post("/api/v1/rca/cases", json={**WEEK, **body}, headers=c.h)


def data(resp, status=200):
    assert resp.status_code == status, resp.get_json()
    return resp.get_json()["data"]


# ---------------------------------------------------------------- a run
def test_a_case_says_what_moved_and_where(nina):
    case = data(start(nina))
    r = case["result"]
    assert case["state"] == "done" and r["verdict"] == "found"
    assert r["expected"]["gap"] == pytest.approx(-98e3, rel=1e-3)
    assert {b["key"] for b in r["tree"]} >= {"net", "orders", "atq", "mrp", "discount", "mix"}
    city = next(lv for lv in r["levels"] if lv["by"] == "city")
    assert [x["label"] for x in city["rows"] if x["follow"]] == ["Pune"]
    assert {(x["city"], x["label"]) for x in r["short_list"]["rows"]} == {("Pune", "Var 0"), ("Pune", "Var 1")}
    assert all(x["stands_out"] for x in r["short_list"]["rows"])
    assert len(r["days"]) == 7 and len(r["windows"]) == 4


def test_the_short_list_says_how_much_of_the_gap_it_covers(nina):
    r = data(start(nina))["result"]
    assert r["short_list"]["gap"] == pytest.approx(sum(x["gap"] for x in r["short_list"]["rows"]))


def test_the_actual_equals_the_home_card(nina, rca_app):
    home = nina.post("/api/v1/home/cards/sales", json=WEEK, headers=nina.h)
    r = data(start(nina))["result"]
    assert r["expected"]["actual"] == pytest.approx(data(home)["top"]["net_sales"])


def test_every_number_can_be_sent_as_json(nina):
    text = start(nina).get_data(as_text=True)
    json.loads(text, parse_constant=lambda c: pytest.fail("not valid JSON: " + c))


def test_the_discount_effect_never_goes_out_in_inr(nina):
    box = next(b for b in data(start(nina))["result"]["tree"] if b["key"] == "discount")
    assert "effect" not in box and "effect_pct" in box


def test_the_headline_is_in_plain_words(nina):
    r = data(start(nina))["result"]
    assert r["headline"] == "Net sales are 31.1% under expected, outside the normal range."


@pytest.mark.parametrize("verdict,change,text", [
    ("normal", -2.0, "Net sales are 2.0% under expected, within the normal range."),
    ("spread evenly", 12.0, "Net sales are 12.0% over expected, outside the normal range. "
                            "The rise is spread evenly, no single place or product explains it."),
    ("normal", 0.0, "Net sales are as expected."),
    ("found", None, "Nothing was expected for these filters, so there is no % to show."),
])
def test_headlines(verdict, change, text):
    assert rca_run.headline(verdict, change) == text


# ---------------------------------------------------------------- saved cases
def test_the_list_shows_newest_first_with_who_and_what(nina):
    a, b = data(start(nina, platforms=["Blinkit"], cities=["Pune"])), data(start(nina))
    rows = data(nina.get("/api/v1/rca/cases"))["cases"]
    assert [r["id"] for r in rows] == [b["id"], a["id"]]
    assert [r["title"] for r in rows] == ["All platforms", "Blinkit, Pune"]
    assert rows[0]["started_by"] == "nina" and rows[0]["status"] == "open" and rows[0]["gap"] < 0
    assert "result" not in rows[0]


def test_every_platform_by_name_is_all_platforms(nina):
    assert data(start(nina, platforms=["Blinkit", "Zepto"]))["title"] == "All platforms"


def test_an_old_case_keeps_its_numbers_after_new_data(nina, cfg):
    case = data(start(nina))
    set_version(cfg, 8, "UPDATE fact_sales SET net_sales = net_sales * 2")
    again = data(nina.get(f"/api/v1/rca/cases/{case['id']}"))
    assert again["result"] == case["result"]
    assert (case["data_changed"], again["data_changed"]) == (False, True)


def test_run_again_adds_a_run_and_uses_the_new_data(nina, cfg):
    case = data(start(nina))
    set_version(cfg, 8, f"UPDATE fact_sales SET net_sales = 10000 WHERE city = 'Pune' AND date >= '{day(28)}'")
    again = data(nina.post(f"/api/v1/rca/cases/{case['id']}/rerun", json={}, headers=nina.h))
    assert (again["id"], again["run_no"], again["data_changed"]) == (case["id"], 2, False)
    assert again["result"]["verdict"] == "normal"


def test_run_again_finds_a_variant_that_got_a_new_number(nina, cfg):
    case = data(start(nina, products=["0"]))
    assert case["title"] == "All platforms, Var 0"
    set_version(cfg, 8, "UPDATE dim_product SET variant = '50' WHERE variant = '0'")
    set_version(cfg, 8, "UPDATE fact_sales SET product = '50' WHERE product = '0'")
    again = data(nina.post(f"/api/v1/rca/cases/{case['id']}/rerun", json={}, headers=nina.h))
    assert again["state"] == "done"
    assert again["result"]["expected"]["actual"] == pytest.approx(case["result"]["expected"]["actual"])


def test_run_again_says_when_the_variant_is_gone(nina, cfg):
    case = data(start(nina, products=["0"]))
    set_version(cfg, 8, "DELETE FROM dim_product WHERE variant = '0'")
    again = data(nina.post(f"/api/v1/rca/cases/{case['id']}/rerun", json={}, headers=nina.h))
    assert again["state"] == "failed" and "Var 0" in again["error"]


def test_too_little_history_is_saved_as_failed_with_the_reason(nina):
    case = data(nina.post("/api/v1/rca/cases", json={"from": day(7), "to": day(13)}, headers=nina.h))
    assert case["state"] == "failed" and "Not enough past data" in case["error"] and case["result"] is None
    assert data(nina.get("/api/v1/rca/cases"))["cases"][0]["state"] == "failed"


def test_an_unexpected_error_is_saved_without_its_detail(nina, monkeypatch):
    monkeypatch.setattr(rca_run, "run", lambda *a: 1 / 0)
    case = data(start(nina))
    assert case["state"] == "failed" and "division" not in case["error"]


@pytest.mark.parametrize("body", [{"to": day(60)}, {"platforms": []}, {"cities": ["Atlantis"]}])
def test_a_bad_filter_is_refused_and_not_saved(nina, body):
    r = start(nina, **body)
    assert r.status_code == 422 and r.get_json()["error"]["message"]
    assert data(nina.get("/api/v1/rca/cases"))["cases"] == []


# ---------------------------------------------------------------- opening a level
def test_open_a_level_inside_an_item(nina):
    case = data(start(nina))
    lv = data(nina.post(f"/api/v1/rca/cases/{case['id']}/drill", headers=nina.h,
                        json={"by": "variant", "within": {"city": "Pune"}}))
    assert {r["label"] for r in lv["rows"]} == {"Var 0", "Var 1"}
    assert sum(r["gap"] for r in lv["rows"]) == pytest.approx(-98e3, rel=1e-3)


@pytest.mark.parametrize("body", [{"by": "shop"}, {"by": "city", "within": {"n0": 1}}, {"by": "city", "within": "Pune"}, {}])
def test_a_bad_level_is_refused(nina, body):
    case = data(start(nina))
    assert nina.post(f"/api/v1/rca/cases/{case['id']}/drill", json=body, headers=nina.h).status_code == 422


def test_a_level_never_mixes_old_and_new_data(nina, cfg):
    case = data(start(nina))
    set_version(cfg, 8)
    r = nina.post(f"/api/v1/rca/cases/{case['id']}/drill", json={"by": "city"}, headers=nina.h)
    assert r.status_code == 409 and "Run again" in r.get_json()["error"]["message"]


# ---------------------------------------------------------------- access
def test_no_sign_in_no_access(rca_app):
    c = rca_app.test_client()
    assert c.get("/api/v1/rca/cases").status_code == 401
    assert c.post("/api/v1/rca/cases", json=WEEK).status_code == 401


def test_the_page_must_be_switched_on(rca_app):
    c = signed(rca_app, "omar")
    assert c.get("/api/v1/rca/cases").status_code == 403
    assert start(c).status_code == 403


def test_starting_a_case_needs_the_anti_forgery_header(nina):
    assert nina.post("/api/v1/rca/cases", json=WEEK).status_code == 403


def test_a_missing_case_is_not_found(nina):
    assert nina.get("/api/v1/rca/cases/99").status_code == 404


@pytest.mark.skipif(bool(os.environ.get("HUFT_TEST_PG")), reason="opens the SQLite file itself")
def test_cases_live_in_their_own_file(nina, cfg):
    start(nina)
    assert sqlite3.connect(cfg.rca_db).execute("SELECT COUNT(*) FROM cases").fetchone() == (1,)
    assert dbmod.open_data_ro(cfg.data_db).execute("SELECT 1 FROM sqlite_master WHERE name='cases'").fetchone() is None


def test_a_case_on_test_data_says_so(cfg, nina):
    assert data(start(nina))["result"]["test_data"] is None
    set_version(cfg, 8, "INSERT INTO meta(key,value) VALUES('test_data','Test data with planted stories')")
    case = data(start(nina))
    assert case["result"]["test_data"] == "Test data with planted stories"
