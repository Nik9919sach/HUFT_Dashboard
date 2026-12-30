"""The Excel of one RCA case: it must say exactly what the saved case says."""
import copy
from datetime import datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from api.rca import store
from tests.api.rca_db import day
from tests.api.test_rca_cases import data, nina, rca_app, set_version, signed, start  # noqa: F401

LEVELS = ["Day", "Platform", "Region", "City", "Brand", "Category", "Variant"]
SHEETS = ["Summary", "Follow up", "Act on", "Why", "Warehouse", "What moved", "Moved unusually"] + LEVELS + ["How it was worked out"]


def excel(c, cid, status=200):
    resp = c.get(f"/api/v1/rca/cases/{cid}/excel")
    assert resp.status_code == status, resp.get_data()[:300]
    return resp


def book(resp):
    return load_workbook(BytesIO(resp.data))


def table(ws, first="Expected"):
    """The rows under the header that has this column, as dicts, up to the first empty row."""
    rows = list(ws.iter_rows(values_only=True))
    at = next(i for i, r in enumerate(rows) if first in r)
    out = []
    for r in rows[at + 1:]:
        if all(v is None for v in r):
            break
        out.append(dict(zip(rows[at], r)))
    return out


def summary(wb):
    return {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True, max_col=2) if r[0]}


@pytest.fixture
def case(nina):  # noqa: F811
    return data(start(nina))


@pytest.fixture
def wb(nina, case):  # noqa: F811
    return book(excel(nina, case["id"]))


def test_it_downloads_as_an_excel_file_named_after_the_case(nina, case):  # noqa: F811
    resp = excel(nina, case["id"])
    assert "spreadsheetml" in resp.headers["Content-Type"]
    assert f'filename="HUFT RCA case {case["id"]}, {case["from"]} to {case["to"]}.xlsx"' in resp.headers["Content-Disposition"]
    assert resp.headers["Cache-Control"] == "no-store"


def test_the_sheets(wb):
    assert wb.sheetnames == SHEETS


def test_the_summary_equals_the_case(wb, case):
    s, e = summary(wb), case["result"]["expected"]
    assert s["Result"] == case["result"]["headline"]
    assert (s["Expected net sales"], s["Actual net sales"], s["Gap"]) == (e["expected"], e["actual"], e["gap"])
    assert s["Change"] == pytest.approx(e["change_pct"] / 100)
    assert s["Filters"] == case["title"] and s["Started by"] == "nina"
    assert isinstance(s["From"], datetime)


@pytest.mark.parametrize("sheet", LEVELS)
def test_every_level_adds_up_to_the_summary(wb, case, sheet):
    rows, e = table(wb[sheet]), case["result"]["expected"]
    total = rows.pop()
    assert list(total.values())[0] == "Total" and rows
    for column, want in (("Expected", e["expected"]), ("Actual", e["actual"]), ("Gap", e["gap"])):
        assert total[column] == pytest.approx(want, abs=0.5)
        assert sum(r[column] for r in rows) == pytest.approx(total[column], abs=0.5)


def test_the_problem_city_is_marked(wb):
    first = table(wb["City"])[0]
    assert first["City"] == "Pune" and first["Note"] == "Stands out"


def test_act_on_has_the_short_list_and_its_total(wb, case):
    rows, short = table(wb["Act on"]), case["result"]["short_list"]
    whole, total = rows.pop(), rows.pop()
    assert whole["City"] == "Whole gap" and whole["Gap"] == case["result"]["expected"]["gap"]
    assert [r["City"] for r in rows] == [r["city"] for r in short["rows"]]
    assert total["Gap"] == pytest.approx(short["gap"])


def test_discount_effect_is_only_a_percent(wb, case):
    row = next(r for r in table(wb["What moved"]) if r["Driver"].strip() == "Discount")
    box = next(b for b in case["result"]["tree"] if b["key"] == "discount")
    assert row["Effect on net sales (INR)"] is None
    assert row["Effect, % of expected sales"] == pytest.approx(box["effect_pct"] / 100)


def test_the_last_sheet_has_the_dates_limits_and_data_version(wb, case):
    text = "\n".join(str(v) for r in wb[SHEETS[-1]].iter_rows(values_only=True) for v in r if v is not None)
    assert "Data version" in text and "7" in text
    assert "at least 20% of the gap" in text and "do not prove why" in text
    assert text.count("Earlier period") == len(case["result"]["windows"])


def test_a_name_that_looks_like_a_formula_stays_text(case):
    from api.rca import excel as mod
    c = copy.deepcopy(case) | {"data_version": 1}
    c["data_version"] = 7
    c["title"] = "=1+1"
    for rows in [lv["rows"] for lv in c["result"]["levels"]] + [c["result"]["short_list"]["rows"]]:
        for r in rows:
            r["label"] = "=HYPERLINK(\"http://x\")\x07"
    wb = load_workbook(BytesIO(mod.workbook_bytes(c)))
    cells = [x for ws in wb for r in ws.iter_rows() for x in r if isinstance(x.value, str) and x.value.startswith("=")]
    assert len(cells) > 3 and {x.data_type for x in cells} == {"s"}


def test_an_old_case_gives_its_saved_numbers(nina, case, cfg):  # noqa: F811
    before = summary(book(excel(nina, case["id"])))
    set_version(cfg, 8, "UPDATE fact_sales SET net_sales = net_sales * 2")
    assert summary(book(excel(nina, case["id"]))) == before


def test_a_case_that_could_not_run_has_no_excel(nina):  # noqa: F811
    from tests.api.rca_db import day
    cid = data(start(nina, **{"from": day(0), "to": day(6)}))["id"]
    assert excel(nina, cid, 409).get_json()["error"]["code"] == "NO_RESULT"


