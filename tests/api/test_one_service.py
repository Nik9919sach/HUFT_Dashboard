"""One service: the dashboard, Settings, Run now and the daily run, from one address and one sign-in.

Settings uses the dashboard's own accounts: an admin changes it, a viewer given the Settings page
can only look, and nobody signed out sees anything. Made-up files only, no client data.
"""
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from api import db as dbmod
from api.app import create_app
from api.auth import store
from api.config import Config
from engine.config import Config as EngineConfig
from tests.engine.test_fill_dashboard_db import _summaries
from tests.test_inbox_sales import offtake_row, write_csv

ADMIN = ("boss", "correct-horse-battery")
VIEWER = ("viewer", "another-long-password")


class SlowBuild:
    def __init__(self):
        self.release, self.calls = threading.Event(), 0

    def __call__(self, data_dir, out_dir):
        self.calls += 1
        self.release.wait(5)


@pytest.fixture(autouse=True)
def _fresh_code_cache():
    from engine import service
    service._disk_cache.clear()
    yield
    service._disk_cache.clear()


@pytest.fixture
def svc(tmp_path):
    """Build a merged app. Returns a factory so a test can pass its own build_fn."""
    made = []

    def make(build_fn=None, schedule=False, catch_up=False):
        cfg = Config(data_db=str(tmp_path / "huft.db"), auth_db=str(tmp_path / "auth.db"),
                     secret_key=Fernet.generate_key(), secure_cookie=False)
        eng = EngineConfig(run_time=datetime.strptime("07:00", "%H:%M").time(),
                           data_dir=tmp_path / "data", out_dir=tmp_path / "summaries", db_path=tmp_path / "state.db",
                           credentials_file=tmp_path / "secrets" / "google.json", dashboard_db=tmp_path / "huft.db")
        conn = dbmod.open_auth(cfg.auth_db)
        if not store.get_user_by_name(conn, ADMIN[0]):
            store.create_user(conn, ADMIN[0], ADMIN[1], role="admin")
            store.create_user(conn, VIEWER[0], VIEWER[1], role="viewer", pages=["home", "settings"])
        conn.close()
        app = create_app(cfg, engine_config=eng, build_fn=build_fn, schedule=schedule, catch_up=catch_up)
        app.testing = False
        made.append(app)
        return app

    make.drop = tmp_path / "drop"
    make.drop.mkdir()
    make.tmp = tmp_path
    yield make
    for app in made:
        app.extensions["huft_engine"].join()
        app.extensions["huft_engine"].ledger.close()


def signed_in(app, who):
    c = app.test_client()
    r = c.post("/api/v1/auth/login", json={"username": who[0], "password": who[1]})
    assert r.status_code == 200, r.get_json()
    c.h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}
    return c


def state(c):
    r = c.get("/api/v1/settings/state")
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def run_and_wait(app, c):
    r = c.post("/api/v1/settings/run-now", json={}, headers=c.h)
    app.extensions["huft_engine"].join()
    return r


# ---- one address, one sign-in ----------------------------------------------------------------

def test_one_app_answers_dashboard_and_settings_calls(svc):
    app = svc()
    c = signed_in(app, ADMIN)
    assert c.get("/api/v1/auth/me").status_code == 200
    s = state(c)
    assert s["admin"] is True and s["folders"] == [] and s["running"] is False


def test_signed_out_sees_nothing(svc):
    c = svc().test_client()
    assert c.get("/api/v1/settings/state").status_code == 401
    for url in ("/api/v1/settings/folders", "/api/v1/settings/run-now"):
        assert c.post(url, json={}).status_code == 401


def test_viewer_can_look_but_not_change(svc):
    app = svc()
    c = signed_in(app, VIEWER)
    assert state(c)["admin"] is False
    calls = [("post", "/api/v1/settings/folders", {"kind": "local", "ref": "x"}),
             ("post", "/api/v1/settings/folders/1/pause", {"paused": True}),
             ("delete", "/api/v1/settings/folders/1", None),
             ("post", "/api/v1/settings/run-now", {})]
    for method, url, body in calls:
        assert getattr(c, method)(url, json=body, headers=c.h).status_code == 403, url


