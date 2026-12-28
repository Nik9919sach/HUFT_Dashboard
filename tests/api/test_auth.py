import os
import sqlite3
import pytest
from api import db as dbmod
from api.app import create_app
from api.auth import store
from .conftest import login, csrf


def mk_user(cfg, name, pw="viewer-password-1", role="viewer", pages=None):
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, name, pw, role=role, pages=pages, now=cfg.clock())
    conn.close()
    return name, pw


# ---- login ---------------------------------------------------------------
def test_wrong_password_and_unknown_user_look_the_same(app, admin):
    c = app.test_client()
    a = login(c, "admin", "nope-nope-nope")
    b = login(c, "ghost", "nope-nope-nope")
    assert a.status_code == b.status_code == 401
    assert a.get_json()["error"]["message"] == b.get_json()["error"]["message"]
    assert a.get_json()["ok"] is False and a.get_json()["request_id"]


def test_login_returns_role_pages_csrf_and_sets_sealed_cookie(app, admin):
    r = login(app.test_client(), *admin)
    d = r.get_json()["data"]
    assert r.status_code == 200
    assert d["role"] == "admin" and "settings" in d["pages"] and d["csrf"]
    cookie = r.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    value = cookie.split("=", 1)[1].split(";")[0]
    for leak in ("admin", "role", "exp", "sid"):
        assert leak not in value  # sealed, not readable


def test_cookie_is_secure_when_configured(cfg, data_db, admin):
    cfg.secure_cookie = True
    app = create_app(cfg)
    r = login(app.test_client(), *admin)
    assert "Secure" in r.headers["Set-Cookie"]


def test_token_not_in_body(app, admin):
    r = login(app.test_client(), *admin)
    assert "token" not in r.get_data(as_text=True).lower()


def test_post_needs_json(app):
    r = app.test_client().post("/api/v1/auth/login", data="u=a&p=b")
    assert r.status_code == 422 and r.get_json()["error"]["code"] == "BAD_BODY"


# ---- session checks --------------------------------------------------------
def test_me_needs_login(app):
    assert app.test_client().get("/api/v1/auth/me").status_code == 401


def test_me_gives_fresh_csrf(admin_client):
    r = admin_client.get("/api/v1/auth/me")
    assert r.status_code == 200 and r.get_json()["data"]["csrf"]


def test_post_without_csrf_header_is_403(admin_client):
    r = admin_client.post("/api/v1/auth/logout")
    assert r.status_code == 403


def test_tampered_cookie_is_401(app, admin):
    c = app.test_client()
    login(c, *admin)
    c.set_cookie("huft_session", "gAAAA" + "x" * 80)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_token_sealed_with_other_key_is_401(app, admin, cfg):
    from cryptography.fernet import Fernet
    import json
    forged = Fernet(Fernet.generate_key()).encrypt(
        json.dumps({"sid": "1", "uid": 1, "role": "admin", "exp": cfg.clock() + 999}).encode()
    ).decode()
    c = app.test_client()
    c.set_cookie("huft_session", forged)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_idle_timeout(app, admin, clock):
    c = app.test_client()
    login(c, *admin)
    clock.advance(31 * 60)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_activity_keeps_session_alive_until_absolute_limit(app, admin, clock):
    c = app.test_client()
    login(c, *admin)
    for _ in range(11):  # 11 x 20 min = 3h40
        clock.advance(20 * 60)
        assert c.get("/api/v1/auth/me").status_code == 200
    for _ in range(30):
        clock.advance(20 * 60)
        c.get("/api/v1/auth/me")
    assert c.get("/api/v1/auth/me").status_code == 401  # past 12 h


def test_logout_ends_session_on_server(app, admin):
    c = app.test_client()
    r = login(c, *admin)
    saved = c.get_cookie("huft_session").value
    assert c.post("/api/v1/auth/logout", headers=csrf(r)).status_code == 200
    c2 = app.test_client()
    c2.set_cookie("huft_session", saved)  # replaying the old cookie
    assert c2.get("/api/v1/auth/me").status_code == 401


