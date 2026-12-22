"""Monthly on Trends works for any range (22 Dec 2026): no 3-month rule, part months marked,
and every month equals Home's cards for the same dates. Day and week give Home's numbers too."""
import re
from pathlib import Path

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

ROOT = Path(__file__).resolve().parents[2]
BASE = {"platforms": None, "cities": None, "brands": None, "categories": None, "products": None}
# The two days of the small database, copied onto days in three months.
DAYS = ["2026-10-01", "2026-10-02", "2026-10-31", "2026-11-01", "2026-11-15", "2026-11-30", "2026-12-01", "2026-12-29"]
ADDS_UP = ("gmv_mrp", "net_sales", "units_sold")
RATIOS = ("discount_pct", "aov", "asp", "atq", "cities_where_sold")
AVAIL = ("weighted_osa_pct", "ds_listing_pct")


def _copy(rows, day):
    return [(day,) + tuple(r[1:]) for r in rows]


@pytest.fixture
def client(tmp_path):
    M.clear_cache()
    path = small_db.make(tmp_path / "huft.db")
    conn = dbmod.open_data_rw(path)
    src = ["2026-10-01", "2026-10-02"]
    for i, day in enumerate(DAYS[2:]):
        s = src[i % 2]
        for table, data in (("fact_sales", small_db.SALES), ("fact_listing", small_db.LISTING), ("fact_size", small_db.SIZES)):
            loader.replace_day(conn, table, day, _copy(data[s], day))
    conn.commit()
    conn.close()
    cfg = Config(data_db=path, auth_db=str(tmp_path / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, clock=Clock())
    app = create_app(cfg)
    a = dbmod.open_auth(cfg.auth_db)
    store.create_user(a, "viewer1", "correct-horse-battery", role="viewer", pages=["home", "trends"], now=cfg.clock())
    a.close()
    c = app.test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def post(c, path, body):
    r = c.post("/api/v1" + path, json=body, headers=c.h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def body(a, b, **kw):
    return dict(BASE, **{"from": a, "to": b}, **kw)


def test_page_and_server_keep_the_same_monthly_rule():
    js = (ROOT / "site" / "trends-core.js").read_text(encoding="utf-8")
    assert int(re.search(r"const MIN_MONTHS = (\d+);", js).group(1)) == M.MIN_MONTHS == 1


@pytest.mark.parametrize("a,b,months", [("2026-11-01", "2026-12-29", 2), ("2026-12-01", "2026-12-29", 1),
                                         ("2026-11-30", "2026-12-29", 2), ("2026-10-01", "2026-12-29", 3)])
def test_monthly_is_shown_for_any_range(client, a, b, months):
    r = post(client, "/trends/sales/net_sales", body(a, b, grain="month"))
    assert r["gated"] is False and len(r["periods"]) == months
    assert r["periods"][-1]["to"] == "2026-12-29" and r["periods"][-1]["part"] is True     # Dec, 1 to 29


def test_part_months_are_marked(client):
    ps = post(client, "/trends/sales/net_sales", body("2026-11-30", "2026-12-29", grain="month"))["periods"]
    assert [(p["key"], p["from"], p["to"], p["part"]) for p in ps] == [
        ("2026-11", "2026-11-30", "2026-11-30", True), ("2026-12", "2026-12-01", "2026-12-29", True)]
    full = post(client, "/trends/sales/net_sales", body("2026-10-01", "2026-12-29", grain="month"))["periods"]
    # Oct and Nov are whole; the data starts on 1 Oct, so Oct is not cut short.
    assert [p["part"] for p in full] == [False, False, True]


@pytest.mark.parametrize("grain", ["day", "week", "month"])
def test_every_period_equals_home_and_the_periods_add_up(client, grain):
    a, b = "2026-10-01", "2026-12-29"
    home_all = post(client, "/home/cards/sales", body(a, b))["top"]
    series = {m: post(client, "/trends/sales/" + m, body(a, b, grain=grain)) for m in ADDS_UP + RATIOS}
    series.update({m: post(client, "/trends/availability/" + m, body(a, b, grain=grain)) for m in AVAIL})
    periods = series["net_sales"]["periods"]
    assert periods
    for i, p in enumerate(periods):
        home = post(client, "/home/cards/sales", body(p["from"], p["to"]))["top"]
        for m in ADDS_UP + RATIOS + AVAIL:
            got = series[m]["all"][i]
            want = home[m] if home["units_sold"] > 0 else None
            assert (got is None and want is None) or got == pytest.approx(want), (grain, p["key"], m, got, want)
    for m in ADDS_UP:   # the months (weeks, days) add up to the whole range
        assert sum(v for v in series[m]["all"] if v is not None) == pytest.approx(home_all[m]), m
