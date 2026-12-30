"""Automatic alerts (plan step 11): the switch, the event list and the weekly check."""
import sqlite3
from datetime import datetime

import pytest

from api import db as dbmod
from api.auth import store as users
from api.rca import detect, store
from engine.service import Engine
from tests.api import rca_db
from tests.api.rca_db import day, weekly
from tests.api.test_rca_cases import WEEK, data, nina, rca_app, set_version, signed, start  # noqa: F401


def sales(blinkit=1.0, zepto=1.0, weeks=5, off=0.2):
    """Steady weeks, then a last week moved by these factors."""
    out = []
    for platform, product, net, f in (("Blinkit", "0", 140e3, blinkit), ("Zepto", "2", 70e3, zepto)):
        for city in ("Delhi", "Pune"):
            rows = weekly(platform, city, product, [net] * (weeks - 1) + [net * f])
            if off != 0.2:      # the last week at another discount, same MRP and units
                rows = [(d, p, c, v, g, g * (1 - off) if d >= day(7 * weeks - 7) else n, u) for d, p, c, v, g, n, u in rows]
            out += rows
    return out


class Place:
    def __init__(self, tmp_path):
        self.data, self.rca, self.n = str(tmp_path / "d.db"), str(tmp_path / "rca.db"), 0

    def load(self, rows):
        self.n += 1
        for end in ("", "-wal", "-shm"):
            p = __import__("pathlib").Path(self.data + end)
            p.unlink(missing_ok=True)
        rca_db.make(self.data, rows).close()
        conn = dbmod.open_data_rw(self.data)
        conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('data_version',?)", (str(self.n),))
        conn.close()

    def cases(self):
        conn = store.open_rca(self.rca)
        out = [store.get_case(conn, c["id"]) for c in store.list_cases(conn)]
        conn.close()
        return out

    def check(self):
        return detect.check(self.data, self.rca, 1_800_000_000.0)

    def do(self, fn, *args):
        conn = store.open_rca(self.rca)
        try:
            return fn(conn, *args)
        finally:
            conn.close()


@pytest.fixture
def place(tmp_path):
    p = Place(tmp_path)
    p.do(store.set_alerts, True)
    return p


# ---------------------------------------------------------------- when it checks
def test_it_is_off_until_someone_turns_it_on(tmp_path):
    p = Place(tmp_path)
    p.load(sales(blinkit=0.5))
    assert p.check() == "off" and p.cases() == []


def test_a_normal_week_makes_no_case_and_is_remembered(place):
    place.load(sales())
    assert place.check() == "normal" and place.cases() == []
    assert place.do(store.last_check) == {"week": day(28), "checked_at": 1_800_000_000.0, "case_id": None}


def test_a_week_with_days_missing_waits(place):
    place.load([r for r in sales(blinkit=0.5) if r[0] != day(34)])
    place.check()
    assert place.cases() == [] and place.do(store.last_check)["week"] == day(21)


def test_a_week_with_one_platform_missing_a_day_waits(place):
    place.load([r for r in sales(blinkit=0.5) if (r[0], r[1]) != (day(31), "Zepto")])
    place.check()
    assert place.cases() == []


def test_running_twice_makes_one_case(place):
    place.load(sales(blinkit=0.5))
    assert (place.check(), place.check()) == ("alert", "already checked")
    assert len(place.cases()) == 1


def test_new_numbers_for_a_checked_week_raise_nothing_by_themselves(place):
    place.load(sales())
    place.check()
    place.load(sales(blinkit=0.5))
    assert place.check() == "already checked" and place.cases() == []


def test_too_little_history_is_not_an_error(place):
    place.load(sales(weeks=3))
    assert place.check() == "not enough history"
    assert place.do(store.last_check) is None


def test_no_data_at_all_is_not_an_error(place):
    place.load([])
    assert place.check() == "no full week"


