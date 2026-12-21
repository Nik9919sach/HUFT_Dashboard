"""The engine as part of the dashboard service: one run at a time, the daily schedule, filling the
dashboard's database, and which code version is running.

api/app.py builds these when it is given the engine's settings (api/serve.py does that), so one
service serves the dashboard and Settings, starts the daily run and keeps the dashboard's database
up to date. Nobody has to run a second program or a command after a load.
"""
import re
import sqlite3
import subprocess
import threading
import time as _time
from pathlib import Path

from engine.runner import run_once
from engine.schedule import is_due, next_run_after
from pipeline import build as pipeline_build

ROOT = Path(__file__).resolve().parent.parent
_DRIVE_ID = re.compile(r"(?:/folders/|[?&]id=)([A-Za-z0-9_-]+)")
_BARE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def drive_folder_id(text):
    """A Drive folder link (or a bare folder id) to the folder id. Empty if it is neither."""
    text = (text or "").strip()
    m = _DRIVE_ID.search(text)
    if m:
        return m.group(1)
    return text if _BARE_ID.match(text) else ""


# ---- which code is running -----------------------------------------------------------------

def code_on_disk():
    """The commit the project folder holds now (short id), or None outside a git checkout."""
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=7", "HEAD"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


_disk_cache = {}


def _cached_disk_code(max_age=30):
    """code_on_disk at most every 30 seconds: Settings asks often while a run is going."""
    now = _time.monotonic()
    hit = _disk_cache.get("code")
    if hit is None or now - hit[0] > max_age:
        hit = (now, code_on_disk())
        _disk_cache["code"] = hit
    return hit[1]


# ---- the dashboard's database ------------------------------------------------------------

def summary_days(out_dir):
    """Sales days in the rebuilt numbers (site/summaries/sales.json)."""
    from api import build_db
    p = Path(out_dir) / "sales.json"
    return {str(r["date"])[:10] for r in build_db._records(p)} if p.exists() else set()


def dashboard_days(db_path):
    """Sales days in the dashboard's database (read only)."""
    p = Path(db_path)
    if not p.exists():
        return set()
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    try:
        return {r[0] for r in c.execute("SELECT DISTINCT date FROM rollup_sales_day")}
    except sqlite3.Error:
        return set()
    finally:
        c.close()


def _fill_and_check(out_dir, db, fill=None):
    from api import build_db
    (fill or build_db.build)(out_dir, db)
    missing = sorted(summary_days(out_dir) - dashboard_days(db))
    if missing:
        raise RuntimeError(f"The dashboard is missing {len(missing)} days after loading, from {missing[0]}.")


def build_and_fill(config, rebuild=None, fill=None):
    """What a run does after new files arrive: rebuild the numbers from the raw files, fill the
    database the dashboard reads (config.toml [api] data_db), then check that every sales day of
    the rebuild is in that database. The dashboard picks the new days up on its next click; no
    restart and no command is needed. If the check fails, the run reports it on Settings and the
    next run tries again (the engine keeps its rebuild flag until a run succeeds)."""
    def run(data_dir, out_dir):
        (rebuild or pipeline_build.build)(data_dir, out_dir)
        if config.dashboard_db:
            _fill_and_check(out_dir, config.dashboard_db, fill)
    return run


# ---- one run at a time -------------------------------------------------------------------

class Engine:
    """Runs one engine pass (or one catch-up fill) at a time on a background thread."""

    def __init__(self, config, ledger, build_fn, make_source, now_fn, code=None):
        self.config, self.ledger = config, ledger
        self.build_fn, self.make_source, self.now_fn = build_fn, make_source, now_fn
        self.code = code                 # the code version this service started on
        self._lock = threading.Lock()
        self._thread = None
        self.last_error = ""

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def _start(self, target):
        with self._lock:
            if self.running:
                return False
            self._thread = threading.Thread(target=target, daemon=True, name="huft-engine")
            self._thread.start()
            return True

    def start(self):
        """Start a full run: copy new files, rebuild, fill the dashboard. False if one is going."""
        return self._start(self._run)

    def start_catch_up(self):
        """Fill days the dashboard's database lacks, without a run (at service start)."""
        return self._start(self._catch_up)

    def _run(self):
        try:
            run_once(now=self.now_fn(), ledger=self.ledger, make_source=self.make_source,
                     data_dir=self.config.data_dir, out_dir=self.config.out_dir, build_fn=self.build_fn,
                     code=self.code)
            self.last_error = ""
            self.catch_up_dashboard()
        except Exception as exc:  # run_once records its own problems; this is the fill check
            self.last_error = f"The run stopped: {exc}"

    def _catch_up(self):
        try:
            self.catch_up_dashboard()
        except Exception as exc:
            self.last_error = f"Filling the dashboard at start failed: {exc}"

    def catch_up_dashboard(self, fill=None):
        """If the rebuilt numbers hold days the dashboard's database lacks (for example a run made
        before runs filled the database, or a fill that failed), fill it now, even when no new file
        arrived. So a run, or a start of the service, always leaves the dashboard showing every
        rebuilt day."""
        db = getattr(self.config, "dashboard_db", None)
        if not db or not summary_days(self.config.out_dir) - dashboard_days(db):
            return False
        _fill_and_check(self.config.out_dir, db, fill)
        return True

    def join(self, timeout=30):
        if self._thread is not None:
            self._thread.join(timeout)


class Scheduler:
    """Starts the daily run by itself at run_time (config.toml), checking every few minutes. A day the
    machine was off is caught up by one run. A run that ended with a problem (for example Drive could
    not be reached) is tried again an hour later."""

    def __init__(self, engine, ledger, run_time, now_fn, every=300, retry_after=3600):
        self.engine, self.ledger, self.run_time, self.now_fn = engine, ledger, run_time, now_fn
        self.every, self.retry_after = every, retry_after
        self._stop = threading.Event()
        self._thread = None

    @property
    def active(self):
        return self._thread is not None and self._thread.is_alive()

    def due(self):
        now, last = self.now_fn(), self.ledger.last_run()
        if self.engine.running:
            return False
        if is_due(now, last.started if last else None, self.run_time):
            return True
        failed = last is not None and (last.error or (last.finished is None and not self.engine.running))
        return bool(failed and (now - last.started).total_seconds() >= self.retry_after)

    def tick(self):
        return self.engine.start() if self.due() else False

    def start(self):
        def loop():
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception as exc:  # noqa: BLE001  the loop must keep going
                    self.engine.last_error = f"The scheduler could not start a run: {exc}"
                self._stop.wait(self.every)
        self._thread = threading.Thread(target=loop, daemon=True, name="huft-scheduler")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def next_run(self):
        return next_run_after(self.now_fn(), self.run_time)
