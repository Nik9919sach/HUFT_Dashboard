"""Following a case up (plan step 8): status, real cause, notes, actions, recheck and the badge."""
import pytest

from api.rca import detect, store
from tests.api import rca_db
from tests.api.rca_db import day
from tests.api.test_rca_cases import data, fill, nina, rca_app, signed, start  # noqa: F401
from tests.api.test_rca_detect import Place, place, sales as two_platforms  # noqa: F401

CAUSE = {"kind": "cause", "text": "Late dispatch from Pune", "verdict": "useful"}
ACTION = {"action": "Chase the open POs", "owner": "Asha", "due": day(35)}


def weeks(*pune):
    """Pune's net sales week by week as a share of normal, everything else steady."""
    out = []
    for product in ("0", "1"):
        out += rca_db.weekly("Blinkit", "Delhi", product, [70e3] * len(pune)) + rca_db.weekly("Blinkit", "Pune", product, [70e3 * x for x in pune])
    return out + rca_db.weekly("Zepto", "Delhi", "2", [35e3] * len(pune))


def send(c, cid, what, status=200, **body):
    return data(c.post(f"/api/v1/rca/cases/{cid}/{what}", json=body, headers=c.h), status)


def refused(c, cid, what, status=422, **body):
    r = c.post(f"/api/v1/rca/cases/{cid}/{what}", json=body, headers=c.h)
    assert r.status_code == status, r.get_json()
    return r.get_json()["error"]["message"]


def badge(c):
    return data(c.get("/api/v1/rca/unread"))["open"]


@pytest.fixture
def cid(nina):  # noqa: F811
    return data(start(nina))["id"]


def test_a_new_case_is_open_with_nothing_filled_in(nina):  # noqa: F811
    case = data(start(nina))
    assert case["status"] == "open" and case["follow"] == {"status": "open", "closed_at": None, "cause": None, "notes": [], "actions": []}


# ---------------------------------------------------------------- status and badge
def test_a_case_goes_from_open_to_closed_with_a_real_cause(nina, cid, cfg, clock):  # noqa: F811
    assert badge(nina) == 1
    assert send(nina, cid, "status", to="review", was="open")["status"] == "review"
    assert badge(nina) == 0
    send(nina, cid, "notes", **CAUSE)
    clock.advance(60)
    f = send(nina, cid, "status", to="closed", was="review")
    assert (f["status"], f["closed_at"]) == ("closed", clock())
    assert f["cause"]["text"] == CAUSE["text"] and f["cause"]["verdict"] == "useful" and f["cause"]["who"] == "nina"
    assert data(nina.get("/api/v1/rca/cases"))["cases"][0]["status"] == "closed"


def test_the_badge_drops_when_a_case_closes_and_returns_when_it_opens(nina, cid):  # noqa: F811
    data(start(nina))
    assert badge(nina) == 2
    send(nina, cid, "notes", **CAUSE)
    send(nina, cid, "status", to="closed", was="open")
    assert badge(nina) == 1
    assert send(nina, cid, "status", to="open", was="closed")["closed_at"] is None
    assert badge(nina) == 2


def test_closing_needs_a_real_cause(nina, cid):  # noqa: F811
    assert "real cause" in refused(nina, cid, "status", to="closed", was="open")
    send(nina, cid, "notes", kind="note", text="Asked the warehouse")
    refused(nina, cid, "status", to="closed", was="open")


def test_two_people_changing_the_status_do_not_undo_each_other(rca_app, nina, cid):  # noqa: F811
    send(nina, cid, "status", to="review", was="open")
    assert "someone else" in refused(nina, cid, "status", 409, to="closed", was="open").lower()
    assert data(nina.get(f"/api/v1/rca/cases/{cid}"))["status"] == "review"


@pytest.mark.parametrize("body", [{}, {"to": "done", "was": "open"}, {"to": "review"}, {"to": 1, "was": "open"}])
def test_a_bad_status_is_refused(nina, cid, body):  # noqa: F811
    refused(nina, cid, "status", **body)