def test_viewer_without_the_settings_page_is_refused(svc):
    app = svc()
    conn = dbmod.open_auth(str(svc.tmp / "auth.db"))
    store.create_user(conn, "plain", "yet-another-password")   # default pages: home and trends
    conn.close()
    c = signed_in(app, ("plain", "yet-another-password"))
    assert c.get("/api/v1/settings/state").status_code == 403


def test_changes_need_the_anti_forgery_header(svc):
    app = svc()
    c = signed_in(app, ADMIN)
    assert c.post("/api/v1/settings/run-now", json={}).status_code == 403


def test_old_addresses_are_gone(svc):
    c = signed_in(svc(), ADMIN)
    for url in ("/api/login", "/api/settings/state"):
        assert c.get(url).status_code == 404


# ---- Settings flow on the merged app --------------------------------------------------------

def test_link_folder_then_run_now_loads_the_file(svc):
    calls = []
    app = svc(build_fn=lambda d, o: calls.append(d))
    c = signed_in(app, ADMIN)
    r = c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop), "label": "Drop"}, headers=c.h)
    assert r.status_code == 201 and r.get_json()["data"]["id"]
    write_csv(svc.drop / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
    assert run_and_wait(app, c).status_code == 202
    s = state(c)
    assert [f["name"] for f in s["files"]["loaded"]] == ["QC_Offtake_Fact_Zepto.csv"]
    assert s["files"]["loaded"][0]["report_label"] == "Sales (offtake)"
    assert s["last_run"]["loaded"] == 1 and len(calls) == 1


def test_pause_unlink_and_bad_input(svc):
    app = svc()
    c = signed_in(app, ADMIN)
    fid = c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h).get_json()["data"]["id"]
    assert c.post(f"/api/v1/settings/folders/{fid}/pause", json={"paused": True}, headers=c.h).status_code == 200
    assert state(c)["folders"][0]["paused"] is True
    assert c.delete(f"/api/v1/settings/folders/{fid}", headers=c.h).status_code == 200
    assert state(c)["folders"] == []
    for body in ({"kind": "ftp", "ref": "x"}, {"kind": "drive", "ref": ""}, {"kind": "local"}):
        r = c.post("/api/v1/settings/folders", json=body, headers=c.h)
        assert r.status_code == 400 and r.get_json()["error"]["message"]


def test_drive_link_becomes_folder_id(svc):
    c = signed_in(svc(), ADMIN)
    c.post("/api/v1/settings/folders", json={
        "kind": "drive", "ref": "https://drive.google.com/drive/folders/1AbC_dEf-123?usp=sharing"}, headers=c.h)
    f = state(c)["folders"][0]
    assert (f["ref"], f["label"]) == ("1AbC_dEf-123", "Drive folder 1AbC_dEf-123")


def test_run_now_twice_second_gets_409(svc):
    slow = SlowBuild()
    app = svc(build_fn=slow)
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    write_csv(svc.drop / "a.csv", [offtake_row()])
    assert c.post("/api/v1/settings/run-now", json={}, headers=c.h).status_code == 202
    deadline = time.time() + 5
    while slow.calls == 0 and time.time() < deadline:
        time.sleep(0.02)
    assert state(c)["running"] is True
    second = c.post("/api/v1/settings/run-now", json={}, headers=c.h)
    assert second.status_code == 409
    assert second.get_json()["error"]["message"] == "A run is already in progress."
    slow.release.set()
    app.extensions["huft_engine"].join()
    assert state(c)["running"] is False


