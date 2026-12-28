"""One guard in front of every endpoint: cookie, live session, permission, anti-forgery, rate limit."""
import hmac
from functools import wraps

from flask import current_app, g, request

from ..envelope import ApiError, ok
from . import store

COOKIE = "huft_session"


def _deny(status, code, msg):
    return ApiError(status, code, msg)


def guard(perm, allow_must_change=False):
    """perm: 'public' | 'any' (signed in) | 'admin' | 'page:<name>'."""

    def deco(fn):
        @wraps(fn)
        def inner(*a, **kw):
            app = current_app
            cfg, limiter = app.config["HUFT"], app.config["LIMITER"]
            now = cfg.clock()
            if perm == "public":
                wait = limiter.check(("ip", request.remote_addr), cfg.login_per_min, now)
                if wait:
                    raise ApiError(429, "RATE_LIMIT", "Too many calls. Try again shortly.",
                                   {"Retry-After": wait})
                return _finish(cfg, fn(*a, **kw))
            # 1. cookie: present, decrypts, signature valid, not expired
            payload = None
            raw = request.cookies.get(COOKIE)
            if raw:
                payload = app.config["SEALER"].open(raw, now)
            if payload is None:
                raise _deny(401, "NOT_SIGNED_IN", "Please sign in.")
            # 2. session still alive on the server; user not disabled
            found = store.live_session(g.auth, payload["sid"], now, cfg.idle_seconds, cfg.absolute_seconds)
            if found is None and cfg.cookie_sessions and store.adopt_session(g.auth, payload, now):
                found = store.live_session(g.auth, payload["sid"], now, cfg.idle_seconds, cfg.absolute_seconds)
            if found is None:
                raise _deny(401, "SESSION_ENDED", "Your session has ended. Please sign in again.")
            g.session, g.user = found
            # rate limit (signed-in users only)
            wait = limiter.check(("user", g.user["id"]), cfg.rate_per_min, now)
            if wait:
                raise ApiError(429, "RATE_LIMIT", "Too many calls. Try again shortly.", {"Retry-After": wait})
            # 3. role and page
            if g.user["must_change"] and not allow_must_change:
                raise _deny(403, "MUST_CHANGE_PASSWORD", "Please change your password first.")
            role, pages = g.user["role"], store.json.loads(g.user["pages"])
            if perm == "admin" and role != "admin":
                raise _deny(403, "FORBIDDEN", "You do not have permission for this.")
            if perm.startswith("page:") and role != "admin" and perm[5:] not in pages:
                raise _deny(403, "FORBIDDEN", "You do not have access to this page.")
            # 4. anti-forgery header on anything that is not a plain read
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                sent = request.headers.get("X-HUFT-CSRF", "")
                if not hmac.compare_digest(sent, g.session["csrf"]):
                    raise _deny(403, "CSRF", "Missing or wrong anti-forgery header.")
            return _finish(cfg, fn(*a, **kw))

        return inner

    return deco


def _finish(cfg, result):
    return ok(cfg, result) if isinstance(result, dict) else result