# ---------------------------------------------------------------- what it makes
def test_one_platform_out_makes_the_case_on_that_platform(place):
    place.load(sales(blinkit=0.5))
    place.check()
    (case,) = place.cases()
    assert (case["title"], case["origin"], case["started_by"], case["muted"]) == ("Blinkit", "auto", "Weekly check", False)
    assert (case["from"], case["to"]) == (day(28), day(34))
    assert case["result"]["verdict"] in ("found", "spread evenly")
    fired = {(a["scope"], a["box"]) for a in case["alert"]}
    assert ("Blinkit", "net") in fired and ("Total", "net") in fired


def test_two_platforms_out_make_one_case_on_the_total(place):
    place.load(sales(blinkit=0.5, zepto=0.5))
    place.check()
    (case,) = place.cases()
    assert case["title"] == "All platforms"


def test_a_discount_change_alone_starts_a_case(place):
    place.load(sales(off=0.24))         # 4 points deeper, sales 5% lower
    place.check()
    (case,) = place.cases()
    assert {a["box"] for a in case["alert"]} == {"discount", "asp"}
    line = next(a for a in case["alert"] if a["box"] == "discount" and a["scope"] == "Blinkit")
    assert line["actual"] == pytest.approx(24) and (line["low"], line["high"]) == pytest.approx((18, 22))


def test_automatic_alerts_use_six_percent(place):
    place.load(sales(blinkit=0.945, zepto=0.945))       # 5.5% under
    assert place.check() == "normal"
    place.load(sales(blinkit=0.93, zepto=0.93))
    place.do(lambda c: c.execute("DELETE FROM checks") and c.commit())
    assert place.check() == "alert"
    assert place.cases()[0]["result"]["limits"]["sales_floor"] == 0.06


def test_a_week_with_a_marked_event_is_muted(place):
    place.do(store.add_event, day(30), day(31), "Diwali", "asha", 1.0)
    place.load(sales(blinkit=2.0, zepto=2.0))
    place.check()
    assert place.cases()[0]["muted"] is True


def test_a_failed_analysis_still_leaves_a_case_with_the_reason(place, monkeypatch):
    monkeypatch.setattr(detect.run_mod, "run", lambda *a, **k: 1 / 0)
    place.load(sales(blinkit=0.5))
    assert place.check() == "alert"
    (case,) = place.cases()
    assert case["state"] == "failed" and "division" not in case["error"]


def test_an_rca_file_from_before_alerts_still_opens(tmp_path):
    p = Place(tmp_path)
    old = sqlite3.connect(p.rca)
    old.execute("CREATE TABLE cases(id INTEGER PRIMARY KEY, created_at REAL NOT NULL, started_by TEXT NOT NULL, origin TEXT NOT NULL,"
                " title TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open')")
    old.execute("INSERT INTO cases VALUES(1, 1.0, 'nina', 'manual', 'Blinkit', '{\"from\":\"2026-10-05\",\"to\":\"2026-10-11\"}', 'open')")
    old.commit()
    old.close()
    p.do(lambda c: store.add_run(c, 1, 2.0, (1, None, "x")))
    (case,) = p.cases()
    assert case["muted"] is False and case["alert"] is None


# ---------------------------------------------------------------- the daily run
class Ledger:
    def __init__(self, rebuild_failed=False):
        self.rebuild_failed = rebuild_failed

    def last_steps(self):
        return {}

    def get_flag(self, name):
        return name == "needs_rebuild" and self.rebuild_failed


def engine(after, monkeypatch, run=lambda **k: None, rebuild_failed=False):
    from engine import service
    monkeypatch.setattr(service, "run_once", run)

    class Cfg:
        data_dir = out_dir = "x"
        dashboard_db = None
    e = Engine(Cfg(), Ledger(rebuild_failed), None, None, lambda: datetime(2026, 12, 28, 7), after_run=after)
    e.start()
    e.join()
    return e


def test_the_daily_run_ends_with_the_check(monkeypatch):
    seen = []
    assert engine(lambda: seen.append(1), monkeypatch).last_error == "" and seen == [1]


