"""Settings, Run now and the daily run, inside the dashboard service (one address, one sign-in).

  GET    /api/v1/settings/state               anyone with the Settings page: folders, runs, files,
                                              the days the dashboard holds, the code version
  POST   /api/v1/settings/folders             admin: link a folder {kind: drive|local, ref, label}
  POST   /api/v1/settings/folders/<id>/pause  admin: {paused: true|false}
  DELETE /api/v1/settings/folders/<id>        admin: unlink a folder (its history is kept)
  POST   /api/v1/settings/run-now             admin: start a run now (one at a time). It copies new
                                              files, rebuilds the numbers and fills the dashboard.
                                              {full: true} = Rebuild everything: every file read again
                                              and every day rebuilt and written.
  POST   /api/v1/settings/stop                admin: stop the run after the file it is on
  POST   /api/v1/settings/folders/test        admin: look in a folder before linking it {kind, ref}:
                                              how many files, how big, how many day folders
  GET    /api/v1/settings/progress            the run going now: step, files done, time left, live list
  GET    /api/v1/settings/runs/<id>/files     the files one run looked at
  GET    /api/v1/settings/runs.xlsx           the run log as an Excel file

Admins are the dashboard's own admin accounts (api/auth): the same username and password open the
dashboard and change Settings. Every change goes to the audit log.
"""
from datetime import datetime
from pathlib import Path

from flask import Response, current_app, g, request

from engine import runlog, service
from engine.ledger import Ledger
from engine.signatures import CLIENT_SET, LABELS, WEEKLY
from pipeline import warehouse_check
from engine.sources import DriveSource, LocalFolderSource, SourceError

from .auth import store
from .auth.guard import guard
from .envelope import ApiError, ok
from .rca import detect

KINDS = ("drive", "local")


def attach(app, engine_config, *, build_fn=None, make_source=None, now_fn=None, schedule=False, catch_up=False):
    """Give the app its engine: Settings routes, Run now, and (schedule=True) the daily run.
    catch_up=True fills any days the dashboard's database lacks, in the background, at start."""

    def default_source(folder):
        if folder.kind == "drive":
            return DriveSource(folder.ref, credentials_file=engine_config.credentials_file)
        return LocalFolderSource(folder.ref)

    cfg = app.config["HUFT"]
    ledger = Ledger(engine_config.db_path)
    engine = service.Engine(engine_config, ledger, build_fn or service.build_and_fill(engine_config),
                            make_source or default_source,
                            now_fn or (lambda: datetime.now().replace(microsecond=0)),
                            code=engine_config.code or service.code_on_disk(),
                            after_run=lambda: detect.after_run(cfg.data_db, cfg.rca_db, cfg.clock()))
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


def _changes_allowed():
    if _cfg().view_only:
        raise ApiError(403, "VIEW_ONLY", "Settings is view only here. Load files on the main computer.")


def _body():
    _changes_allowed()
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
        running, disk = engine.code, config.code or service._cached_disk_code()
        return {"running": running, "on_disk": disk,
                "restart_needed": bool(running and disk and running != disk)}

    def runs_view(limit=30):
        out = []
        for r in ledger.runs(limit):
            steps = r.pop("steps") or {}
            r["seconds"] = round(sum(steps.values())) if steps else None
            r["step_seconds"] = steps
            out.append(r)
        return out

    @app.get("/api/v1/settings/state")
    @guard("page:settings")
    def settings_state():
        last = ledger.last_run()
        files = ledger.files_view()
        for group in files.values():
            for item in group:
                item["report_label"] = LABELS.get(item["report_type"], "")
        return {
            "progress": engine.progress.snapshot(),
            "runs": runs_view(),
            "admin": g.user["role"] == "admin" and not _cfg().view_only,
            "view_only": _cfg().view_only,
            "running": engine.running,
            "schedule": {"run_time": config.run_time.strftime("%H:%M"), "active": scheduler.active,
                         "next_run": scheduler.next_run().isoformat() if scheduler.active else None},
            "dashboard": dashboard_view(),
            "code": code_view(),
            "last_run": None if last is None else {
                "started": last.started.isoformat(), "finished": last.finished.isoformat() if last.finished else None,
                "loaded": last.loaded, "not_loaded": last.not_loaded, "code": last.code,
                "error": last.error or engine.last_error},
            "folders": [{"id": f.id, "kind": f.kind, "ref": "" if _cfg().view_only else f.ref, "label": f.label, "paused": f.paused}
                        for f in ledger.folders()],
            "files": files,
            "expected": expected_view(),
            "warehouses": warehouse_check.read_check(config.out_dir),
        }

    def expected_view():
        """The files the client sends, each with when one was last loaded (None: never yet)."""
        seen = ledger.last_loaded()
        return [{"report_type": t, "label": LABELS[t], "weekly": t in WEEKLY, "last_loaded": seen.get(t)}
                for t in CLIENT_SET]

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
        _changes_allowed()
        ledger.remove_folder(folder_id)
        _audit("folder_unlinked", f"id={folder_id}")
        return {"removed": True}

    @app.post("/api/v1/settings/run-now")
    @guard("admin")
    def settings_run_now():
        full = bool(_body().get("full"))
        if not engine.start("Rebuild everything" if full else "Run now", full=full):
            raise ApiError(409, "RUN_GOING", "A run is already in progress.")
        _audit("run_started", "full" if full else None)
        return ok(_cfg(), {"started": True}, 202)

    @app.post("/api/v1/settings/stop")
    @guard("admin")
    def settings_stop():
        _body()
        if not engine.stop():
            raise ApiError(409, "NO_RUN", "No run is going.")
        _audit("run_stop_asked")
        return {"stopping": True}

    @app.get("/api/v1/settings/progress")
    @guard("page:settings")
    def settings_progress():
        return {"running": engine.running, "progress": engine.progress.snapshot()}

    @app.get("/api/v1/settings/runs/<int:run_id>/files")
    @guard("page:settings")
    def settings_run_files(run_id):
        files = ledger.run_files(run_id)
        for item in files:
            item["report_label"] = LABELS.get(item["report_type"] or "", "")
        return {"files": files}

    @app.get("/api/v1/settings/runs.xlsx")
    @guard("page:settings")
    def settings_runs_excel():
        stamp = datetime.now().strftime("%Y-%m-%d")
        return Response(runlog.workbook_bytes(ledger), headers={
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": f'attachment; filename="HUFT run log {stamp}.xlsx"',
            "Cache-Control": "no-store"})

    @app.post("/api/v1/settings/folders/test")
    @guard("admin")
    def settings_test_folder():
        body = _body()
        kind = body.get("kind")
        ref = str(body.get("ref", "")).strip()
        if kind == "drive":
            ref = service.drive_folder_id(ref)
        if kind not in KINDS or not ref:
            raise ApiError(400, "BAD_FOLDER", "Give a Google Drive folder link, or a folder path on this computer.")
        source = (DriveSource(ref, credentials_file=config.credentials_file) if kind == "drive"
                  else LocalFolderSource(ref))
        try:
            files = source.scan()
        except SourceError as exc:
            return {"ok": False, "message": str(exc)}
        except Exception as exc:   # a path Windows cannot read, a network drive that is offline
            return {"ok": False, "message": f"Could not read the folder: {exc}"}
        days = {f.name.split("/")[0] for f in files if "/" in f.name}
        size = sum(f.size or 0 for f in files)
        return {"ok": True, "files": len(files), "bytes": size, "day_folders": len(days),
                "message": "" if files else "The folder has no CSV or Excel files yet."}
