import os
import sqlite3
import pytest
from cryptography.fernet import Fernet

from api.app import create_app
from api.config import Config
from api import db as dbmod
from api.auth import store


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def saved_db(tmp_path):
    """Where accounts and cases go: a file, or with HUFT_TEST_PG set, an emptied throwaway Postgres."""
    url = os.environ.get("HUFT_TEST_PG")
    if not url:
        return str(tmp_path / "auth.db")
    import psycopg
    from api import pg
    assert "127.0.0.1" in url or "localhost" in url, "HUFT_TEST_PG is emptied before every test: this computer only"
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(pg.schema_sql())
        c.execute("TRUNCATE " + ", ".join("huft." + t for t in pg.TABLES) + " RESTART IDENTITY CASCADE")
    return url


@pytest.fixture
def cfg(tmp_path, clock, saved_db):
    return Config(
        data_db=str(tmp_path / "huft.db"),
        auth_db=saved_db,
        secret_key=Fernet.generate_key(),
        secure_cookie=False,
        clock=clock,
    )


@pytest.fixture
def data_db(cfg):
    conn = dbmod.open_data_rw(cfg.data_db)
    dbmod.init_data_schema(conn)
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('data_version','42')")
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('max_date','2026-10-30')")
    conn.commit()
    conn.close()
    return cfg.data_db


@pytest.fixture
def app(cfg, data_db):
    app = create_app(cfg)
    app.testing = False  # let the error guard answer, as in production
    from api.auth.guard import guard

    @app.get("/api/v1/_t/home")
    @guard("page:home")
    def _home():
        return {"hello": "home"}

    @app.get("/api/v1/_t/trends")
    @guard("page:trends")
    def _trends():
        return {"hello": "trends"}

    @app.get("/api/v1/_t/boom")
    @guard("any")
    def _boom():
        raise RuntimeError("secret internal detail")

    return app


@pytest.fixture
def admin(app, cfg):
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "admin", "correct-horse-battery", role="admin", now=cfg.clock())
    conn.close()
    return ("admin", "correct-horse-battery")


def login(client, user, pw):
    return client.post("/api/v1/auth/login", json={"username": user, "password": pw})


def csrf(resp):
    return {"X-HUFT-CSRF": resp.get_json()["data"]["csrf"]}


@pytest.fixture
def admin_client(app, admin):
    c = app.test_client()
    r = login(c, *admin)
    assert r.status_code == 200, r.get_json()
    c.h = csrf(r)
    return c
