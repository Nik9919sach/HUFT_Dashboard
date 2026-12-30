"""Saved cases, in rca.db. A finished run is never changed: running again adds a new one."""
import json
import sqlite3
import threading
from pathlib import Path

from api import pg

from .findings import findings

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, created_at REAL NOT NULL, started_by TEXT NOT NULL, origin TEXT NOT NULL,
  title TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open');
CREATE TABLE IF NOT EXISTS case_runs(
  case_id INTEGER NOT NULL REFERENCES cases(id), run_no INTEGER NOT NULL, ran_at REAL NOT NULL,
  data_version INTEGER, error TEXT, summary TEXT, result TEXT,
  PRIMARY KEY(case_id, run_no));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, date_from TEXT NOT NULL, date_to TEXT NOT NULL, name TEXT NOT NULL,
  added_by TEXT NOT NULL, added_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS case_notes(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), at REAL NOT NULL, who TEXT NOT NULL,
  kind TEXT NOT NULL, text TEXT NOT NULL, verdict TEXT);
CREATE TABLE IF NOT EXISTS case_actions(
  id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), action TEXT NOT NULL, owner TEXT NOT NULL,
  due TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, added_by TEXT NOT NULL, added_at REAL NOT NULL, recheck TEXT);
CREATE INDEX IF NOT EXISTS ix_notes_case ON case_notes(case_id);
CREATE INDEX IF NOT EXISTS ix_actions_case ON case_actions(case_id);
CREATE TABLE IF NOT EXISTS checks(week TEXT PRIMARY KEY, checked_at REAL NOT NULL, case_id INTEGER REFERENCES cases(id));
"""
ADDED = {"muted": "INTEGER NOT NULL DEFAULT 0", "alert": "TEXT", "closed_at": "REAL"}     # columns of cases that came later
STATUS = {"open": "Open", "review": "In review", "closed": "Closed"}

LIST_MAX = 200
SUMMARY = ("expected", "actual", "gap", "change_pct", "outside")
_ready = set()
_lock = threading.Lock()


def open_rca(path):
    if pg.is_pg(path):
        return pg.open_pg(path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    with _lock:
        if path not in _ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            have = {r["name"] for r in conn.execute("PRAGMA table_info(cases)")}
            for name, kind in ADDED.items():
                if name not in have:
                    conn.execute(f"ALTER TABLE cases ADD COLUMN {name} {kind}")
            _ready.add(path)
    return conn


def add_case(conn, scope, title, who, now, outcome, origin="manual"):
    """Saves the case and its first run together. outcome: (data_version, result, error)."""
    with conn:
        return _add_case(conn, scope, title, who, now, outcome, origin)


def _add_case(conn, scope, title, who, now, outcome, origin, alert=None, muted=False):
    cid = conn.execute("INSERT INTO cases(created_at, started_by, origin, title, scope, alert, muted) VALUES(?,?,?,?,?,?,?)",
                       (now, who, origin, title, json.dumps(scope), json.dumps(alert) if alert else None, int(muted))).lastrowid
    _add_run(conn, cid, now, *outcome)
    return cid


def add_run(conn, cid, now, outcome):
    with conn:
        _add_run(conn, cid, now, *outcome)


def _add_run(conn, cid, now, version, result, error):
    conn.execute("UPDATE cases SET status=status WHERE id=?", (cid,))      # one new run at a time per case
    summary = {k: result["expected"][k] for k in SUMMARY} | {"verdict": result["verdict"]} | findings(result) if result else None
    conn.execute("INSERT INTO case_runs SELECT ?, COALESCE(MAX(run_no), 0) + 1, ?, ?, ?, ?, ? FROM case_runs WHERE case_id=?",
                 (cid, now, version, error, json.dumps(summary) if summary else None,
                  json.dumps(result) if result else None, cid))


LATEST = ("FROM cases c JOIN case_runs r ON r.case_id = c.id "
          "AND r.run_no = (SELECT MAX(run_no) FROM case_runs WHERE case_id = c.id)")
HEAD = "c.id, c.title, c.scope, c.status, c.origin, c.muted, c.started_by, c.created_at, r.run_no, r.ran_at, r.data_version, r.error"


def _head(row):
    out = {k: row[k] for k in ("id", "title", "status", "origin", "started_by", "created_at", "run_no", "ran_at", "error")}
    scope = json.loads(row["scope"])
    return out | {"muted": bool(row["muted"]), "state": "failed" if row["error"] else "done", "from": scope["from"], "to": scope["to"]}


def list_cases(conn):
    rows = conn.execute(f"SELECT {HEAD}, r.summary {LATEST} ORDER BY c.id DESC LIMIT ?", (LIST_MAX,))
    todo = {}           # the first action still to do, by due date
    for r in conn.execute("SELECT case_id, owner, due FROM case_actions WHERE done=0 ORDER BY due DESC, id DESC"):
        todo[r["case_id"]] = {"owner": r["owner"], "due": r["due"]}
    out = [_head(r) | todo.get(r["id"], {"owner": None, "due": None}) | (json.loads(r["summary"]) if r["summary"] else {}) for r in rows]
    for case in out:       # saved before 30 Dec 2026: work the finding out from the saved result
        if "finding" not in case and case["state"] == "done":
            r = conn.execute(f"SELECT r.result {LATEST} WHERE c.id=?", (case["id"],)).fetchone()
            case.update(findings(json.loads(r["result"])) if r and r["result"] else {})
    return out


def get_case(conn, cid):
    """The case with its latest run, or None."""
    r = conn.execute(f"SELECT {HEAD}, c.alert, r.result {LATEST} WHERE c.id=?", (cid,)).fetchone()
    if r is None:
        return None
    return _head(r) | {"scope": json.loads(r["scope"]), "data_version": r["data_version"],
                       "alert": json.loads(r["alert"]) if r["alert"] else None,
                       "result": json.loads(r["result"]) if r["result"] else None, "follow": follow(conn, cid)} \
        | (findings(json.loads(r["result"])) or {} if r["result"] else {})


# ---- following a case up -------------------------------------------------------------------
def follow(conn, cid):
    """Everything people add to a case. Notes are only ever added, so nobody's words are lost."""
    case = conn.execute("SELECT status, closed_at FROM cases WHERE id=?", (cid,)).fetchone()
    notes = [dict(r) for r in conn.execute("SELECT id, at, who, kind, text, verdict FROM case_notes WHERE case_id=? ORDER BY id DESC", (cid,))]
    actions = [dict(r) | {"done": bool(r["done"]), "recheck": json.loads(r["recheck"]) if r["recheck"] else None}
               for r in conn.execute("SELECT id, action, owner, due, done, added_by, added_at, recheck FROM case_actions "
                                     "WHERE case_id=? ORDER BY due, id", (cid,))]
    return {"status": case["status"], "closed_at": case["closed_at"], "notes": notes, "actions": actions,
            "cause": next((n for n in notes if n["kind"] == "cause"), None)}


