"""The engine's memory, in one SQLite file: linked folders, every file seen, every run.

A file is "final" once it was loaded, or set aside because it could not be recognised or is
not a supported type. A failed file is tried again on the next run. A file whose content
changed (new checksum) is treated as new.
"""
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

FINAL = ("loaded", "not_recognised", "ambiguous", "unsupported", "rejected")

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL, label TEXT NOT NULL,
  paused INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, folder_id INTEGER NOT NULL, file_id TEXT NOT NULL, name TEXT NOT NULL,
  checksum TEXT NOT NULL, outcome TEXT NOT NULL, report_type TEXT, reason TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS files_key ON files (folder_id, file_id, checksum);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT,
  loaded INTEGER, not_loaded INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS flags (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""

# Columns added after the first state.db files were made. Old files get them on open.
NEW_COLUMNS = {
    "files": {"size": "INTEGER", "modified": "TEXT", "run_id": "INTEGER", "change": "TEXT"},
    "runs": {"code": "TEXT", "trigger": "TEXT", "total": "INTEGER", "new_files": "INTEGER",
             "changed": "INTEGER", "skipped": "INTEGER", "failed": "INTEGER", "stopped": "INTEGER",
             "steps": "TEXT", "days": "INTEGER"},
}


@dataclass(frozen=True)
class Folder:
    id: int
    kind: str
    ref: str
    label: str
    paused: bool


@dataclass(frozen=True)
class RunRecord:
    started: datetime
    finished: datetime | None
    loaded: int | None
    not_loaded: int | None
    error: str | None
    code: str | None = None     # the code version the run ran on (engine/service.code_on_disk)


def _ts(value):
    return value.isoformat(timespec="seconds")


def _dt(text):
    return datetime.fromisoformat(text) if text else None


class Ledger:
    def __init__(self, db_path):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)
            for table, wanted in NEW_COLUMNS.items():
                have = {r[1] for r in self._db.execute(f"PRAGMA table_info({table})")}
                for name, kind in wanted.items():
                    if name not in have:
                        self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            self._db.execute("CREATE INDEX IF NOT EXISTS files_by_run ON files (run_id)")
            self._db.execute("CREATE INDEX IF NOT EXISTS files_by_file ON files (folder_id, file_id)")
            self._db.commit()

    def close(self):
        self._db.close()

    def _run(self, sql, args=()):
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    # Folders
    def add_folder(self, kind, ref, label):
        with self._lock, self._db:
            cur = self._db.execute("INSERT INTO folders (kind, ref, label) VALUES (?, ?, ?)", (kind, ref, label))
            return cur.lastrowid

    def folders(self):
        rows = self._run("SELECT id, kind, ref, label, paused FROM folders WHERE removed = 0 ORDER BY id")
        return [Folder(i, k, r, lab, bool(p)) for i, k, r, lab, p in rows]

    def set_paused(self, folder_id, paused):
        self._run("UPDATE folders SET paused = ? WHERE id = ?", (int(bool(paused)), folder_id))

    def remove_folder(self, folder_id):
        self._run("UPDATE folders SET removed = 1 WHERE id = ?", (folder_id,))

    # Files
    def is_final(self, folder_id, file_id, checksum):
        rows = self._run("SELECT outcome FROM files WHERE folder_id = ? AND file_id = ? AND checksum = ? "
                         "ORDER BY id DESC LIMIT 1", (folder_id, file_id, checksum))
        return bool(rows) and rows[0][0] in FINAL

    def record(self, folder_id, file_id, name, checksum, outcome, report_type, reason, now,
               size=None, modified=None, run_id=None, change=None):
        self._run("INSERT INTO files (folder_id, file_id, name, checksum, outcome, report_type, reason, at, "
                  "size, modified, run_id, change) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (folder_id, file_id, name, checksum, outcome, report_type, reason or "", _ts(now),
                   size, modified, run_id, change))

    def known_files(self, folder_id):
        """file_id -> (checksum, size, modified) of the newest row for each file in the folder."""
        rows = self._run("SELECT file_id, checksum, size, modified FROM files WHERE id IN "
                         "(SELECT MAX(id) FROM files WHERE folder_id = ? GROUP BY file_id)", (folder_id,))
        return {fid: (c, size, mod) for fid, c, size, mod in rows}

    def remember_stat(self, folder_id, file_id, checksum, size, modified):
        """Note the size and time of a settled file, so the next run can skip it without reading it.
        Only rows made before the ledger kept sizes and times lack them."""
        self._run("UPDATE files SET size = ?, modified = ? WHERE id = (SELECT MAX(id) FROM files "
                  "WHERE folder_id = ? AND file_id = ? AND checksum = ?)",
                  (size, modified, folder_id, file_id, checksum))

    def forget_stats(self):
        """Rebuild everything: every file is read again on the next run to check its content."""
        self._run("UPDATE files SET size = NULL, modified = NULL")

    def run_files(self, run_id):
        rows = self._run("SELECT f.name, f.report_type, f.outcome, f.reason, f.at, f.change, d.label FROM files f "
                         "JOIN folders d ON d.id = f.folder_id WHERE f.run_id = ? ORDER BY f.id", (run_id,))
        return [{"name": n, "report_type": rt, "outcome": o, "reason": r, "at": at, "change": ch or "new",
                 "folder_label": lab} for n, rt, o, r, at, ch, lab in rows]

    def last_loaded(self):
        """report type -> when a file of that type was last loaded (folders not removed)."""
        rows = self._run("SELECT f.report_type, MAX(f.at) FROM files f JOIN folders d ON d.id = f.folder_id "
                         "WHERE d.removed = 0 AND f.outcome = 'loaded' AND f.report_type IS NOT NULL "
                         "GROUP BY f.report_type")
        return {rt: at for rt, at in rows}

    def files_view(self):
        rows = self._run(
            "SELECT f.name, f.report_type, f.outcome, f.reason, f.at, d.label FROM files f "
            "JOIN folders d ON d.id = f.folder_id "
            "WHERE d.removed = 0 AND f.id IN (SELECT MAX(id) FROM files GROUP BY folder_id, file_id) "
            "ORDER BY f.at DESC, f.id DESC")
        view = {"loaded": [], "not_loaded": []}
        for name, report_type, outcome, reason, at, label in rows:
            item = {"name": name, "report_type": report_type, "outcome": outcome, "reason": reason,
                    "at": at, "folder_label": label}
            view["loaded" if outcome == "loaded" else "not_loaded"].append(item)
        return view

    # Runs
    def start_run(self, now, code=None, trigger=None):
        with self._lock, self._db:
            return self._db.execute("INSERT INTO runs (started, code, trigger) VALUES (?, ?, ?)",
                                    (_ts(now), code, trigger)).lastrowid

    def finish_run(self, run_id, now, loaded, not_loaded, error, *, total=None, new_files=None, changed=None,
                   skipped=None, failed=None, stopped=False, steps=None, days=None):
        self._run("UPDATE runs SET finished = ?, loaded = ?, not_loaded = ?, error = ?, total = ?, new_files = ?, "
                  "changed = ?, skipped = ?, failed = ?, stopped = ?, steps = ?, days = ? WHERE id = ?",
                  (_ts(now), loaded, not_loaded, error, total, new_files, changed, skipped, failed,
                   int(bool(stopped)), json.dumps(steps) if steps else None, days, run_id))

    def runs(self, limit=50):
        """The newest runs first, for the run log."""
        rows = self._run("SELECT id, started, finished, loaded, not_loaded, error, code, trigger, total, new_files, "
                         "changed, skipped, failed, stopped, steps, days FROM runs ORDER BY id DESC LIMIT ?", (limit,))
        out = []
        for (rid, s, f, lo, nl, e, code, trig, total, new, ch, sk, fa, st, steps, days) in rows:
            out.append({"id": rid, "started": s, "finished": f, "loaded": lo, "not_loaded": nl, "error": e or "",
                        "code": code, "trigger": trig or "", "total": total, "new": new, "changed": ch,
                        "skipped": sk, "failed": fa, "stopped": bool(st), "steps": json.loads(steps) if steps else {},
                        "days": days})
        return out

    def last_steps(self):
        """Step times of the newest run that finished without a problem, for the time left estimate."""
        rows = self._run("SELECT steps, new_files, changed FROM runs WHERE finished IS NOT NULL AND steps IS NOT NULL "
                         "AND (error IS NULL OR error = '') AND (stopped IS NULL OR stopped = 0) ORDER BY id DESC LIMIT 5")
        return [(json.loads(s), (n or 0) + (c or 0)) for s, n, c in rows]

    def last_run(self):
        rows = self._run("SELECT started, finished, loaded, not_loaded, error, code FROM runs ORDER BY id DESC LIMIT 1")
        if not rows:
            return None
        s, f, lo, nl, e, code = rows[0]
        return RunRecord(_dt(s), _dt(f), lo, nl, e, code)

    # Flags
    def get_flag(self, name):
        rows = self._run("SELECT value FROM flags WHERE name = ?", (name,))
        return bool(rows and rows[0][0])

    def set_flag(self, name, value):
        self._run("INSERT INTO flags (name, value) VALUES (?, ?) "
                  "ON CONFLICT(name) DO UPDATE SET value = excluded.value", (name, int(bool(value))))
