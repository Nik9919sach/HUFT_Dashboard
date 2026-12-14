"""The Flask app: error guard, security headers, and one auth.db connection per call."""
import logging

from cryptography.fernet import Fernet
from flask import Flask, g, request
from werkzeug.exceptions import HTTPException

from . import db as dbmod
from . import routes
from .auth.ratelimit import RateLimiter
from .auth.tokens import Sealer
from .config import Config
from .envelope import ApiError, fail, new_request

log = logging.getLogger("huft.api")


def create_app(cfg: Config) -> Flask:
    app = Flask(__name__)
    app.config.update(HUFT=cfg, LIMITER=RateLimiter(), SEALER=Sealer(cfg.secret_key))

    @app.before_request
    def _start():
        new_request()
        g.auth = dbmod.open_auth(cfg.auth_db)

    @app.teardown_request
    def _end(_exc):
        c = g.pop("auth", None)
        if c is not None:
            c.close()

    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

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
    return app