def unread(conn):
    """The number on the sidebar badge."""
    return conn.execute("SELECT COUNT(*) FROM cases WHERE status='open' AND muted=0").fetchone()[0]


def _note(conn, cid, who, now, kind, text, verdict=None):
    conn.execute("INSERT INTO case_notes(case_id, at, who, kind, text, verdict) VALUES(?,?,?,?,?,?)", (cid, now, who, kind, text, verdict))


def add_note(conn, cid, who, now, kind, text, verdict=None):
    with conn:
        _note(conn, cid, who, now, kind, text, verdict)


def set_status(conn, cid, to, was, who, now):
    """False when the case is no longer in the status this person saw."""
    with conn:
        done = conn.execute("UPDATE cases SET status=?, closed_at=? WHERE id=? AND status=?",
                            (to, now if to == "closed" else None, cid, was)).rowcount == 1
        if done and to != was:
            _note(conn, cid, who, now, "log", f"Moved from {STATUS[was]} to {STATUS[to]}")
    return done


def add_action(conn, cid, action, owner, due, who, now):
    with conn:
        conn.execute("INSERT INTO case_actions(case_id, action, owner, due, added_by, added_at) VALUES(?,?,?,?,?,?)",
                     (cid, action, owner, due, who, now))


def set_action_done(conn, aid, done):
    with conn:
        conn.execute("UPDATE case_actions SET done=? WHERE id=?", (int(done), aid))


def remove_action(conn, cid, action, who, now):
    with conn:
        if conn.execute("DELETE FROM case_actions WHERE id=?", (action["id"],)).rowcount:
            _note(conn, cid, who, now, "log", f"Removed the action: {action['action']} ({action['owner']}, due {action['due']})")


def save_recheck(conn, aid, result):
    with conn:
        conn.execute("UPDATE case_actions SET recheck=? WHERE id=?", (json.dumps(result), aid))


# ---- automatic alerts ----------------------------------------------------------------------
def get_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(conn, key, value):
    """None removes it."""
    with conn:
        if value is None:
            conn.execute("DELETE FROM settings WHERE key=?", (key,))
        else:
            conn.execute("INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def alerts_on(conn):
    return get_setting(conn, "alerts") == "on"


def set_alerts(conn, on):
    set_setting(conn, "alerts", "on" if on else "off")


def week_checked(conn, week):
    return conn.execute("SELECT 1 FROM checks WHERE week=?", (week,)).fetchone() is not None


def save_check(conn, week, now, case=None):
    """The week and its case are saved together, so a week never gets two cases."""
    with conn:
        conn.execute("INSERT INTO checks(week, checked_at) VALUES(?,?)", (week, now))
        if case:
            cid = _add_case(conn, case["scope"], case["title"], case["who"], now, case["outcome"], "auto", case["alert"], case["muted"])
            conn.execute("UPDATE checks SET case_id=? WHERE week=?", (cid, week))


def last_check(conn):
    row = conn.execute("SELECT week, checked_at, case_id FROM checks ORDER BY week DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def add_event(conn, date_from, date_to, name, who, now):
    with conn:
        conn.execute("INSERT INTO events(date_from, date_to, name, added_by, added_at) VALUES(?,?,?,?,?)", (date_from, date_to, name, who, now))


def delete_event(conn, eid):
    with conn:
        return conn.execute("DELETE FROM events WHERE id=?", (eid,)).rowcount == 1


def list_events(conn):
    return [{"id": r["id"], "from": r["date_from"], "to": r["date_to"], "name": r["name"], "added_by": r["added_by"]}
            for r in conn.execute("SELECT * FROM events ORDER BY date_from DESC, id DESC")]


def event_ranges(conn):
    """What scope.windows takes."""
    return [(e["from"], e["to"], e["name"]) for e in list_events(conn)]