def test_secrets_never_in_the_state(svc):
    c = signed_in(svc(), ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    body = c.get("/api/v1/settings/state").get_data(as_text=True)
    assert "google.json" not in body and "pw_hash" not in body


def test_settings_changes_go_to_the_audit_log(svc):
    app = svc()
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    events = [e["event"] for e in c.get("/api/v1/admin/audit").get_json()["data"]["events"]]
    assert "folder_linked" in events


# ---- the run fills the dashboard, and the start fills any gap -------------------------------

def _days(db):
    c = sqlite3.connect(db)
    try:
        return [r[0] for r in c.execute("SELECT DISTINCT date FROM rollup_sales_day ORDER BY date")]
    finally:
        c.close()


def test_run_now_puts_the_new_days_on_the_dashboard_with_no_restart(svc):
    days = ["2026-10-01", "2026-10-02"]
    app = svc(build_fn=None)
    eng = app.extensions["huft_engine"]
    from engine.service import build_and_fill
    eng.build_fn = build_and_fill(eng.config, rebuild=lambda d, o: _summaries(Path(o), days))
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    write_csv(svc.drop / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
    run_and_wait(app, c)
    assert _days(svc.tmp / "huft.db") == days
    s = state(c)
    assert s["dashboard"] == {"days": 2, "first": "2026-10-01", "last": "2026-10-02"}
    assert not s["last_run"]["error"]
    # the running dashboard sees the new data on its next call: no restart
    assert c.get("/api/v1/meta/version").get_json()["data"]["data_version"] >= 1


def test_start_fills_days_the_dashboard_is_missing(svc):
    """A run that rebuilt the numbers but never filled the database (21 Dec): the next start fixes it."""
    _summaries(svc.tmp / "summaries", ["2026-10-01", "2026-10-02", "2026-10-03"])
    app = svc(catch_up=True)
    app.extensions["huft_engine"].join()
    assert _days(svc.tmp / "huft.db") == ["2026-10-01", "2026-10-02", "2026-10-03"]


def test_schedule_runs_inside_the_service(svc):
    app = svc(schedule=True)
    try:
        c = signed_in(app, ADMIN)
        assert state(c)["schedule"]["active"] is True
    finally:
        app.extensions["huft_scheduler"].stop()


def test_without_engine_config_the_dashboard_still_works(tmp_path):
    cfg = Config(data_db=str(tmp_path / "huft.db"), auth_db=str(tmp_path / "auth.db"),
                 secret_key=Fernet.generate_key(), secure_cookie=False)
    app = create_app(cfg)
    assert "huft_engine" not in app.extensions


# ---- which code is running -------------------------------------------------------------------

def test_state_says_which_code_runs_and_when_a_restart_is_needed(svc, monkeypatch):
    from engine import service
    monkeypatch.setattr(service, "code_on_disk", lambda: "aaaaaaa")
    app = svc()
    c = signed_in(app, ADMIN)
    code = state(c)["code"]
    assert code == {"running": "aaaaaaa", "on_disk": "aaaaaaa", "restart_needed": False}
    monkeypatch.setattr(service, "code_on_disk", lambda: "bbbbbbb")
    service._disk_cache.clear()
    code = state(c)["code"]
    assert code["running"] == "aaaaaaa" and code["on_disk"] == "bbbbbbb" and code["restart_needed"] is True


def test_each_run_records_the_code_it_ran_on(svc, monkeypatch):
    from engine import service
    monkeypatch.setattr(service, "code_on_disk", lambda: "ccccccc")
    app = svc(build_fn=lambda d, o: None)
    c = signed_in(app, ADMIN)
    run_and_wait(app, c)
    assert state(c)["last_run"]["code"] == "ccccccc"


# ---- one command: api.serve builds everything from one config.toml --------------------------

def test_one_config_file_starts_the_dashboard_and_the_engine(tmp_path):
    from api.serve import build
    key = Fernet.generate_key().decode()
    p = tmp_path / "config.toml"
    p.write_text(f'[engine]\nrun_time = "07:00"\ndata_dir = "data"\nout_dir = "summaries"\ndb_path = "state.db"\n'
                 f'[api]\ndata_db = "{(tmp_path / "huft.db").as_posix()}"\nauth_db = "{(tmp_path / "auth.db").as_posix()}"\n'
                 f'secret_key = "{key}"\nsecure_cookie = false\n', encoding="utf-8")
    cfg, eng, app = build(p, schedule=False, catch_up=False)
    try:
        assert eng.dashboard_db == tmp_path / "huft.db"
        assert "huft_engine" in app.extensions
        assert any(r.rule == "/api/v1/settings/state" for r in app.url_map.iter_rules())
        assert any(r.rule == "/api/v1/home/cards" or r.rule.startswith("/api/v1/home") for r in app.url_map.iter_rules())
    finally:
        app.extensions["huft_engine"].ledger.close()


def test_server_app_starts_the_same_service():
    import server.app
    import api.serve
    assert server.app.main is api.serve.main


# ---- fast runs (plan fix 3): progress, Stop, run log, folder test -------------------------------

def test_progress_and_run_log_after_a_run(svc):
    app = svc(build_fn=lambda d, o: None)
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    (svc.drop / "2026-10-01").mkdir()
    write_csv(svc.drop / "2026-10-01" / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
    run_and_wait(app, c)
    s = state(c)
    run = s["runs"][0]
    assert (run["new"], run["skipped"], run["loaded"], run["trigger"], run["stopped"]) == (1, 0, 1, "Run now", False)
    assert set(run["step_seconds"]) >= {"finding", "checking", "copying", "rebuilding"}
    assert s["progress"]["active"] is False and s["progress"]["recent"][0]["state"] == "loaded"
    files = c.get(f"/api/v1/settings/runs/{run['id']}/files").get_json()["data"]["files"]
    assert [f["name"] for f in files] == ["2026-10-01/QC_Offtake_Fact_Zepto.csv"]
    assert files[0]["report_label"] == "Sales (offtake)"
    p = c.get("/api/v1/settings/progress").get_json()["data"]
    assert p["running"] is False
    run_and_wait(app, c)                                   # nothing new the second time
    assert state(c)["runs"][0]["skipped"] == 1


def test_run_log_excel_download(svc):
    from io import BytesIO
    from openpyxl import load_workbook
    app = svc(build_fn=lambda d, o: None)
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    write_csv(svc.drop / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
    run_and_wait(app, c)
    r = c.get("/api/v1/settings/runs.xlsx")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    wb = load_workbook(BytesIO(r.data))
    assert wb.sheetnames == ["Runs", "Files"] and wb["Files"]["B2"].value == "QC_Offtake_Fact_Zepto.csv"
    assert signed_in(app, VIEWER).get("/api/v1/settings/runs.xlsx").status_code == 200
    assert app.test_client().get("/api/v1/settings/runs.xlsx").status_code == 401


def test_stop_ends_the_run_and_only_admins_may(svc):
    slow = SlowBuild()
    app = svc(build_fn=slow)
    c = signed_in(app, ADMIN)
    assert c.post("/api/v1/settings/stop", json={}, headers=c.h).status_code == 409      # nothing going
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    write_csv(svc.drop / "a.csv", [offtake_row()])
    c.post("/api/v1/settings/run-now", json={}, headers=c.h)
    deadline = time.time() + 5
    while slow.calls == 0 and time.time() < deadline:
        time.sleep(0.02)
    v = signed_in(app, VIEWER)
    assert v.post("/api/v1/settings/stop", json={}, headers=v.h).status_code == 403
    assert c.post("/api/v1/settings/stop", json={}, headers=c.h).status_code == 200
    assert c.get("/api/v1/settings/progress").get_json()["data"]["progress"]["stopping"] is True
    slow.release.set()
    app.extensions["huft_engine"].join()


def test_rebuild_everything_reads_every_file_again(svc):
    calls = []
    app = svc(build_fn=lambda d, o: calls.append(d))
    c = signed_in(app, ADMIN)
    c.post("/api/v1/settings/folders", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    write_csv(svc.drop / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
    run_and_wait(app, c)
    assert c.post("/api/v1/settings/run-now", json={"full": True}, headers=c.h).status_code == 202
    app.extensions["huft_engine"].join()
    run = state(c)["runs"][0]
    assert (run["trigger"], run["skipped"]) == ("Rebuild everything", 1)
    assert len(calls) == 2                                 # rebuilt even though no file was new


def test_test_folder_counts_files_before_linking(svc):
    c = signed_in(svc(), ADMIN)
    for day in ("2026-10-01", "2026-10-02"):
        (svc.drop / day).mkdir()
        write_csv(svc.drop / day / "QC_Offtake_Fact_Zepto.csv", [offtake_row(date=day)])
    r = c.post("/api/v1/settings/folders/test", json={"kind": "local", "ref": str(svc.drop)}, headers=c.h)
    got = r.get_json()["data"]
    assert (got["ok"], got["files"], got["day_folders"]) == (True, 2, 2) and got["bytes"] > 0
    missing = c.post("/api/v1/settings/folders/test", json={"kind": "local", "ref": str(svc.tmp / "nope")}, headers=c.h)
    assert missing.get_json()["data"]["ok"] is False and "not found" in missing.get_json()["data"]["message"]
    assert state(c)["folders"] == []                       # a test links nothing
    v = signed_in(svc(), VIEWER)
    assert v.post("/api/v1/settings/folders/test", json={"kind": "local", "ref": "x"}, headers=v.h).status_code == 403
