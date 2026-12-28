"""Home's card trend lines (/home/sparks, 28 Dec 2026): the same numbers Trends gives for the same
days, at least 7 days that end on the last picked day, and only Home's own permission needed."""
import pytest
from cryptography.fernet import Fernet

from api import db as dbmod
from api import loader
from api import metrics as M
from api.app import create_app
from api.auth import store
from api.config import Config
from tests.api import small_db
from tests.api.conftest import Clock, csrf, login

BASE = {"platforms": None, "cities": None, "brands": None, "categories": None, "products": None}
DAYS = ["2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08"]


def _copy(rows, day):
    return [(day,) + tuple(r[1:]) for r in rows]


def _client(tmp_path, pages):
    M.clear_cache()
    path = small_db.make(tmp_path / "huft.db")
    conn = dbmod.open_data_rw(path)
    src = ["2026-10-01", "2026-10-02"]
    for i, day in enumerate(DAYS):
        s = src[i % 2]
        for table, data in (("fact_sales", small_db.SALES), ("fact_listing", small_db.LISTING), ("fact_size", small_db.SIZES)):
            loader.replace_day(conn, table, day, _copy(data[s], day))
    conn.commit()
    conn.close()
    cfg = Config(data_db=path, auth_db=str(tmp_path / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, clock=Clock())
    app = create_app(cfg)
    a = dbmod.open_auth(cfg.auth_db)
    store.create_user(a, "viewer1", "correct-horse-battery", role="viewer", pages=pages, now=cfg.clock())
    a.close()
    c = app.test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


@pytest.fixture
def client(tmp_path):
    return _client(tmp_path, ["home", "trends"])


def post(c, path, body):
    r = c.post("/api/v1" + path, json=body, headers=c.h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def body(a, b, **kw):
    return dict(BASE, **{"from": a, "to": b}, **kw)


def test_one_day_gets_the_seven_days_that_end_on_it(client):
    d = post(client, "/home/sparks", body("2026-10-08", "2026-10-08"))
    assert d["from"] == "2026-10-02" and d["to"] == "2026-10-08" and d["grain"] == "day"
    assert d["sales_periods"] == ["2026-10-02"] + DAYS
    assert all(len(v) == 7 for v in d["sales"].values())


def test_values_are_what_trends_gives_for_the_same_days(client):
    d = post(client, "/home/sparks", body("2026-10-01", "2026-10-08"))
    for m in ("net_sales", "units_sold", "discount_pct", "weighted_osa_pct", "platform_mix"):
        t = post(client, "/trends/sales/" + m, body("2026-10-01", "2026-10-08", grain="day"))
        assert d["sales"][m] == t["all"], m
    # Every day's net sales equals Home's card for that day alone.
    for i, day in enumerate(d["sales_periods"]):
        card = post(client, "/home/cards/sales", body(day, day))["top"]["net_sales"]
        assert d["sales"]["net_sales"][i] == pytest.approx(card)


def test_home_only_account_can_ask(tmp_path):
    c = _client(tmp_path, ["home"])
    d = post(c, "/home/sparks", body("2026-10-01", "2026-10-08"))
    assert len(d["sales"]["net_sales"]) == 8


def test_nothing_picked_gives_empty_lines(client):
    d = post(client, "/home/sparks", dict(body("2026-10-01", "2026-10-08"), platforms=[]))
    assert d["sales"] == {} and d["sales_periods"] == []