def test_a_broken_check_does_not_break_the_daily_run(monkeypatch):
    assert engine(lambda: 1 / 0, monkeypatch).last_error == ""


def test_no_check_after_a_run_that_stopped(monkeypatch):
    seen = []

    def boom(**k):
        raise RuntimeError("no disk")
    engine(lambda: seen.append(1), monkeypatch, boom)
    assert seen == []


def test_no_check_while_the_new_numbers_are_not_loaded(monkeypatch):
    seen = []
    engine(lambda: seen.append(1), monkeypatch, rebuild_failed=True)
    assert seen == []


def test_a_problem_in_the_check_is_kept_for_the_page(place, monkeypatch):
    place.load(sales())
    monkeypatch.setattr(detect, "check", lambda *a: 1 / 0)
    detect.after_run(place.data, place.rca, 5.0)
    assert place.do(store.get_setting, "check_problem") == "5.0"
    monkeypatch.undo()
    detect.after_run(place.data, place.rca, 6.0)
    assert place.do(store.get_setting, "check_problem") is None


# ---------------------------------------------------------------- switch and events on the page
@pytest.fixture
def asha(rca_app, cfg):  # noqa: F811
    conn = dbmod.open_auth(cfg.auth_db)
    users.create_user(conn, "asha", "correct-horse-battery", role="admin", now=cfg.clock())
    conn.close()
    return signed(rca_app, "asha")


def send(c, method, path, body=None, status=200):
    return data(getattr(c, method)("/api/v1/rca/" + path, json=body or {}, headers=c.h), status)


def test_an_admin_can_switch_alerts_and_everyone_sees_it(asha, nina):  # noqa: F811
    assert data(nina.get("/api/v1/rca/alerts")) == {"on": False, "last": None, "problem_at": None, "events": [], "floor_pct": 6, "price_pct": 3, "discount_pts": 2}
    assert send(asha, "post", "alerts", {"on": True})["on"] is True
    assert data(nina.get("/api/v1/rca/alerts"))["on"] is True


def test_only_admins_change_the_switch_and_the_events(nina):  # noqa: F811
    for method, path in (("post", "alerts"), ("post", "events"), ("delete", "events/1")):
        assert getattr(nina, method)("/api/v1/rca/" + path, json={}, headers=nina.h).status_code == 403


@pytest.mark.parametrize("on", ["yes", 1, None])
def test_the_switch_takes_only_on_or_off(asha, on):
    assert asha.post("/api/v1/rca/alerts", json={"on": on}, headers=asha.h).status_code == 422


def test_events_can_be_added_and_removed(asha):
    got = send(asha, "post", "events", {"name": " Diwali ", "from": "2026-11-06", "to": "2026-11-10"})["events"]
    assert [(e["name"], e["from"], e["to"], e["added_by"]) for e in got] == [("Diwali", "2026-11-06", "2026-11-10", "asha")]
    assert send(asha, "delete", f"events/{got[0]['id']}")["events"] == []
    assert asha.delete("/api/v1/rca/events/99", json={}, headers=asha.h).status_code == 404


@pytest.mark.parametrize("body", [{"name": "", "from": "2026-11-06", "to": "2026-11-10"},
                                  {"name": "x" * 81, "from": "2026-11-06", "to": "2026-11-10"},
                                  {"name": "Diwali", "from": "2026-11-10", "to": "2026-11-06"},
                                  {"name": "Diwali", "from": "2026-11-06", "to": "2027-11-06"},
                                  {"name": "Diwali", "from": "6 Nov", "to": "2026-11-10"},
                                  {"name": "Diwali", "from": "20261106", "to": "20261110"},
                                  {"name": "Diwali"}, {"name": 5, "from": "2026-11-06", "to": "2026-11-06"}])
def test_a_bad_event_is_refused(asha, body):
    r = asha.post("/api/v1/rca/events", json=body, headers=asha.h)
    assert r.status_code == 422 and data(asha.get("/api/v1/rca/alerts"))["events"] == []