def test_who_may_download(rca_app, nina, case):  # noqa: F811
    assert rca_app.test_client().get(f"/api/v1/rca/cases/{case['id']}/excel").status_code == 401
    excel(signed(rca_app, "omar"), case["id"], 403)
    excel(nina, 999, 404)


def test_small_falls_get_one_minus_sign():
    """Excel adds the minus itself in the last part of a format, but not in the parts with a condition."""
    from api.rca.excel import _inr
    crore, lakh, rest = _inr(-706).split(";")
    assert "]-" in crore and "]-" in lakh and "-" not in rest


@pytest.mark.parametrize("sheet,columns", [("City", ["Region"]), ("Variant", ["Size", "Platform", "Brand", "Category"]),
                                           ("Act on", ["Region", "Size", "Platform", "Brand", "Category", "Own change"])])
def test_the_columns_to_filter_by_are_filled(wb, sheet, columns):
    rows = [r for r in table(wb[sheet]) if not {"Total", "Whole gap"} & set(r.values())]
    assert rows and all(r[c] is not None for r in rows for c in columns)


def test_own_change_in_act_on_is_gap_over_expected(wb):
    row = table(wb["Act on"])[0]
    assert row["Own change"] == pytest.approx(row["Gap"] / row["Expected"])


def test_a_case_on_test_data_says_so_in_the_summary(cfg, nina):  # noqa: F811
    assert "Data" not in summary(book(excel(nina, data(start(nina))["id"])))
    set_version(cfg, 8, "INSERT INTO meta(key,value) VALUES('test_data','Test data with planted stories')")
    assert summary(book(excel(nina, data(start(nina))["id"])))["Data"] == "Test data with planted stories"


def test_every_item_has_its_reason_and_action(wb, case):
    why = case["result"]["why"]
    rows = table(wb["Why"], "Likely reason")
    assert why and [(r["City"], r["Variant"]) for r in rows] == [(i["city"], i["label"]) for i in why]
    for r, i in zip(rows, why):
        assert r["Likely reason"] == (i["likely"]["label"] if i["likely"] else "Needs your input")
        assert r["Do now"] == i["action"]["now"] and r["Stop it next time"] == i["action"]["next"]
        assert r["Gap"] == i["gap"]


def test_every_cause_is_listed_with_its_proof(wb, case):
    want = [(i["city"], i["label"], c["label"], c["state"].capitalize(), c["text"]) for i in case["result"]["why"] for c in i["causes"]]
    got = table(wb["Why"], "Evidence")
    assert [(r["City"], r["Variant"], r["Cause"], r["Result"], r["Evidence"]) for r in got] == want


def test_act_on_names_the_reason_next_to_the_gap(wb, case):
    rows = table(wb["Act on"])
    pairs = {(i["city"], i["label"]): i for i in case["result"]["why"]}
    named = [r for r in rows if (r["City"], r["Variant"]) in pairs]
    assert named and all(r["Do now"] == pairs[r["City"], r["Variant"]]["action"]["now"] for r in named)


def test_the_warehouse_sheet_says_when_there_is_none(wb, case):
    rows = table(wb["Warehouse"], "Warehouse")
    assert len(rows) == sum(max(1, len(i["warehouses"])) for i in case["result"]["why"])
    assert "No confirmed warehouse for this city." in [r["Note"] for r in rows]


def test_the_warehouse_sheet_has_the_units_and_the_short_pos(case):
    from api.rca import excel as xl
    c = copy.deepcopy(case) | {"data_version": 1}
    item = c["result"]["why"][0]
    item["warehouse_note"], item["supply_until"] = None, "2026-11-08"
    item["warehouses"] = [{"warehouse": "Pune P2", "received": 56, "ordered": 140, "usual": 140.0, "pos": ["2896610309920", "PO2"]}]
    row = table(load_workbook(BytesIO(xl.workbook_bytes(c)))["Warehouse"], "Warehouse")[0]
    assert (row["Warehouse"], row["Received"], row["Usual"], row["Ordered"]) == ("Pune P2", 56, 140, 140)
    assert row["Received, % of usual"] == pytest.approx(0.4) and row["Latest short POs"] == "2896610309920, PO2"


def test_a_case_saved_before_reasons_existed_still_opens(case):
    from api.rca import excel as xl
    c = copy.deepcopy(case) | {"data_version": 1}
    del c["result"]["why"]
    names = load_workbook(BytesIO(xl.workbook_bytes(c))).sheetnames
    assert names == [s for s in SHEETS if s not in ("Why", "Warehouse")]


def test_an_automatic_case_says_what_started_it(nina, cfg):  # noqa: F811
    from api.rca import detect, store
    conn = store.open_rca(cfg.rca_db)
    store.set_alerts(conn, True)
    store.add_event(conn, day(22), day(23), "Diwali", "asha", 1.0)
    conn.close()
    assert detect.check(cfg.data_db, cfg.rca_db, 1.0) == "alert"
    cid = data(nina.get("/api/v1/rca/cases"))["cases"][0]["id"]
    wb = book(excel(nina, cid))
    s = summary(wb)
    assert s["Started by"] == "Weekly check"
    assert s["What started it"].startswith("Total net sales ") and "normal range" in s["What started it"]
    how = [r[0].value for r in wb["How it was worked out"].iter_rows(max_col=1)]
    assert "Marked events near these dates: Diwali (27 Oct 2026 to 28 Oct 2026). Earlier periods with one were not compared with." in how
