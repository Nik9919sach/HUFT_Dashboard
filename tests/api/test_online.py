"""The online copy (api/online.py): admin from an environment variable, read-only data, no Settings,
and a sign-in that still works when the next call reaches another copy of the service."""
import sqlite3

import pytest

from api import db as dbmod
from api import online
from api.auth.guard import COOKIE
from scripts import build_vercel_folder as bvf

PASSWORD = "mentor-check-2026"


@pytest.fixture
def data_db(tmp_path):
    path = tmp_path / "shipped" / "huft.db"
    conn = dbmod.open_data_rw(str(path))
    dbmod.init_data_schema(conn)
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('max_date','2026-10-30')")
    conn.commit()
    conn.close()
    return path


def env_for(tmp_path, data_db, name, password=PASSWORD):
    env = {"HUFT_DATA_DB": str(data_db), "HUFT_STATE_DIR": str(tmp_path / name), "HUFT_SECURE_COOKIE": "0"}
    if password is not None:
        env["HUFT_ADMIN_PASSWORD"] = password
    return env


def sign_in(client, password=PASSWORD, username="admin"):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_admin_signs_in_with_the_password_from_the_environment(tmp_path, data_db):
    app = online.make_app(env_for(tmp_path, data_db, "a"))
    c = app.test_client()
    assert sign_in(c, "wrong-password-1").status_code == 401
    r = sign_in(c)
    assert r.status_code == 200 and r.get_json()["data"]["role"] == "admin"
    assert c.get("/api/v1/auth/me").status_code == 200


def test_no_password_means_nobody_can_sign_in(tmp_path, data_db):
    app = online.make_app(env_for(tmp_path, data_db, "a", password=None))
    assert sign_in(app.test_client(), "anything-at-all").status_code == 401


def test_sign_in_carries_over_to_another_copy_of_the_service(tmp_path, data_db):
    first = online.make_app(env_for(tmp_path, data_db, "first"))
    second = online.make_app(env_for(tmp_path, data_db, "second"))   # its own empty auth.db
    c1 = first.test_client()
    r = sign_in(c1)
    token = c1.get_cookie(COOKIE).value
    csrf = r.get_json()["data"]["csrf"]
    c2 = second.test_client()
    c2.set_cookie(COOKIE, token)
    assert c2.get("/api/v1/auth/me").status_code == 200
    # the anti-forgery check still holds on the second copy
    assert c2.post("/api/v1/auth/logout").status_code == 403
    assert c2.post("/api/v1/auth/logout", headers={"X-HUFT-CSRF": csrf}).status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 401        # signed out on this copy stays out


def test_cookie_from_another_password_is_refused(tmp_path, data_db):
    first = online.make_app(env_for(tmp_path, data_db, "first"))
    other = online.make_app(env_for(tmp_path, data_db, "other", password="another-password-9"))
    c1 = first.test_client()
    sign_in(c1)
    c2 = other.test_client()
    c2.set_cookie(COOKIE, c1.get_cookie(COOKIE).value)
    assert c2.get("/api/v1/auth/me").status_code == 401


def test_settings_is_off_and_the_data_is_never_written(tmp_path, data_db):
    before = data_db.read_bytes()
    app = online.make_app(env_for(tmp_path, data_db, "a"))
    c = app.test_client()
    sign_in(c)
    assert c.get("/api/v1/settings/state").status_code == 404
    assert data_db.read_bytes() == before


def test_page_is_served(tmp_path, data_db):
    app = online.make_app(env_for(tmp_path, data_db, "a"))
    r = app.test_client().get("/")
    assert r.status_code == 200 and b"<html" in r.data.lower()


def test_vercel_folder_has_code_pages_and_a_clean_database(tmp_path, data_db):
    conn = sqlite3.connect(data_db)
    for t in bvf.NEEDED_TABLES:          # one made-up row each, so the empty-table check passes
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        conn.execute(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                     ["1"] * len(cols))
    conn.commit()
    conn.close()
    out = bvf.build(data_db, tmp_path / "vercel")
    for rel in ["main.py", "vercel.json", "requirements.txt", "huft/api/online.py", "huft/site/index.html",
                "huft/data/huft.db"]:
        assert (out / rel).exists(), rel
    assert not (out / "api").exists()               # Vercel would read a top api/ folder as functions
    assert not (out / "huft" / "site" / "mockups").exists()
    db = sqlite3.connect(out / "huft" / "data" / "huft.db")
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    html = (out / "huft" / "site" / "index.html").read_text(encoding="utf-8")
    assert bvf.ONLINE_TEXT in html


def test_vercel_folder_refuses_a_database_without_stock(tmp_path, data_db):
    with pytest.raises(SystemExit):
        bvf.build(data_db, tmp_path / "vercel")
