"""Phase 4: the per-widget endpoints on the small database (behaviour, not the reference)."""
import pytest
from cryptography.fernet import Fernet

from api import metrics as M
from api.app import create_app
from api.auth import store
from api.config import Config
from api import db as dbmod
from tests.api import small_db
from tests.api.conftest import Clock, csrf, login

BODY = {"from": "2026-10-01", "to": "2026-10-02", "platforms": None, "cities": None,
        "brands": None, "categories": None, "products": None}


@pytest.fixture
def client(tmp_path):
    M.clear_cache()
    cfg = Config(data_db=small_db.make(tmp_path / "huft.db"), auth_db=str(tmp_path / "auth.db"),
                 secret_key=Fernet.generate_key(), secure_cookie=False, clock=Clock())
    app = create_app(cfg)
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "viewer1", "correct-horse-battery", role="viewer", pages=["home"], now=cfg.clock())
    conn.close()
    c = app.test_client()
    r = login(c, "viewer1", "correct-horse-battery")
    c.h = csrf(r)
    return c


def post(c, path, body=None, **kw):
    return c.post("/api/v1" + path, json=BODY if body is None else body, headers=c.h, **kw)


def test_widgets_need_sign_in(tmp_path, client):
    anon = client.application.test_client()
    assert anon.post("/api/v1/home/cards/sales", json=BODY).status_code == 401


def test_page_permission_is_checked(client):
    r = post(client, "/trends/sales/net_sales", dict(BODY, grain="day"))
    assert r.status_code == 403


def test_cards_sales_envelope_and_numbers(client):
    r = post(client, "/home/cards/sales")
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    assert j["ok"] and j["request_id"] and isinstance(j["took_ms"], int)
    d = j["data"]
    assert d["top"]["net_sales"] == 1690 and d["top"]["platform_mix"] == pytest.approx(75)
    # The small database has no Instamart sales, so (as on the page) Instamart is not a platform.
    assert [p["platform"] for p in d["per_platform"]] == ["Blinkit", "Zepto"]
    assert d["mix"]["lead"] == "Blinkit"


def test_unknown_city_is_refused_with_422(client):
    r = post(client, "/home/cards/sales", dict(BODY, cities=["Dehli"]))
    assert r.status_code == 422 and r.get_json()["error"]["code"] == "BAD_FILTER"


def test_missing_csrf_header_is_refused(client):
    r = client.post("/api/v1/home/cards/sales", json=BODY)
    assert r.status_code == 403


def test_city_table_pages(client):
    d = post(client, "/home/city-table", dict(BODY, limit=1, offset=1)).get_json()["data"]
    assert d["total"] == 2 and [r["city"] for r in d["rows"]] == ["Pune"]


def test_detail_metric_and_city(client):
    d = post(client, "/home/detail/metric/net_sales").get_json()["data"]
    assert d["value"] == 1690
    assert [(x["name"], x["v"]) for x in d["by_platform"]] == [("Blinkit", 1250), ("Zepto", 440)]
    assert [x["name"] for x in d["by_region"]] == ["North", "West"]
    c = post(client, "/home/detail/city/Delhi").get_json()["data"]
    assert c["all"]["net_sales"] == 1040 and [x["platform"] for x in c["per_platform"]] == ["Blinkit", "Zepto"]
    assert post(client, "/home/detail/metric/nonsense").status_code == 404
    assert post(client, "/home/detail/city/Nowhere").status_code == 422