def test_a_muted_case_is_not_in_the_badge(nina, cfg):  # noqa: F811
    conn = store.open_rca(cfg.rca_db)
    store.save_check(conn, day(28), 1.0, dict(scope={"from": day(28), "to": day(34)}, title="Blinkit", who="Weekly check",
                                              outcome=(7, None, "no"), alert=None, muted=True))
    conn.close()
    assert badge(nina) == 0


# ---------------------------------------------------------------- notes
def test_notes_are_added_never_replaced(nina, cid):  # noqa: F811
    send(nina, cid, "notes", kind="note", text="First")
    send(nina, cid, "notes", **CAUSE)
    f = send(nina, cid, "notes", kind="cause", text="It was the price", verdict="wrong")
    assert [n["text"] for n in f["notes"]] == ["It was the price", CAUSE["text"], "First"]
    assert f["cause"]["text"] == "It was the price"


@pytest.mark.parametrize("body", [{"kind": "note", "text": "  "}, {"kind": "note", "text": "x" * 1001}, {"kind": "note"}, {"kind": "poem", "text": "x"},
                                  {"kind": "cause", "text": "x"}, {"kind": "cause", "text": "x", "verdict": "maybe"}])
def test_a_bad_note_is_refused(nina, cid, body):  # noqa: F811
    refused(nina, cid, "notes", **body)


# ---------------------------------------------------------------- actions
def test_an_action_has_an_owner_and_a_due_date(nina, cid):  # noqa: F811
    (a,) = send(nina, cid, "actions", **ACTION)["actions"]
    assert (a["action"], a["owner"], a["due"], a["done"], a["recheck"]) == ("Chase the open POs", "Asha", day(35), False, None)
    (a,) = send(nina, cid, f"actions/{a['id']}", done=True)["actions"]
    assert a["done"] is True
    row = data(nina.get("/api/v1/rca/cases"))["cases"][0]
    assert row["owner"] is None                         # nothing left to do
    send(nina, cid, "actions", action="Raise the PO", owner="Omar", due=day(36))
    row = data(nina.get("/api/v1/rca/cases"))["cases"][0]
    assert (row["owner"], row["due"]) == ("Omar", day(36))


def test_an_action_can_be_removed_and_leaves_a_note(nina, cid):  # noqa: F811
    aid = send(nina, cid, "actions", **ACTION)["actions"][0]["id"]
    f = data(nina.delete(f"/api/v1/rca/cases/{cid}/actions/{aid}", headers=nina.h))
    assert f["actions"] == [] and "Chase the open POs" in f["notes"][0]["text"]
    assert nina.delete(f"/api/v1/rca/cases/{cid}/actions/{aid}", headers=nina.h).status_code == 404


@pytest.mark.parametrize("change", [{"action": ""}, {"owner": " "}, {"owner": "x" * 61}, {"due": "soon"}, {"due": None}, {"due": day(33)}])
def test_a_bad_action_is_refused(nina, cid, change):  # noqa: F811
    refused(nina, cid, "actions", **{**ACTION, **change})


def test_an_action_of_another_case_is_not_found(nina, cid):  # noqa: F811
    aid = send(nina, cid, "actions", **ACTION)["actions"][0]["id"]
    other = data(start(nina))["id"]
    refused(nina, other, f"actions/{aid}", 404, done=True)
    refused(nina, other, f"actions/{aid}/recheck", 404)


# ---------------------------------------------------------------- recheck
def rechecked(c, cid, cfg, *pune, due=day(34)):
    """An action due on the last day of the case, then the weeks load, then Recheck."""
    aid = send(c, cid, "actions", **{**ACTION, "due": due})["actions"][0]["id"]
    if pune:
        for end in ("", "-wal", "-shm"):
            __import__("pathlib").Path(cfg.data_db + end).unlink(missing_ok=True)
        fill(cfg, weeks(*pune), 8)
    return aid


def test_a_recheck_before_a_full_week_says_when_to_come_back(nina, cid, cfg):  # noqa: F811
    aid = rechecked(nina, cid, cfg)
    text = refused(nina, cid, f"actions/{aid}/recheck")
    assert "full week" in text and "15 Nov 2026" in text and "8 Nov 2026" in text


