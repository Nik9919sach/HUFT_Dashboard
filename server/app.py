"""The dashboard's web service.

    python -m server.app            (reads config.toml in the project folder)

Serves the dashboard pages from site/ and a small settings API:
  GET    /api/settings/state            open to everyone: folders, last run, loaded / not loaded files
  POST   /api/login  {password}         admin sign-in (cookie)
  POST   /api/logout
  POST   /api/settings/folders          admin: link a folder {kind: drive|local, ref, label}
  POST   /api/settings/folders/<id>/pause  admin: {paused: true|false}
  DELETE /api/settings/folders/<id>     admin: unlink a folder (its history is kept)
  POST   /api/settings/run-now          admin: start a run now (one at a time). It copies new files,
                                        rebuilds the numbers and fills the dashboard's database.

The daily scheduler (engine/schedule.py) is not started here. "Run now" is the only trigger.
"""
import gzip
import os
import re
import secrets
import sys
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, abort, jsonify, redirect, request, send_from_directory, session
from werkzeug.security import check_password_hash, safe_join

from engine import config as config_module
from engine.ledger import Ledger
from engine.runner import run_once
from engine.signatures import LABELS
from engine.sources import DriveSource, LocalFolderSource
from pipeline import build as pipeline_build

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
KINDS = ("drive", "local")
_DRIVE_ID = re.compile(r"(?:/folders/|[?&]id=)([A-Za-z0-9_-]+)")
_BARE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def drive_folder_id(text):
    """Accept a Drive folder link or a bare folder id; return the id ('' if none)."""
    text = (text or "").strip()
    found = _DRIVE_ID.search(text)
    if found:
        return found.group(1)
    return text if _BARE_ID.match(text) else ""


class Engine:
    """Runs one engine pass at a time on a background thread."""

    def __init__(self, config, ledger, build_fn, make_source, now_fn):
        self.config, self.ledger = config, ledger
        self.build_fn, self.make_source, self.now_fn = build_fn, make_source, now_fn
        self._lock = threading.Lock()
        self._thread = None
        self.last_error = ""

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        with self._lock:
            if self.running:
                return False
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return True

    def _run(self):
        try:
            run_once(now=self.now_fn(), ledger=self.ledger, make_source=self.make_source,
                     data_dir=self.config.data_dir, out_dir=self.config.out_dir, build_fn=self.build_fn)
            self.last_error = ""
        except Exception as exc:  # should not happen: run_once records its own problems
            self.last_error = f"The run stopped: {exc}"

    def join(self, timeout=30):
        if self._thread is not None:
            self._thread.join(timeout)


def build_and_fill(config, rebuild=None, fill=None):
    """What a run does after new files arrive: rebuild the numbers from the raw files, then fill the
    database the dashboard reads (config.toml [api] data_db), so the new days show without a
    separate command. The dashboard picks them up on its next click; no restart is needed."""
    def run(data_dir, out_dir):
        (rebuild or pipeline_build.build)(data_dir, out_dir)
        if config.dashboard_db:
            from api import build_db
            (fill or build_db.build)(out_dir, config.dashboard_db)
    return run


