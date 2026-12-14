"""The 1 Oct check numbers (tests/golden/, CLAUDE.md section 7) through the API: every card, to
the rupee and the unit, from a database built the way the server's is (summaries -> huft.db)."""
import pytest
from cryptography.fernet import Fernet

from api import build_db
from api import db as dbmod
from api.app import create_app
from api.auth import store
from api.config import Config
from tests.api import refcheck as rc
from tests.api.conftest import Clock, csrf, login
from tests.real_data import golden, rounded

pytestmark = pytest.mark.skipif(not rc.SUMMARIES.joinpath("sales.json").exists(),
                                reason="needs site/summaries/ (kept out of Git)")
ALL = ["Blinkit", "Zepto", "Instamart"]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    d = tmp_path_factory.mktemp("g")
    build_db.build(rc.SUMMARIES, d / "huft.db")
    cfg = Config(data_db=str(d / "huft.db"), auth_db=str(d / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, rate_per_min=100000, clock=Clock())
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "viewer1", "correct-horse-battery", role="viewer", now=cfg.clock())
    conn.close()
    c = create_app(cfg).test_client()
    c.h = csrf(login(c, "viewer1", "correct-horse-battery"))
    return c


def cards(c, platforms):
    g = golden()
    body = {"from": g["date"], "to": g["date"], "platforms": platforms,
            "cities": None, "brands": None, "categories": None, "products": None}
    r = c.post("/api/v1/home/cards/sales", json=body, headers=c.h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def check(got, want):
    places = golden()["rounding"]
    for k, v in want.items():
        assert rounded(got[k], places[k]) == v, (k, got[k], v)


@pytest.mark.parametrize("platform", ALL)
def test_one_platform_matches_the_check_numbers(client, platform):
    check(cards(client, [platform])["top"], golden()["platforms"][platform])


def test_all_platforms_match_the_check_numbers(client):
    d = cards(client, ALL)
    check(d["top"], golden()["all_platforms"])
    # The per-platform split on the same call matches too.
    for p in d["per_platform"]:
        check(p["m"], golden()["platforms"][p["platform"]])