# ---------------------------------------------------------------- events in a case started by hand
def test_a_case_is_not_compared_with_an_event_week(asha, nina):  # noqa: F811
    send(asha, "post", "events", {"name": "Diwali", "from": day(22), "to": day(23)})
    r = data(start(nina))["result"]
    assert [w["from"] for w in r["windows"]] == [day(0), day(7), day(14)]
    assert r["events"] == [{"from": day(22), "to": day(23), "name": "Diwali"}]


def test_a_level_uses_the_events_the_case_ran_with(asha, nina):  # noqa: F811
    case = data(start(nina))
    before = send(nina, "post", f"cases/{case['id']}/drill", {"by": "city"})
    send(asha, "post", "events", {"name": "Diwali", "from": day(0), "to": day(16)})     # leaves too little history
    assert send(nina, "post", f"cases/{case['id']}/drill", {"by": "city"}) == before


def test_run_again_on_an_automatic_case_keeps_its_limits(asha, nina, cfg):  # noqa: F811
    send(asha, "post", "alerts", {"on": True})
    assert detect.check(cfg.data_db, cfg.rca_db, 1.0) == "alert"
    row = data(nina.get("/api/v1/rca/cases"))["cases"][0]
    assert row["origin"] == "auto" and row["muted"] is False
    again = send(nina, "post", f"cases/{row['id']}/rerun")
    assert again["run_no"] == 2 and again["result"]["limits"]["sales_floor"] == 0.06 and again["alert"]
    assert data(start(nina))["result"]["limits"]["sales_floor"] == 0.05


# ---------------------------------------------------------------- the whole way
def test_a_planted_week_makes_one_case_through_a_full_run(cfg, tmp_path):
    """The real service: Run now rebuilds, fills the dashboard's database, then the week is checked."""
    import json
    from pathlib import Path
    from api.app import create_app
    from engine.config import load
    from engine.service import build_and_fill
    from tests.engine.test_fill_dashboard_db import _summaries

    def rebuild(_data_dir, out_dir):
        out = Path(out_dir)
        _summaries(out, [])
        doc = json.loads((out / "sales.json").read_text(encoding="utf-8"))
        for w in range(5):
            for i in range(7):
                for platform, product in (("Zepto", "1"), ("Blinkit", "2")):
                    units = 50 if w == 4 and platform == "Zepto" else 100
                    doc["rows"].append([day(7 * w + i), platform, "Pune", product, 100.0 * units, 80.0 * units, units, units, 90.0, 1, 90.0, 1])
        (out / "sales.json").write_text(json.dumps(doc), encoding="utf-8")
        doc = json.loads((out / "products.json").read_text(encoding="utf-8"))
        doc["rows"].append(["Blinkit", "2", "HUFT", "Dog Treats", "B", "1 kg", 1])
        (out / "products.json").write_text(json.dumps(doc), encoding="utf-8")

    toml = tmp_path / "config.toml"
    toml.write_text('[engine]\ndata_dir = "raw"\nout_dir = "out"\ndb_path = "state.db"\n[api]\ndata_db = "huft.db"\n', encoding="utf-8")
    (tmp_path / "raw").mkdir()
    config = load(toml)
    assert str(config.dashboard_db) == cfg.data_db
    conn = store.open_rca(cfg.rca_db)
    store.set_alerts(conn, True)
    eng = create_app(cfg, config, build_fn=build_and_fill(config, rebuild=rebuild)).extensions["huft_engine"]
    for _ in range(2):
        eng.ledger.set_flag("needs_rebuild", True)
        assert eng.start()
        eng.join(60)
        assert eng.last_error == "" and not eng.running
    (case,) = store.list_cases(conn)
    conn.close()
    assert (case["title"], case["origin"], case["state"]) == ("Zepto", "auto", "done")
    assert case["change_pct"] == pytest.approx(-50, abs=1)
