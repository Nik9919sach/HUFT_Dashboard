"""One response shape for every call: ok/request_id/data_version/took_ms/data or error."""
import secrets
import sqlite3
import time

from flask import g, jsonify, make_response

from . import db as dbmod


class ApiError(Exception):
    def __init__(self, status, code, message, headers=None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.headers = headers or {}


def new_request():
    g.request_id = "r_" + secrets.token_hex(3)
    g.t0 = time.perf_counter()


def _data_version(cfg):
    conn = g.get("data")       # the call's own data connection, when it has one: no second file open
    if conn is not None:
        try:
            row = conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()
            return int(row[0]) if row else None
        except (sqlite3.Error, ValueError):
            return None
    try:
        c = dbmod.open_data_ro(cfg.data_db)
        try:
            row = c.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()
        finally:
            c.close()
        return int(row[0]) if row else None
    except (sqlite3.Error, ValueError):
        return None


def ok(cfg, data, status=200):
    body = {
        "ok": True,
        "request_id": g.request_id,
        "data_version": _data_version(cfg),
        "took_ms": round((time.perf_counter() - g.t0) * 1000),
        "data": data,
    }
    return make_response(jsonify(body), status)


def fail(status, code, message, headers=None):
    body = {"ok": False, "request_id": getattr(g, "request_id", "r_none"),
            "error": {"code": code, "message": message}}
    resp = make_response(jsonify(body), status)
    for k, v in (headers or {}).items():
        resp.headers[k] = str(v)
    return resp