def test_disabled_user_is_cut_off_at_once(app, admin_client, cfg):
    mk_user(cfg, "vera")
    v = app.test_client()
    login(v, "vera", "viewer-password-1")
    assert v.get("/api/v1/auth/me").status_code == 200
    uid = admin_client.get("/api/v1/admin/users").get_json()["data"]["users"]
    vid = [u for u in uid if u["username"] == "vera"][0]["id"]
    r = admin_client.patch(f"/api/v1/admin/users/{vid}", json={"disabled": True}, headers=admin_client.h)
    assert r.status_code == 200
    assert v.get("/api/v1/auth/me").status_code == 401
    assert login(app.test_client(), "vera", "viewer-password-1").status_code == 401


# ---- permissions -----------------------------------------------------------
def test_viewer_cannot_use_admin_calls(app, cfg):
    mk_user(cfg, "vera")
    v = app.test_client()
    r = login(v, "vera", "viewer-password-1")
    assert v.get("/api/v1/admin/users").status_code == 403
    assert v.post("/api/v1/admin/users", json={}, headers=csrf(r)).status_code == 403


def test_page_limited_user(app, cfg):
    mk_user(cfg, "tina", pages=["home"])
    c = app.test_client()
    login(c, "tina", "viewer-password-1")
    assert c.get("/api/v1/_t/home").status_code == 200
    assert c.get("/api/v1/_t/trends").status_code == 403


def test_data_calls_without_login_are_401(app):
    assert app.test_client().get("/api/v1/_t/home").status_code == 401


# ---- brute force and rate limit -------------------------------------------------
def test_lockout_after_five_failures_even_for_right_password(app, admin):
    c = app.test_client()
    for _ in range(5):
        assert login(c, "admin", "wrong-wrong-wrong").status_code == 401
    r = login(c, *admin)
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_lockout_lifts_after_window(app, admin, clock):
    c = app.test_client()
    for _ in range(5):
        login(c, "admin", "wrong-wrong-wrong")
    clock.advance(16 * 60)
    assert login(c, *admin).status_code == 200


