"""Settings, Run now and the daily run, inside the dashboard service (one address, one sign-in).

  GET    /api/v1/settings/state               anyone with the Settings page: folders, runs, files,
                                              the days the dashboard holds, the code version
  POST   /api/v1/settings/folders             admin: link a folder {kind: drive|local, ref, label}
  POST   /api/v1/settings/folders/<id>/pause  admin: {paused: true|false}
  DELETE /api/v1/settings/folders/<id>        admin: unlink a folder (its history is kept)
  POST   /api/v1/settings/run-now             admin: start a run now (one at a time). It copies new
                                              files, rebuilds the numbers and fills the dashboard.

Admins are the dashboard's own admin accounts (api/auth): the same username and password open the
dashboard and change Settings. Every change goes to the audit log.
"""
from datetime import datetime
from pathlib import Path

from flask import current_app, g, request

from engine import service
from engine.ledger import Ledger
from engine.signatures import LABELS
from engine.sources import DriveSource, LocalFolderSource

from .auth import store
from .auth.guard import guard
from .envelope import ApiError, ok

KINDS = ("drive", "local")


def attach(app, engine_config, *, build_fn=None, make_source=None, now_fn=None, schedule=False, catch_up=False):
    """Give the app its engine: Settings routes, Run now, and (schedule=True) the daily run.
    catch_up=True fills any days the dashboard's database lacks, in the background, at start."""

    def default_source(folder):
        if folder.kind == "drive":
            return DriveSource(folder.ref, credentials_file=engine_config.credentials_file)
        return LocalFolderSource(folder.ref)

    ledger = Ledger(engine_config.db_path)
    engine = service.Engine(engine_config, ledger, build_fn or service.build_and_fill(engine_config),
                            make_source or default_source,
                            now_fn or (lambda: datetime.now().replace(microsecond=0)),
                            code=service.code_on_disk())
    scheduler = service.Scheduler(engine, ledger, engine_config.run_time, engine.now_fn)
    app.extensions["huft_engine"] = engine
    app.extensions["huft_scheduler"] = scheduler
    _register(app, engine, scheduler, ledger, engine_config)
    if catch_up:
        engine.start_catch_up()
    if schedule:
        scheduler.start()
    return engine


def _cfg():
    return current_app.config["HUFT"]


def _audit(event, detail=None):
    store.audit(g.auth, event, _cfg().clock(), g.user["username"], request.remote_addr, detail)


def _body():
    if not request.is_json:
        raise ApiError(415, "BAD_BODY", "Send the request as JSON.")
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}


def _register(app, engine, scheduler, ledger, config):

    def dashboard_view():
        """Which sales days the dashboard can show now, so nobody has to check by hand."""
        if not config.dashboard_db:
            return None
        days = sorted(service.dashboard_days(config.dashboard_db))
        return {"days": len(days), "first": days[0] if days else None, "last": days[-1] if days else None}

    def code_view():
        running, disk = engine.code, service._cached_disk_code()
        return {"running": running, "on_disk": disk,
                "restart_needed": bool(running and disk and running != disk)}

    @app.get("/api/v1/settings/state")
    @guard("page:settings")
    def settings_state():
        last = ledger.last_run()
        files = ledger.files_view()
        for group in files.values():
            for item in group:
                item["report_label"] = LABELS.get(item["report_type"], "")
        return {
            "admin": g.user["role"] == "admin",
            "running": engine.running,
            "schedule": {"run_time": config.run_time.strftime("%H:%M"), "active": scheduler.active,
                         "next_run": scheduler.next_run().isoformat() if scheduler.active else None},
            "dashboard": dashboard_view(),
            "code": code_view(),
            "last_run": None if last is None else {
                "started": last.started.isoformat(), "finished": last.finished.isoformat() if last.finished else None,
                "loaded": last.loaded, "not_loaded": last.not_loaded, "code": last.code,
                "error": last.error or engine.last_error},
            "folders": [{"id": f.id, "kind": f.kind, "ref": f.ref, "label": f.label, "paused": f.paused}
                        for f in ledger.folders()],
            "files": files,
        }

    @app.post("/api/v1/settings/folders")
    @guard("admin")
    def settings_add_folder():
        body = _body()
        kind = body.get("kind")
        ref = str(body.get("ref", "")).strip()
        if kind == "drive":
            ref = service.drive_folder_id(ref)
        if kind not in KINDS or not ref:
            raise ApiError(400, "BAD_FOLDER", "Give a Google Drive folder link, or a folder path on this computer.")
        label = str(body.get("label", "")).strip() or (f"Drive folder {ref}" if kind == "drive" else Path(ref).name or ref)
        fid = ledger.add_folder(kind, ref, label[:120])
        _audit("folder_linked", f"id={fid} kind={kind}")
        return ok(_cfg(), {"id": fid}, 201)

    @app.post("/api/v1/settings/folders/<int:folder_id>/pause")
    @guard("admin")
    def settings_pause_folder(folder_id):
        paused = bool(_body().get("paused"))
        ledger.set_paused(folder_id, paused)
        _audit("folder_paused" if paused else "folder_resumed", f"id={folder_id}")
        return {"paused": paused}

    @app.delete("/api/v1/settings/folders/<int:folder_id>")
    @guard("admin")
    def settings_remove_folder(folder_id):
        ledger.remove_folder(folder_id)
        _audit("folder_unlinked", f"id={folder_id}")
        return {"removed": True}

    @app.post("/api/v1/settings/run-now")
    @guard("admin")
    def settings_run_now():
        _body()
        if not engine.start():
            raise ApiError(409, "RUN_GOING", "A run is already in progress.")
        _audit("run_started")
        return ok(_cfg(), {"started": True}, 202)
