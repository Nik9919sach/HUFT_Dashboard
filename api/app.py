"""The Flask app: error guard, security headers, and one auth.db connection per call.

Given the engine's settings (engine_config), the same app also runs Settings, Run now and the daily
run (api/settings.py), so the dashboard is one service with one address and one sign-in."""
import logging

from cryptography.fernet import Fernet
from flask import Flask, abort, g, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import db as dbmod
from . import metrics, routes, widgets
from .auth.ratelimit import RateLimiter
from .auth.tokens import Sealer
from .config import Config
from .envelope import ApiError, fail, new_request
from .rca import routes as rca_routes

log = logging.getLogger("huft.api")
HIDDEN = {"summaries", "mockups"}
CSP = ("default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def create_app(cfg: Config, engine_config=None, *, build_fn=None, make_source=None, now_fn=None,
               schedule=False, catch_up=False) -> Flask:
    app = Flask(__name__)
    metrics.HELD_DIR = cfg.held_dir
    dbmod.LISTED_DB = cfg.listed_db
    app.config.update(HUFT=cfg, LIMITER=RateLimiter(), SEALER=Sealer(cfg.secret_key))

    @app.before_request
    def _start():
        new_request()
        g.auth = dbmod.open_auth(cfg.auth_db)

    @app.teardown_request
    def _end(_exc):
        for name in ("auth", "data"):
            c = g.pop(name, None)
            if c is not None:
                c.close()

    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        else:
            resp.headers["Content-Security-Policy"] = CSP
            resp.headers["X-Frame-Options"] = "DENY"
            resp.headers["Referrer-Policy"] = "same-origin"
            # The page and its files: the browser asks each time whether they changed, so a new
            # version shows at once after git pull and a restart (no stale copy from the cache).
            resp.headers.setdefault("Cache-Control", "no-cache")
        return resp

    if cfg.site_dir:
        # The page, from the same address as the API (the sign-in cookie is same-site only).
        # Never the raw summary files or mock-up data: every number goes through the API.
        @app.get("/")
        def _index():
            return send_from_directory(cfg.site_dir, "index.html")

        @app.get("/<path:path>")
        def _site(path):
            if path.split("/", 1)[0] in HIDDEN or path.startswith("api/"):
                abort(404)
            return send_from_directory(cfg.site_dir, path)

    @app.errorhandler(ApiError)
    def _api_error(e):
        return fail(e.status, e.code, e.message, e.headers)

    @app.errorhandler(HTTPException)
    def _http_error(e):
        return fail(e.code, e.name.upper().replace(" ", "_"), e.description)

    @app.errorhandler(Exception)
    def _boom(e):
        # Only this one call fails. The detail goes to the log with the request id, not to the browser.
        log.exception("unhandled error in %s [%s]", request.path, getattr(g, "request_id", "?"))
        return fail(500, "INTERNAL", "Something went wrong on the server. Quote the request id.")

    routes.register(app)
    widgets.register(app)
    rca_routes.register(app)
    if engine_config is not None:
        from . import settings
        settings.attach(app, engine_config, build_fn=build_fn, make_source=make_source, now_fn=now_fn,
                        schedule=schedule, catch_up=catch_up)
    return app