def test_rate_limit(cfg, data_db, admin):
    cfg.rate_per_min = 3
    app = create_app(cfg)
    c = app.test_client()
    login(c, *admin)
    codes = [c.get("/api/v1/auth/me").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429
    r = c.get("/api/v1/auth/me")
    assert "Retry-After" in r.headers


def test_rate_limit_resets_next_minute(cfg, data_db, admin, clock):
    cfg.rate_per_min = 2
    app = create_app(cfg)
    c = app.test_client()
    login(c, *admin)
    c.get("/api/v1/auth/me"); c.get("/api/v1/auth/me")
    assert c.get("/api/v1/auth/me").status_code == 429
    clock.advance(61)
    assert c.get("/api/v1/auth/me").status_code == 200


# ---- users and passwords --------------------------------------------------------
@pytest.mark.skipif(bool(os.environ.get("HUFT_TEST_PG")), reason="opens the SQLite file itself")
def test_passwords_stored_as_scrypt_hashes(cfg, admin):
    conn = sqlite3.connect(cfg.auth_db)
    h = conn.execute("SELECT pw_hash FROM users WHERE username='admin'").fetchone()[0]
    assert h.startswith("scrypt$") and "correct-horse" not in h


def test_admin_creates_user_with_one_time_password(app, admin_client):
    r = admin_client.post("/api/v1/admin/users", headers=admin_client.h,
                          json={"username": "nina", "role": "viewer", "pages": ["home", "trends"]})
    assert r.status_code == 200
    temp = r.get_json()["data"]["one_time_password"]
    assert len(temp) >= 10
    c = app.test_client()
    lr = login(c, "nina", temp)
    assert lr.get_json()["data"]["must_change"] is True
    # blocked from data until the password is changed
    assert c.get("/api/v1/_t/home").status_code == 403
    pr = c.post("/api/v1/auth/password", headers=csrf(lr),
                json={"old": temp, "new": "a-brand-new-pass-9"})
    assert pr.status_code == 200
    assert c.get("/api/v1/_t/home").status_code == 200


def test_password_rules(app, cfg):
    mk_user(cfg, "vera")
    c = app.test_client()
    r = login(c, "vera", "viewer-password-1")
    bad = c.post("/api/v1/auth/password", headers=csrf(r), json={"old": "viewer-password-1", "new": "short"})
    assert bad.status_code == 422
    wrong = c.post("/api/v1/auth/password", headers=csrf(r), json={"old": "WRONG-WRONG-1", "new": "long-enough-pass"})
    assert wrong.status_code == 422 and wrong.get_json()["error"]["code"] == "WRONG_OLD_PASSWORD"


def test_password_reset_ends_sessions(app, admin_client, cfg):
    mk_user(cfg, "vera")
    v = app.test_client()
    login(v, "vera", "viewer-password-1")
    users = admin_client.get("/api/v1/admin/users").get_json()["data"]["users"]
    vid = [u for u in users if u["username"] == "vera"][0]["id"]
    r = admin_client.patch(f"/api/v1/admin/users/{vid}", json={"reset_password": True}, headers=admin_client.h)
    assert r.status_code == 200 and r.get_json()["data"]["one_time_password"]
    assert v.get("/api/v1/auth/me").status_code == 401


def test_duplicate_and_bad_users_rejected(admin_client):
    ok = admin_client.post("/api/v1/admin/users", headers=admin_client.h, json={"username": "zed"})
    assert ok.status_code == 200
    dup = admin_client.post("/api/v1/admin/users", headers=admin_client.h, json={"username": "zed"})
    assert dup.status_code == 422
    bad = admin_client.post("/api/v1/admin/users", headers=admin_client.h,
                            json={"username": "x", "role": "root"})
    assert bad.status_code == 422


# ---- audit -------------------------------------------------------------------------
def test_audit_log_records_events(app, admin_client, cfg):
    login(app.test_client(), "admin", "bad-bad-bad-bad")
    r = admin_client.get("/api/v1/admin/audit")
    events = [e["event"] for e in r.get_json()["data"]["events"]]
    assert "login_ok" in events and "login_failed" in events


def test_audit_is_admin_only(app, cfg):
    mk_user(cfg, "vera")
    v = app.test_client()
    login(v, "vera", "viewer-password-1")
    assert v.get("/api/v1/admin/audit").status_code == 403


# ---- headers, health, errors -----------------------------------------------------------
def test_security_headers_on_data_calls(admin_client):
    r = admin_client.get("/api/v1/_t/home")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "Access-Control-Allow-Origin" not in r.headers


def test_health_is_public_and_has_no_data(app):
    r = app.test_client().get("/health")
    assert r.status_code == 200
    assert r.get_json()["data_db"] is True and r.get_json()["auth_db"] is True


def test_one_broken_endpoint_gives_standard_500_and_others_work(admin_client):
    r = admin_client.get("/api/v1/_t/boom")
    j = r.get_json()
    assert r.status_code == 500 and j["ok"] is False and j["request_id"]
    assert "secret internal detail" not in r.get_data(as_text=True)
    assert admin_client.get("/api/v1/_t/home").status_code == 200


def test_envelope_ok_shape(admin_client):
    j = admin_client.get("/api/v1/_t/home").get_json()
    assert j["ok"] is True and j["data"] == {"hello": "home"}
    assert {"request_id", "took_ms", "data_version"} <= set(j)


# ---- meta ------------------------------------------------------------------------------
def test_meta_version(admin_client):
    d = admin_client.get("/api/v1/meta/version").get_json()["data"]
    assert d["data_version"] == 42 and d["max_date"] == "2026-10-30"


def test_meta_version_503_when_data_db_missing(cfg):
    import os
    mk_user(cfg, "admin", "correct-horse-battery", role="admin")
    app = create_app(cfg)  # the data db is never created in this test
    c = app.test_client()
    login(c, "admin", "correct-horse-battery")
    assert not os.path.exists(cfg.data_db)
    r = c.get("/api/v1/meta/version")
    assert r.status_code == 503 and r.get_json()["error"]["code"] == "DB_UNAVAILABLE"