def test_one_widget_failing_does_not_stop_another(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("broken query")
    monkeypatch.setattr(M, "region_totals", boom)
    bad = post(client, "/home/charts/regions")
    assert bad.status_code == 500 and bad.get_json()["error"]["code"] == "INTERNAL"
    assert post(client, "/home/cards/sales").status_code == 200


def test_meta_calls(client):
    d = client.get("/api/v1/meta/platforms").get_json()["data"]
    assert d == {"platforms": ["Blinkit", "Zepto"], "supply_platforms": ["Instamart", "Zepto"], "stock_platforms": []}
    d = client.get("/api/v1/meta/dates").get_json()["data"]
    assert d["sales"] == ["2026-10-01", "2026-10-02"] and d["supply"] == ["2026-09-20", "2026-09-21"]
    d = client.get("/api/v1/meta/locations").get_json()["data"]
    assert d["cities"]["Pune"] == ["Maharashtra", "West"] and d["all_cities"] == ["Delhi", "Pune"]
    d = client.get("/api/v1/meta/products").get_json()["data"]
    assert d["rows"][0]["product"] == "0" and d["rows"][0]["net_sales"] == 800


def test_site_is_served_but_not_the_raw_summary_files(tmp_path):
    site = tmp_path / "site"
    (site / "summaries").mkdir(parents=True)
    (site / "index.html").write_text("<!doctype html><title>x</title>")
    (site / "app.js").write_text("1")
    (site / "summaries" / "sales.json").write_text("{}")
    cfg = Config(data_db=small_db.make(tmp_path / "huft.db"), auth_db=str(tmp_path / "auth.db"),
                 secret_key=Fernet.generate_key(), secure_cookie=False, clock=Clock(), site_dir=str(site))
    c = create_app(cfg).test_client()
    r = c.get("/")
    assert r.status_code == 200 and b"doctype" in r.data
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert c.get("/app.js").status_code == 200
    assert c.get("/summaries/sales.json").status_code == 404
    assert c.get("/../config.toml").status_code == 404


def test_config_reads_an_api_section(tmp_path):
    from api.config import load
    p = tmp_path / "config.toml"
    p.write_text('[admin]\npassword_hash = ""\n[api]\ndata_db = "a.db"\nauth_db = "b.db"\nsecret_key = "k"\n'
                 'secure_cookie = false\nsite_dir = "site"\n')
    cfg = load(str(p))
    assert cfg.data_db == "a.db" and cfg.secret_key == b"k" and cfg.secure_cookie is False and cfg.site_dir == "site"


@pytest.fixture
def trends_client(tmp_path):
    """A viewer who can open Trends, with both supply platforms on 20 Sep."""
    M.clear_cache()
    from api import loader
    path = small_db.make(tmp_path / "huft.db")
    conn = dbmod.open_data_rw(path)
    loader.replace_day(conn, "fact_supply", "2026-09-20", small_db.SUPPLY["2026-09-20"] + [
        ("2026-09-20", "Instamart", "Delhi", 1, 1, 50, 50, 50, 50, 50, 0, 2.0, 1)])
    conn.execute("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                 "VALUES('Instamart', '4', '4', 'B1', 'Dog Food', 'Var 4', '1 kg', '0')")
    conn.commit()
    conn.close()
    cfg = Config(data_db=path, auth_db=str(tmp_path / "auth.db"),
                 secret_key=Fernet.generate_key(), secure_cookie=False, clock=Clock())
    app = create_app(cfg)
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "viewer1", "correct-horse-battery", role="viewer", pages=["home", "trends"], now=cfg.clock())
    conn.close()
    c = app.test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def test_trend_supply_gives_both_platforms_together_from_totals(trends_client):
    body = dict(BODY, **{"from": "2026-09-20", "to": "2026-09-21", "grain": "day"})
    r = post(trends_client, "/trends/supply/grn_fill_rate_pct", body).get_json()["data"]
    assert r["platforms"] == ["Zepto", "Instamart"]
    day = dict(BODY, **{"from": "2026-09-20", "to": "2026-09-20"})
    home = post(trends_client, "/home/cards/supply", day).get_json()["data"]["top"]
    assert r["all"][0] == pytest.approx(home["grn_fill_rate_pct"]) == pytest.approx(100 * 130 / 150)
    per = [r["by_platform"][p][0] for p in r["platforms"]]
    assert r["all"][0] != pytest.approx(sum(per) / len(per))     # not the plain mean of the platforms
    ordered = post(trends_client, "/trends/supply/units_ordered", body).get_json()["data"]
    assert ordered["all"] == [150, 50]
