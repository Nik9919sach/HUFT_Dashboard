"""Settings online: everything can be read, nothing can be changed or run."""
import pytest

from api.app import create_app
from tests.api.conftest import csrf, login


@pytest.fixture
def online(cfg, data_db, admin, tmp_path):
    from datetime import time
    from engine.config import Config as EngineConfig
    from engine.ledger import Ledger
    cfg.view_only = "28 Dec 2026, 6:00 pm"
    db = tmp_path / "state.db"
    led = Ledger(db)
    led.add_folder("local", "D:/secret/place", "Daily files")
    led.close()
    app = create_app(cfg, EngineConfig(time(7), tmp_path, tmp_path, db, tmp_path / "none.json", tmp_path / "huft.db"))
    c = app.test_client()
    c.h = csrf(login(c, *admin))
    return c


def test_an_admin_sees_the_page_as_view_only(online):
    d = online.get("/api/v1/settings/state").get_json()["data"]
    assert d["admin"] is False and d["view_only"] == "28 Dec 2026, 6:00 pm"
    assert [(f["label"], f["ref"]) for f in d["folders"]] == [("Daily files", "")]      # no paths of the main computer
    assert online.get("/api/v1/settings/runs.xlsx").status_code == 200


@pytest.mark.parametrize("method, path", [("post", "run-now"), ("post", "stop"), ("post", "folders"), ("post", "folders/test"),
                                          ("post", "folders/1/pause"), ("delete", "folders/1")])
def test_the_server_refuses_every_change(online, method, path):
    r = getattr(online, method)("/api/v1/settings/" + path, json={"kind": "local", "ref": "C:/"}, headers=online.h)
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "VIEW_ONLY"
