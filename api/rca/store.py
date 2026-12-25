"""Saved cases, in rca.db. A finished run is never changed: running again adds a new one."""
import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, created_at REAL NOT NULL, started_by TEXT NOT NULL, origin TEXT NOT NULL,
  title TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open');
CREATE TABLE IF NOT EXISTS case_runs(
  case_id INTEGER NOT NULL REFERENCES cases(id), run_no INTEGER NOT NULL, ran_at REAL NOT NULL,
  data_version INTEGER, error TEXT, summary TEXT, result TEXT,
  PRIMARY KEY(case_id, run_no));
"""
LIST_MAX = 200
SUMMARY = ("expected", "actual", "gap", "change_pct", "outside")
_ready = set()
_lock = threading.Lock()


def open_rca(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    with _lock:
        if path not in _ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            _ready.add(path)
    return conn


def add_case(conn, scope, title, who, now, outcome, origin="manual"):
    """Saves the case and its first run together. outcome: (data_version, result, error)."""
    with conn:
        cid = conn.execute("INSERT INTO cases(created_at, started_by, origin, title, scope) VALUES(?,?,?,?,?)",
                           (now, who, origin, title, json.dumps(scope))).lastrowid
        _add_run(conn, cid, now, *outcome)
    return cid


def add_run(conn, cid, now, outcome):
    with conn:
        _add_run(conn, cid, now, *outcome)


def _add_run(conn, cid, now, version, result, error):
    summary = {k: result["expected"][k] for k in SUMMARY} | {"verdict": result["verdict"]} if result else None
    conn.execute("INSERT INTO case_runs SELECT ?, COALESCE(MAX(run_no), 0) + 1, ?, ?, ?, ?, ? FROM case_runs WHERE case_id=?",
                 (cid, now, version, error, json.dumps(summary) if summary else None,
                  json.dumps(result) if result else None, cid))


LATEST = ("FROM cases c JOIN case_runs r ON r.case_id = c.id "
          "AND r.run_no = (SELECT MAX(run_no) FROM case_runs WHERE case_id = c.id)")
HEAD = "c.id, c.title, c.scope, c.status, c.origin, c.started_by, c.created_at, r.run_no, r.ran_at, r.data_version, r.error"


def _head(row):
    out = {k: row[k] for k in ("id", "title", "status", "origin", "started_by", "created_at", "run_no", "ran_at", "error")}
    scope = json.loads(row["scope"])
    return out | {"state": "failed" if row["error"] else "done", "from": scope["from"], "to": scope["to"]}


def list_cases(conn):
    rows = conn.execute(f"SELECT {HEAD}, r.summary {LATEST} ORDER BY c.id DESC LIMIT ?", (LIST_MAX,))
    return [_head(r) | (json.loads(r["summary"]) if r["summary"] else {}) for r in rows]


def get_case(conn, cid):
    """The case with its latest run, or None."""
    r = conn.execute(f"SELECT {HEAD}, r.result {LATEST} WHERE c.id=?", (cid,)).fetchone()
    if r is None:
        return None
    return _head(r) | {"scope": json.loads(r["scope"]), "data_version": r["data_version"],
                       "result": json.loads(r["result"]) if r["result"] else None}
