"""The engine's memory, in one SQLite file: linked folders, every file seen, every run.

A file is "final" once it was loaded, or set aside because it could not be recognised or is
not a supported type. A failed file is tried again on the next run. A file whose content
changed (new checksum) is treated as new.
"""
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
            cols = {r[1] for r in self._db.execute("PRAGMA table_info(runs)")}
            if "code" not in cols:      # state.db files made before runs recorded their code version
                self._db.execute("ALTER TABLE runs ADD COLUMN code TEXT")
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

    def record(self, folder_id, file_id, name, checksum, outcome, report_type, reason, now):
        self._run("INSERT INTO files (folder_id, file_id, name, checksum, outcome, report_type, reason, at) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (folder_id, file_id, name, checksum, outcome, report_type, reason or "", _ts(now)))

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
    def start_run(self, now, code=None):
        with self._lock, self._db:
            return self._db.execute("INSERT INTO runs (started, code) VALUES (?, ?)", (_ts(now), code)).lastrowid

    def finish_run(self, run_id, now, loaded, not_loaded, error):
        self._run("UPDATE runs SET finished = ?, loaded = ?, not_loaded = ?, error = ? WHERE id = ?",
                  (_ts(now), loaded, not_loaded, error, run_id))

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