def test_sales_that_came_back_are_back_in_range(nina, cid, cfg):  # noqa: F811
    aid = rechecked(nina, cid, cfg, 1, 1, 1, 1, 0.3, 1)
    r = send(nina, cid, f"actions/{aid}/recheck")["actions"][0]["recheck"]
    assert r["result"] == "back in range" and (r["from"], r["to"]) == (day(35), day(41))
    assert r["expected"] == pytest.approx(315e3, rel=1e-3)      # the bad week does not pull it down


def test_sales_that_stay_low_are_still_out(nina, cid, cfg):  # noqa: F811
    aid = rechecked(nina, cid, cfg, 1, 1, 1, 1, 0.3, 0.3, 0.3, due=day(41))
    r = send(nina, cid, f"actions/{aid}/recheck")["actions"][0]["recheck"]
    assert r["result"] == "still out" and r["change_pct"] == pytest.approx(-31.1, abs=0.2)


def test_sales_that_jump_the_other_way_say_so(nina, cid, cfg):  # noqa: F811
    aid = rechecked(nina, cid, cfg, 1, 1, 1, 1, 0.3, 2)
    assert send(nina, cid, f"actions/{aid}/recheck")["actions"][0]["recheck"]["result"] == "out the other way"


def test_an_automatic_case_rechecks_every_part_that_started_it(place):  # noqa: F811
    """Both platforms fell. The next week only Zepto is back, so the case is still out, whatever the total says."""
    place.do(store.set_alerts, True)
    rows = two_platforms(blinkit=0.7, zepto=0.7)
    place.load(rows)
    assert place.check() == "alert"
    (case,) = place.cases()
    more = [(day(35 + i), p, c, v, n / 0.8 / 7 * f, n / 7 * f, round(n / 7 * f / 160)) for i in range(7) for c in ("Delhi", "Pune")
            for p, v, n, f in (("Blinkit", "0", 140e3, 0.7), ("Zepto", "2", 70e3, 1.0))]
    place.load(rows + more)
    from api import db as dbmod
    conn = dbmod.open_data_ro(place.data)
    still = detect.still_out(conn, case["alert"], (day(35), day(41)), [(day(28), day(34), "case")])
    conn.close()
    assert any(s.startswith("Blinkit") for s in still) and not any(s.startswith("Zepto") for s in still)


# ---------------------------------------------------------------- access and old files
def test_only_people_with_the_page_can_follow_up(rca_app, nina, cid):  # noqa: F811
    omar = signed(rca_app, "omar")
    assert omar.get("/api/v1/rca/unread").status_code == 403
    for what in ("status", "notes", "actions", "actions/1", "actions/1/recheck"):
        assert omar.post(f"/api/v1/rca/cases/{cid}/{what}", json={}, headers=omar.h).status_code == 403
    assert nina.post(f"/api/v1/rca/cases/{cid}/notes", json=CAUSE).status_code == 403     # no anti-forgery header


def test_a_missing_case_is_not_found(nina):  # noqa: F811
    refused(nina, 99, "notes", 404, **CAUSE)


def test_running_again_keeps_the_follow_up(nina, cid):  # noqa: F811
    send(nina, cid, "notes", **CAUSE)
    assert data(nina.post(f"/api/v1/rca/cases/{cid}/rerun", json={}, headers=nina.h))["follow"]["cause"]["text"] == CAUSE["text"]


def test_the_excel_has_the_follow_up(nina, cid):  # noqa: F811
    from tests.api.test_rca_excel import book, excel, summary
    send(nina, cid, "notes", kind="cause", text="=1+1", verdict="useful")
    send(nina, cid, "actions", **ACTION)
    wb = book(excel(nina, cid))
    assert summary(wb)["Status"] == "Open" and summary(wb)["Real cause"] == "=1+1"
    text = [v for row in wb["Follow up"].iter_rows(values_only=True) for v in row if v]
    assert "Chase the open POs" in text and "Asha" in text
