"""Stock in hand, days of cover and out-of-stock lines (api/metrics.py), worked out by hand on
tests/api/small_db.py plus a few stock rows."""
import pytest

from api import db as dbmod
from api import loader
from api import metrics as M
from api.filters import Filter
from tests.api import small_db

# date, platform, city, stock_units, stock_lines, oos_lines, open_po_units, warehouses
STOCK = {
    "2026-10-01": [("2026-10-01", "Blinkit", "Delhi", 50, 5, 1, 0, 1),
                   ("2026-10-01", "Zepto", "Pune", 20, 4, 2, 0, 1)],
    "2026-10-02": [("2026-10-02", "Blinkit", "Delhi", 100, 5, 0, 30, 1),
                   ("2026-10-02", "Blinkit", "Pune", 60, 3, 3, 0, 2)],
}


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    path = small_db.make(tmp_path_factory.mktemp("s") / "huft.db")
    rw = dbmod.open_data_rw(path)
    for day, rows in STOCK.items():
        loader.replace_day(rw, "fact_stock", day, rows)
    rw.close()
    M.clear_cache()
    c = dbmod.open_data_ro(path)
    yield c
    c.close()


def test_each_platform_uses_its_last_stock_day_on_or_before_the_end(conn):
    assert M.stock_days(conn, Filter("2026-10-01", "2026-10-02")) == {"Blinkit": "2026-10-02", "Zepto": "2026-10-01"}
    assert M.stock_days(conn, Filter("2026-10-01", "2026-10-01")) == {"Blinkit": "2026-10-01", "Zepto": "2026-10-01"}


def test_stock_and_out_of_stock_lines(conn):
    m = M.stock_top_line(conn, Filter("2026-10-01", "2026-10-02"))
    assert m["stock_units"] == 100 + 60 + 20
    assert m["oos_lines_pct"] == pytest.approx(100 * (0 + 3 + 2) / (5 + 3 + 4))
    assert m["open_po_units"] == 30 and m["warehouses"] == 4


def test_days_of_cover_uses_sales_in_the_stock_cities(conn):
    # Blinkit stock day 2 Oct: sales days in the 7 days up to it = 1 Oct only. Delhi sold 10, Pune 5.
    # Zepto stock day 1 Oct: Zepto sold in Delhi that day but nothing in Pune, its stock city.
    f = Filter("2026-10-01", "2026-10-02")
    per = M.stock_by(conn, f, "platform", ["Blinkit", "Zepto"])
    assert per["Blinkit"]["days_of_cover"] == pytest.approx(160 / 15)
    assert per["Zepto"]["days_of_cover"] is None
    assert M.stock_top_line(conn, f)["days_of_cover"] == pytest.approx(180 / 15)


def test_filters_follow_platform_and_city(conn):
    f = Filter("2026-10-01", "2026-10-02", platforms=("Blinkit",), cities=("Delhi",))
    m = M.stock_top_line(conn, f)
    assert m["stock_units"] == 100 and m["days_of_cover"] == pytest.approx(10.0)
    rows = M.stock_city_table(conn, Filter("2026-10-01", "2026-10-02"))
    assert [r["city"] for r in rows] == ["Delhi", "Pune"]
    assert rows[1]["platforms"] == ["Blinkit", "Zepto"]


def test_nothing_before_the_first_stock_day(conn):
    assert M.stock_top_line(conn, Filter("2026-09-01", "2026-09-30"))["stock_units"] == 0


# ---------------------------------------------------------------- the stock widgets
from cryptography.fernet import Fernet  # noqa: E402

from api.app import create_app  # noqa: E402
from api.auth import store  # noqa: E402
from api.config import Config  # noqa: E402
from tests.api.conftest import Clock, csrf, login  # noqa: E402

BODY = {"from": "2026-10-01", "to": "2026-10-02", "platforms": None, "cities": None,
        "brands": None, "categories": None, "products": None}


@pytest.fixture
def client(tmp_path):
    M.clear_cache()
    path = small_db.make(tmp_path / "huft.db")
    rw = dbmod.open_data_rw(path)
    for day, rows in STOCK.items():
        loader.replace_day(rw, "fact_stock", day, rows)
    rw.close()
    cfg = Config(data_db=path, auth_db=str(tmp_path / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, clock=Clock())
    app = create_app(cfg)
    a = dbmod.open_auth(cfg.auth_db)
    store.create_user(a, "viewer1", "correct-horse-battery", role="viewer", pages=["home"], now=cfg.clock())
    a.close()
    c = app.test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def post(c, path, body=None):
    r = c.post("/api/v1" + path, json=BODY if body is None else body, headers=c.h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def test_stock_cards_widget(client):
    d = post(client, "/home/cards/stock")
    assert d["covered"] == ["Blinkit", "Zepto"] and d["top"]["stock_units"] == 180
    assert d["days"] == {"Blinkit": "2026-10-02", "Zepto": "2026-10-01"}
    assert [p["day"] for p in d["per_platform"]] == ["2026-10-02", "2026-10-01"]


def test_stock_table_detail_and_city(client):
    rows = post(client, "/home/stock/by-warehouse")["rows"]
    assert rows[0]["city"] == "Delhi" and rows[0]["stock_units"] == 100
    d = post(client, "/home/detail/metric/days_of_cover")
    assert d["stock"] and [x["name"] for x in d["by_platform"]] == ["Blinkit", "Zepto"]
    c = post(client, "/home/detail/city/Pune")
    assert {x["platform"] for x in c["stock"]} == {"Blinkit", "Zepto"}


def test_meta_lists_stock_platforms_and_days(client):
    p = client.get("/api/v1/meta/platforms").get_json()["data"]
    assert p["stock_platforms"] == ["Blinkit", "Zepto"]
    assert client.get("/api/v1/meta/dates").get_json()["data"]["stock"] == ["2026-10-01", "2026-10-02"]


def test_a_database_from_before_the_stock_table_still_answers(tmp_path):
    """The dashboard keeps working on an older database until its next fill adds the stock table."""
    path = small_db.make(tmp_path / "old.db")
    rw = dbmod.open_data_rw(path)
    rw.execute("DROP TABLE fact_stock")
    rw.close()
    M.clear_cache()
    c = dbmod.open_data_ro(path)
    try:
        f = Filter("2026-10-01", "2026-10-02")
        assert M.top_line(c, f)["net_sales"] == 1690
        assert "Delhi" in M.all_cities(c)
        assert M.stock_platforms(c) == [] and M.stock_dates(c) == []
        assert M.stock_top_line(c, f)["stock_units"] == 0
    finally:
        c.close()
        M.clear_cache()
