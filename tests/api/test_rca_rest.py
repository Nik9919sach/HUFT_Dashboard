"""The rest of the client review of the RCA pages (30 Dec 2026)."""
from tests.api.test_rca_cases import data, nina, rca_app, signed, start  # noqa: F401


def test_a_case_says_what_was_found(nina):  # noqa: F811
    case = data(start(nina))
    assert "Pune" in data(nina.get(f"/api/v1/rca/cases/{case['id']}"))["finding"]


def test_a_case_with_no_likely_reason_can_still_save_a_real_cause_and_close(nina):  # noqa: F811
    """6.8 and L3: a normal week, or a case where nothing checked fits, says so and closes."""
    cid = data(start(nina))["id"]
    f = data(nina.post(f"/api/v1/rca/cases/{cid}/notes", json={"kind": "cause", "text": "Normal week.", "verdict": "none"}, headers=nina.h))
    assert f["cause"]["verdict"] == "none"
    f = data(nina.post(f"/api/v1/rca/cases/{cid}/status", json={"to": "closed", "was": "open"}, headers=nina.h))
    assert f["status"] == "closed"


def test_the_alert_rules_give_every_limit(nina):  # noqa: F811
    a = data(nina.get("/api/v1/rca/alerts"))
    assert (a["floor_pct"], a["price_pct"], a["discount_pts"]) == (6, 3, 2)
