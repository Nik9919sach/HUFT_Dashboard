"""The case list says what moved each case and where (client review L1 and L4, 30 Dec 2026)."""
import json


from api.rca import findings as fd
from api.rca import store
from tests.api.test_rca_cases import data, nina, rca_app, signed, start  # noqa: F401


def zepto():
    """The Zepto case of 10 to 16 May 2027 from the client review, cut down to what findings reads."""
    return {
        "expected": {"gap": 565632.0, "change_pct": 8.15, "outside": True},
        "verdict": "found",
        "tree": [{"key": "net", "effect": 565632.0}, {"key": "orders", "effect": 0.0}, {"key": "aov", "effect": 565632.0},
                 {"key": "atq", "effect": 916713.0}, {"key": "asp", "effect": -351081.0}, {"key": "mrp", "effect": -33420.0},
                 {"key": "discount"}, {"key": "mix", "effect": -8711.0}],
        "levels": [{"by": "region", "rows": [{"label": "East", "gap": 22850.0}, {"label": "West", "gap": 107627.0},
                                              {"label": "South", "gap": 216613.0}, {"label": "North", "gap": 218543.0}]},
                   {"by": "city", "rows": [{"label": "Delhi", "region": "North", "gap": 60000.0},
                                            {"label": "Bengaluru", "region": "South", "gap": 169741.0},
                                            {"label": "Patna", "region": "East", "gap": -5000.0}]}],
        "movers": {"city": [{}] * 6, "variant": [{}]},
    }


def test_the_finding_names_the_drivers_and_the_place():
    f = fd.findings(zepto())
    assert f["finding"] == ("More units per city added ₹9.17 lakh. Lower selling prices took away ₹3.51 lakh. "
                            "Bengaluru and the North region led the rise.")
    assert (f["unusual_cities"], f["unusual_variants"]) == (6, 1)


def test_a_fall_names_the_biggest_fall_and_skips_small_drivers():
    r = zepto()
    r["expected"]["gap"] = -1363748.0
    r["tree"] = [{"key": "orders", "effect": 0.0}, {"key": "atq", "effect": -1152190.0}, {"key": "asp", "effect": -211558.0}]
    r["levels"] = [{"by": "region", "rows": [{"label": "North", "gap": -709359.0}, {"label": "West", "gap": 100972.0}]},
                   {"by": "city", "rows": [{"label": "Delhi", "region": "North", "gap": -300000.0}, {"label": "Pune", "region": "West", "gap": 90000.0}]}]
    f = fd.findings(r)
    assert f["finding"] == "Fewer units per city took away ₹11.52 lakh. Delhi, in the North region, led the fall."


def test_a_small_gap_is_written_in_rupees():
    assert fd.amount(63233) == "₹63,233" and fd.amount(-150000) == "₹1.50 lakh"


def test_no_result_has_no_finding():
    assert fd.findings(None) is None


def test_the_list_has_findings_also_for_a_case_saved_before_them(nina, cfg):  # noqa: F811
    case = data(start(nina))
    row = data(nina.get("/api/v1/rca/cases"))["cases"][0]
    assert "Pune" in row["finding"] and row["unusual_cities"] >= 0
    # A case saved before 30 Dec has no finding in its summary. The list works it out from the saved result.
    conn = store.open_rca(cfg.rca_db)
    with conn:
        old = {k: v for k, v in row.items() if k in store.SUMMARY or k == "verdict"}
        conn.execute("UPDATE case_runs SET summary=? WHERE case_id=?", (json.dumps(old), case["id"]))
    conn.close()
    again = data(nina.get("/api/v1/rca/cases"))["cases"][0]
    assert again["finding"] == row["finding"]