def create_app(config, *, build_fn=None, make_source=None, now_fn=None, site_dir=None):
    app = Flask(__name__, static_folder=None)
    app.secret_key = config.secret_key or secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")
    site = Path(site_dir or SITE_DIR)
    gzip_cache = {}  # file path -> ((modified time, size), compressed bytes)
    gzip_lock = threading.Lock()

    def default_source(folder):
        if folder.kind == "drive":
            return DriveSource(folder.ref, credentials_file=config.credentials_file)
        return LocalFolderSource(folder.ref)

    ledger = Ledger(config.db_path)
    engine = Engine(config, ledger, build_fn or build_and_fill(config), make_source or default_source,
                    now_fn or (lambda: datetime.now().replace(microsecond=0)))
    app.extensions["huft_engine"] = engine

    def is_admin():
        return session.get("admin") is True

    def admin_json():
        """Guard for change routes: signed-in admin, JSON body (a plain form post from another site is refused)."""
        if not is_admin():
            abort(401)
        if request.method != "DELETE" and not request.is_json:
            abort(415)
        return request.get_json(silent=True) or {}

    @app.errorhandler(401)
    def _401(_):
        return jsonify(error="Please sign in as admin."), 401

    @app.errorhandler(404)
    def _404(_):
        return jsonify(error="Not found."), 404

    @app.errorhandler(415)
    def _415(_):
        return jsonify(error="Send the request as JSON."), 415

    @app.get("/")
    def home():
        return redirect("/site/index.html")

    @app.get("/site/<path:path>")
    def site_file(path):
        if path.startswith("summaries/") and path.endswith(".json") and _accepts_gzip():
            target = safe_join(str(site), path)
            if target is not None and os.path.isfile(target):
                return _gzipped_json(Path(target))
        return send_from_directory(site, path)

    def _accepts_gzip():
        return request.accept_encodings["gzip"] > 0

    def _gzipped_json(target):
        """Compressed copy of a summary file, rebuilt only when the file changes."""
        info = target.stat()
        key = str(target)
        stamp = (info.st_mtime_ns, info.st_size)
        with gzip_lock:
            cached = gzip_cache.get(key)
            if cached is None or cached[0] != stamp:
                cached = (stamp, gzip.compress(target.read_bytes(), compresslevel=6, mtime=0))
                gzip_cache[key] = cached
        response = Response(cached[1], mimetype="application/json")
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Vary"] = "Accept-Encoding"
        response.headers["Cache-Control"] = "no-cache"
        response.last_modified = info.st_mtime
        return response

    @app.post("/api/login")
    def login():
        body = request.get_json(silent=True) or {}
        password = str(body.get("password", ""))
        if config.admin_password_hash and check_password_hash(config.admin_password_hash, password):
            session.clear()
            session["admin"] = True
            return jsonify(ok=True)
        return jsonify(error="That password is not right."), 401

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/settings/state")
    def state():
        last = ledger.last_run()
        files = ledger.files_view()
        for group in files.values():
            for item in group:
                item["report_label"] = LABELS.get(item["report_type"], "")
        return jsonify(
            admin=is_admin(),
            running=engine.running,
            schedule={"run_time": config.run_time.strftime("%H:%M"), "active": False},
            last_run=None if last is None else {
                "started": last.started.isoformat(), "finished": last.finished.isoformat() if last.finished else None,
                "loaded": last.loaded, "not_loaded": last.not_loaded, "error": last.error or engine.last_error},
            folders=[{"id": f.id, "kind": f.kind, "ref": f.ref, "label": f.label, "paused": f.paused}
                     for f in ledger.folders()],
            files=files,
        )

    @app.post("/api/settings/folders")
    def add_folder():
        body = admin_json()
        kind = body.get("kind")
        ref = str(body.get("ref", "")).strip()
        if kind == "drive":
            ref = drive_folder_id(ref)
        if kind not in KINDS or not ref:
            return jsonify(error="Give a Google Drive folder link, or a folder path on this computer."), 400
        label = str(body.get("label", "")).strip() or (f"Drive folder {ref}" if kind == "drive" else Path(ref).name or ref)
        return jsonify(id=ledger.add_folder(kind, ref, label[:120])), 201

    @app.post("/api/settings/folders/<int:folder_id>/pause")
    def pause_folder(folder_id):
        body = admin_json()
        ledger.set_paused(folder_id, bool(body.get("paused")))
        return jsonify(ok=True)

    @app.delete("/api/settings/folders/<int:folder_id>")
    def remove_folder(folder_id):
        admin_json()
        ledger.remove_folder(folder_id)
        return jsonify(ok=True)

    @app.post("/api/settings/run-now")
    def run_now():
        admin_json()
        if not engine.start():
            return jsonify(error="A run is already in progress."), 409
        return jsonify(started=True), 202

    return app


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Run the HUFT dashboard service.")
    ap.add_argument("--config", default=str(ROOT / "config.toml"), help="settings file (default: config.toml here)")
    path = Path(ap.parse_args().config)
    if not path.exists():
        sys.exit(f"{path} not found. Copy config.example.toml to config.toml and fill it in.")
    config = config_module.load(path)
    if not config.admin_password_hash:
        print("Note: no admin password set, so nobody can change Settings. Run: python -m server.set_password")
    app = create_app(config)
    print(f"Dashboard: http://{config.host}:{config.port}/site/index.html")
    try:
        from waitress import serve
        serve(app, host=config.host, port=config.port)
    except ImportError:
        app.run(host=config.host, port=config.port)


if __name__ == "__main__":
    main()
