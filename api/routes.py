"""Sign-in, user admin and meta calls. Widget endpoints are added in later phases."""
import sqlite3

from flask import current_app, g, jsonify, request

from . import db as dbmod
from .auth import store
from .auth.guard import COOKIE, guard
from .envelope import ApiError


def _cfg():
    return current_app.config["HUFT"]


def _body():
    if not request.is_json:
        raise ApiError(422, "BAD_BODY", "Send a JSON body.")
    b = request.get_json(silent=True)
    if not isinstance(b, dict):
        raise ApiError(422, "BAD_BODY", "The body must be a JSON object.")
    return b


def _audit(event, username=None, detail=None):
    store.audit(g.auth, event, _cfg().clock(), username, request.remote_addr, detail)


def _me(user, session):
    return {"username": user["username"], "role": user["role"],
            "pages": store.json.loads(user["pages"]) if user["role"] != "admin" else list(store.PAGES),
            "must_change": bool(user["must_change"]), "csrf": session["csrf"]}


def register(app):
    # ---- sign-in -----------------------------------------------------------------
    @app.post("/api/v1/auth/login")
    @guard("public")
    def login():
        cfg, now, ip = _cfg(), _cfg().clock(), request.remote_addr
        b = _body()
        name, pw = b.get("username"), b.get("password")
        if not isinstance(name, str) or not isinstance(pw, str):
            raise ApiError(422, "BAD_BODY", "Send a username and a password.")
        name = name.strip().lower()
        wait = store.lockout_seconds_left(g.auth, name, ip, now, cfg.max_failures, cfg.failure_window)
        if wait:
            _audit("login_locked", name)
            raise ApiError(429, "LOCKED", "Too many wrong passwords. Try again later.", {"Retry-After": wait})
        user = store.get_user_by_name(g.auth, name)
        good = bool(user) and not user["disabled"] and store.verify_password(pw, user["pw_hash"])
        if not user:
            store.burn_time()
        if not good:
            store.record_attempt(g.auth, name, ip, False, now)
            _audit("login_failed", name)
            raise ApiError(401, "BAD_LOGIN", "Wrong username or password.")
        store.record_attempt(g.auth, name, ip, True, now)
        sid, csrf = store.create_session(g.auth, user["id"], now)
        _audit("login_ok", name)
        sess = {"csrf": csrf}
        from .envelope import ok
        resp = ok(cfg, _me(user, sess))
        token = current_app.config["SEALER"].seal(
            {"sid": sid, "uid": user["id"], "role": user["role"], "exp": now + cfg.absolute_seconds,
             **({"csrf": csrf, "at": now} if cfg.cookie_sessions else {})})
        resp.set_cookie(COOKIE, token, httponly=True, samesite="Strict", secure=cfg.secure_cookie, path="/")
        return resp

    @app.post("/api/v1/auth/logout")
    @guard("any", allow_must_change=True)
    def logout():
        store.revoke_session(g.auth, g.session["id"])
        _audit("logout", g.user["username"])
        return {"signed_out": True}

    @app.get("/api/v1/auth/me")
    @guard("any", allow_must_change=True)
    def me():
        return _me(g.user, g.session)

    @app.post("/api/v1/auth/password")
    @guard("any", allow_must_change=True)
    def change_password():
        cfg, b = _cfg(), _body()
        old, new = b.get("old"), b.get("new")
        if not isinstance(old, str) or not isinstance(new, str):
            raise ApiError(422, "BAD_BODY", "Send the old and the new password.")
        if not store.verify_password(old, g.user["pw_hash"]):
            _audit("password_change_failed", g.user["username"])
            raise ApiError(422, "WRONG_OLD_PASSWORD", "The old password is not right.")
        if len(new) < cfg.min_password:
            raise ApiError(422, "WEAK_PASSWORD", f"Use at least {cfg.min_password} characters.")
        if new == old:
            raise ApiError(422, "WEAK_PASSWORD", "Pick a password you have not used just now.")
        store.set_password(g.auth, g.user["id"], new, must_change=False)
        store.revoke_user_sessions(g.auth, g.user["id"], except_sid=g.session["id"])
        _audit("password_changed", g.user["username"])
        return {"changed": True}

    # ---- admin: users and audit ---------------------------------------------------------
    @app.get("/api/v1/admin/users")
    @guard("admin")
    def users_list():
        return {"users": store.list_users(g.auth)}

    @app.post("/api/v1/admin/users")
    @guard("admin")
    def users_add():
        b = _body()
        temp = store.new_password()
        try:
            uid = store.create_user(g.auth, b.get("username"), temp, role=b.get("role", "viewer"),
                                    pages=b.get("pages"), must_change=True, now=_cfg().clock())
        except ValueError as e:
            raise ApiError(422, "BAD_USER", str(e))
        _audit("user_created", g.user["username"], f"id={uid}")
        return {"id": uid, "one_time_password": temp}

    @app.patch("/api/v1/admin/users/<int:uid>")
    @guard("admin")
    def users_change(uid):
        b = _body()
        out = {}
        try:
            if uid == g.user["id"] and (b.get("disabled") or b.get("role") not in (None, "admin")):
                raise ValueError("You cannot disable or demote your own account")
            store.update_user(g.auth, uid, role=b.get("role"), pages=b.get("pages"), disabled=b.get("disabled"))
            if b.get("disabled"):
                store.revoke_user_sessions(g.auth, uid)
            if b.get("reset_password"):
                temp = store.new_password()
                store.set_password(g.auth, uid, temp, must_change=True)
                store.revoke_user_sessions(g.auth, uid)
                out["one_time_password"] = temp
        except LookupError:
            raise ApiError(404, "NOT_FOUND", "No such user.")
        except ValueError as e:
            raise ApiError(422, "BAD_USER", str(e))
        _audit("user_changed", g.user["username"], f"id={uid} keys={sorted(b)}")
        return out

    @app.get("/api/v1/admin/audit")
    @guard("admin")
    def audit_list():
        a = request.args
        return {"events": store.list_audit(
            g.auth, limit=int(a.get("limit", 200)), username=a.get("user"),
            since=float(a["since"]) if "since" in a else None,
            until=float(a["until"]) if "until" in a else None)}

    # ---- meta ----------------------------------------------------------------------------
    @app.get("/api/v1/meta/version")
    @guard("any")
    def meta_version():
        try:
            c = dbmod.open_data_ro(_cfg().data_db)
            try:
                m = dict(c.execute("SELECT key, value FROM meta"))
            finally:
                c.close()
        except sqlite3.Error:
            raise ApiError(503, "DB_UNAVAILABLE", "The data is not available right now.")
        return {"data_version": int(m.get("data_version", 0)), "min_date": m.get("min_date"),
                "max_date": m.get("max_date"), "last_run_at": m.get("last_run_at")}

    @app.get("/health")
    def health():
        def up(path, ro):
            try:
                c = dbmod.open_data_ro(path) if ro else dbmod.open_auth(path)
                c.execute("SELECT 1")
                c.close()
                return True
            except sqlite3.Error:
                return False
        cfg = _cfg()
        r = jsonify({"ok": True, "data_db": up(cfg.data_db, True), "auth_db": up(cfg.auth_db, False)})
        return r
