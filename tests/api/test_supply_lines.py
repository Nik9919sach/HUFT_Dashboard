"""PO lines, HUFT dispatch and warehouses in huft.db, with history (made-up files, no client data)."""
import os
import sqlite3

import pandas as pd
import pytest

from api import build_supply
from api import db as dbmod

B1, Z1, I1 = "Pune P2 - Feeder Warehouse", "PUN-DRY-MH2-KOREGAON", "PUN DELHIVERY"


def scorecard(d, day, rows):
    """rows: (po, warehouse, item, ordered, received, grn day, status)"""
    pd.DataFrame([{"po_number": p, "facility_name": w, "item_id": i, "po_qty": o, "grn_qty": r, "grn_date": g and g + " 00:00:00.000",
                   "po_status": s, "po_issue_date": "2026-10-09 00:00:00.000", "insert_dt_ist": day + " 00:00:00.000"}
                  for p, w, i, o, r, g, s in rows]).to_csv(d / f"Blinkit PO Fill Rate Scorecard - {pd.Timestamp(day):%d %b %Y}.csv", index=False)


def zepto(path, rows):
    """rows: (po, po day, item, ordered, received, status)"""
    pd.DataFrame([{"PO No.": p, "PO Date": f"{pd.Timestamp(t):%d %b %Y} 05:30 am", "Status": s, "Vendor Name": "TISEF PRIVATE LIMITED",
                   "Del Location": Z1, "SKU": i, "Qty": o, "GRN Quantity": r} for p, t, i, o, r, s in rows]).to_csv(path, index=False)


def zepto_grn(d, rows):
    """rows: (po, item, grn day, received)"""
    pd.DataFrame([{"PO Code": p, "SKU ID": i, "GRN Date": t + "T00:00:00Z", "GRN Quantity": q} for p, i, t, q in rows]).to_csv(d / "Zepto GRN Dump.csv", index=False)


def instamart(d, rows):
    pd.DataFrame([{"PoNumber": p, "FacilityName": I1, "PoCreatedAt": t + " 02:02:45", "Status": s, "VendorName": "TISEF PRIVATE LIMITED",
                   "SkuCode": i, "OrderedQty": o, "ReceivedQty": r} for p, t, i, o, r, s in rows]).to_csv(d / "Instamart PO Dump.csv", index=False)


def indent(path, rows):
    """rows: (indent day, partner, po, item, asked, delivered)"""
    pd.DataFrame([{"Indent Date": f"{pd.Timestamp(t):%d-%m-%Y}", "Partner": w, "Source": p, "External Product ID": i, "Demand Qty.": a,
                   "Delivered Qty.": q, "Sale Status": "Partially Delivered", "Indent Status": "Done", "Exception Reason": "-",
                   "Inventory Remark": "19 qty available at sister location"} for t, w, p, i, a, q in rows]).to_excel(path, index=False)


INDENT = "B2B Indent Fill Rate - All Platforms.xlsx"
BLINK = "BLINK COMMERCE PRIVATE LIMITED -Pune P2 Feeder warehouse"


@pytest.fixture
def d(tmp_path):
    d = tmp_path / "data"
    (d / "archive").mkdir(parents=True)
    with pd.ExcelWriter(d / "HUFT_Warehouse_City_Map.xlsx") as x:
        pd.DataFrame([["Blinkit", B1.upper(), "Pune"], ["Zepto", Z1, "Pune"]],
                     columns=["Platform", "Warehouse name in file", "Serving city (cleaned)"]).to_excel(x, sheet_name="Warehouse map", startrow=2, index=False)
        pd.DataFrame([["Blinkit", "Gurgaon", "Gurugram", "x"]], columns=["Platform", "Raw", "Std", "Why"]).to_excel(
            x, sheet_name="Name fixes", startrow=2, index=False)
    return d


@pytest.fixture
def load(d, tmp_path):
    return lambda: build_supply.fill(d, tmp_path / "huft.db")


@pytest.fixture
def ask(tmp_path):
    def run(sql):
        c = sqlite3.connect(tmp_path / "huft.db")
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()
    return run


LINES = "SELECT po_number, ordered, received, status FROM fact_supply_line ORDER BY po_number, item_id"


# ---------------------------------------------------------------- PO lines
def test_the_newest_scorecard_wins_and_old_lines_stay(d, load, ask):
    scorecard(d, "2026-10-19", [("1", B1, "77", 10, 0, None, "Pending"), ("2", B1, "77", 5, 5, "2026-10-12", "Serviced")])
    scorecard(d, "2026-10-26", [("1", B1, "77", 10, 8, "2026-10-20", "Serviced")])
    load()
    assert ask(LINES) == [("1", 10, 8, "Received"), ("2", 5, 5, "Received")]
    assert ask("SELECT grn_date, po_date FROM fact_supply_line WHERE po_number='1'") == [("2026-10-20", "2026-10-09")]


def test_loading_the_same_files_again_does_not_double_and_reads_nothing(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED")])
    indent(d / INDENT, [("2026-10-13", BLINK, "1", "77", 10, 4)])
    assert load()["files_read"] == 2
    before = ask(LINES), ask("SELECT * FROM fact_dispatch"), ask("SELECT value FROM meta WHERE key='data_version'")
    assert load()["files_read"] == 0
    assert (ask(LINES), ask("SELECT * FROM fact_dispatch"), ask("SELECT value FROM meta WHERE key='data_version'")) == before


def test_an_old_po_survives_a_new_dump(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 0, "PENDING_GRN")])
    load()
    zepto(d / "Zepto PO Dump.csv", [("P2", "2026-11-13", "AB-1", 7, 7, "COMPLETED")])
    load()
    assert [r[0] for r in ask(LINES)] == ["P1", "P2"]


def test_archived_dumps_fill_the_history_of_a_new_database(d, load, ask):
    zepto(d / "archive" / "20261021T000000__Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 0, "PENDING_GRN"),
                                                                 ("P0", "2026-10-12", "AB-1", 3, 3, "COMPLETED")])
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 18, "COMPLETED"), ("P2", "2026-10-22", "AB-1", 7, 7, "COMPLETED")])
    load()
    assert ask(LINES) == [("P0", 3, 3, "Received"), ("P1", 19, 18, "Received"), ("P2", 7, 7, "Received")]


def test_an_older_file_that_arrives_late_changes_nothing(d, load, ask):
    scorecard(d, "2026-10-26", [("1", B1, "77", 10, 8, "2026-10-20", "Serviced")])
    load()
    scorecard(d, "2026-10-19", [("1", B1, "77", 10, 0, None, "Pending")])
    load()
    assert ask(LINES) == [("1", 10, 8, "Received")]


def test_the_received_date_comes_from_the_grn_dump_and_is_kept(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED")])
    zepto_grn(d, [("P1", "ab-1", "2026-10-15", 19)])
    load()
    assert ask("SELECT grn_date FROM fact_supply_line") == [("2026-10-15",)]
    zepto_grn(d, [("P9", "ab-1", "2026-11-15", 5)])
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED"), ("P2", "2026-10-14", "AB-1", 1, 0, "PENDING_GRN")])
    load()
    assert ask("SELECT grn_date FROM fact_supply_line WHERE po_number='P1'") == [("2026-10-15",)]


def test_a_blinkit_line_at_two_warehouses_is_left_out(d, load, ask):
    scorecard(d, "2026-10-19", [("1", B1, "77", 10, 8, None, "Serviced"), ("1", "Pune P9", "77", 10, 8, None, "Serviced"),
                                ("2", B1, "77", 5, 5, None, "Serviced")])
    assert load()["two_warehouses"] == 2
    assert [r[0] for r in ask(LINES)] == ["2"]


def test_a_product_twice_on_one_po_is_added_up(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED"), ("P1", "2026-10-13", "AB-1", 5, 1, "COMPLETED")])
    load()
    assert ask(LINES) == [("P1", 24, 20, "Received")]


def test_only_huft_lines_are_loaded(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED")])
    f = d / "Zepto PO Dump.csv"
    f.write_text(f.read_text() + f.read_text().splitlines()[1].replace("TISEF", "OTHER").replace("P1", "P2") + "\n")
    load()
    assert [r[0] for r in ask(LINES)] == ["P1"]


# ---------------------------------------------------------------- dispatch
def test_the_newest_dispatch_file_wins_for_its_dates_and_older_dates_stay(d, load, ask):
    indent(d / "archive" / f"20261014T000000__{INDENT}", [("2026-10-12", BLINK, "1", "77", 10, 4), ("2026-10-13", BLINK, "2", "77", 10, 0)])
    indent(d / INDENT, [("2026-10-13", BLINK, "2", "77", 10, 9), ("2026-10-13", BLINK, "3", "77", 2, 2), ("2026-10-14", BLINK, "4", "77", 1, 1)])
    load()
    assert ask("SELECT indent_date, po_number, asked, delivered FROM fact_dispatch ORDER BY 1, 2") == [
        ("2026-10-12", "1", 10, 4), ("2026-10-13", "2", 10, 9), ("2026-10-13", "3", 2, 2), ("2026-10-14", "4", 1, 1)]
    assert "19 qty" in ask("SELECT remark FROM fact_dispatch LIMIT 1")[0][0]


def test_dispatch_finds_the_platform_and_its_warehouse(d, load, ask):
    scorecard(d, "2026-10-19", [("1", "Guwahati G2 - Feeder Warehouse", "77", 1, 1, None, "Serviced"),
                                ("2", "Super Store Dasna 2 - Warehouse", "77", 1, 1, None, "Serviced")])
    instamart(d, [("CMQPO1", "2026-10-13", "382", 16, 16, "COMPLETED")])
    indent(d / INDENT, [("2026-10-13", BLINK, "1", "77", 1, 1),
                        ("2026-10-13", "BLINK COMMERCE PRIVATE LIMITED Guwahati,  Guwahati 2 - Feeder Warehouse.", "2", "77", 1, 1),
                        ("2026-10-13", "BLINK COMMERCE PRIVATE LIMITED - Dasna 2 Warehouse", "3", "77", 1, 1),
                        ("2026-10-13", "ZEPTO LIMITED " + Z1, "P1", "AB-1", 1, 1),
                        ("2026-10-13", "CLOUDSTORE RETAIL PRIVATE LIMITED (Pune)", "CMQPO1", "382", 1, 1),   # only the PO tells
                        ("2026-10-13", "CLOUDSTORE RETAIL PRIVATE LIMITED (Nowhere)", "CMQPO9", "382", 1, 1)])
    stats = load()
    assert ask("SELECT platform, warehouse, item_id FROM fact_dispatch ORDER BY rowid") == [
        ("Blinkit", B1.upper(), "77"), ("Blinkit", "Guwahati G2 - Feeder Warehouse", "77"), ("Blinkit", "Super Store Dasna 2 - Warehouse", "77"),
        ("Zepto", Z1, "ab-1"), ("Instamart", I1, "382"), ("Instamart", None, "382")]
    assert stats["dispatch_no_warehouse"] == 1


# ---------------------------------------------------------------- warehouses
def test_only_confirmed_warehouses_have_a_city_and_spelling_is_one(d, load, ask):
    scorecard(d, "2026-10-19", [("1", B1, "77", 10, 8, None, "Serviced")])
    instamart(d, [("CMQPO1", "2026-10-13", "382", 16, 16, "COMPLETED")])
    load()
    assert ask("SELECT platform, warehouse, city FROM dim_warehouse ORDER BY 1") == [("Blinkit", B1.upper(), "Pune"), ("Zepto", Z1, "Pune")]
    assert ask("SELECT l.platform, w.city FROM fact_supply_line l LEFT JOIN dim_warehouse w USING(platform, warehouse) ORDER BY 1") == [
        ("Blinkit", "Pune"), ("Instamart", None)]


# ---------------------------------------------------------------- safety
def test_a_bad_file_changes_nothing_and_is_named(d, load, ask):
    scorecard(d, "2026-10-19", [("1", B1, "77", 10, 8, None, "Serviced")])
    load()
    scorecard(d, "2026-10-26", [("2", B1, "77", 10, 8, None, "Serviced")])
    (d / "Zepto PO Dump.csv").write_text("wrong,columns\n1,2\n")
    with pytest.raises(RuntimeError, match="Zepto PO Dump.csv"):
        load()
    assert [r[0] for r in ask(LINES)] == ["1"]


def test_no_supply_files_is_fine(tmp_path):
    (tmp_path / "empty").mkdir()
    assert build_supply.fill(tmp_path / "empty", tmp_path / "huft.db")["files_read"] == 0


def test_a_file_rewritten_with_the_same_size_is_read_again(d, load, ask):
    f = d / "Zepto PO Dump.csv"
    zepto(f, [("P1", "2026-10-13", "AB-1", 19, 11, "COMPLETED")])
    load()
    zepto(f, [("P1", "2026-10-13", "AB-1", 19, 18, "COMPLETED")])
    os.utime(f, (2e9, 2e9))
    load()
    assert ask(LINES) == [("P1", 19, 18, "Received")]


def test_rebuild_everything_reads_every_file_again(d, load, tmp_path):
    from api import build_db
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 11, "COMPLETED")])
    load()
    build_db.forget_days(tmp_path / "huft.db")
    assert load()["files_read"] == 1


def test_a_run_fills_supply_after_the_numbers(d, tmp_path, ask):
    from engine.config import load as load_config
    from engine.service import build_and_fill
    from tests.engine.test_fill_dashboard_db import _summaries
    (tmp_path / "config.toml").write_text('[engine]\ndata_dir = "data"\n[api]\ndata_db = "huft.db"\n', encoding="utf-8")
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED")])
    build_and_fill(load_config(tmp_path / "config.toml"), rebuild=lambda _d, out: _summaries(out, ["2026-10-01"]))(d, tmp_path / "summaries")
    assert [r[0] for r in ask(LINES)] == ["P1"] and ask("SELECT COUNT(*) FROM fact_sales") == [(1,)]
    assert dbmod.DATA_VERSION == 5      # 5 since the stock table (27 Dec 2026)


# ---------------------------------------------------------------- received late, and history from day folders
def test_a_quantity_received_after_the_po_left_the_dump_comes_from_the_grn(d, load, ask):
    """Zepto's PO file holds 14 days. An order that lands later stays at 0 there, and only the GRN has it."""
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 0, "PENDING_GRN"), ("P2", "2026-10-13", "AB-1", 9, 0, "PENDING_GRN")])
    zepto_grn(d, [("P1", "AB-1", "2026-11-02", 10), ("P1", "AB-1", "2026-11-03", 7)])
    load()
    assert ask(LINES)[0] == ("P1", 19, 17, "Received")
    assert ask(LINES)[1][2] == 0


def test_a_grn_never_lowers_what_the_po_file_says(d, load, ask):
    zepto(d / "Zepto PO Dump.csv", [("P1", "2026-10-13", "AB-1", 19, 19, "COMPLETED")])
    zepto_grn(d, [("P1", "AB-1", "2026-10-20", 4)])
    load()
    assert ask(LINES) == [("P1", 19, 19, "Received")]


def test_history_is_filled_from_day_folders(d, tmp_path, ask):
    """A folder with one folder per day fills the days the dumps in use no longer hold."""
    days = tmp_path / "days"
    for i in range(20):
        day = f"{pd.Timestamp('2026-10-01') + pd.Timedelta(days=i):%Y-%m-%d}"
        (days / day).mkdir(parents=True)
        zepto(days / day / "Zepto PO Dump.csv", [(f"P{i:02}", day, "AB-1", 5, 5, "COMPLETED"), (f"P{max(i - 6, 0):02}", day, "AB-1", 5, 5, "COMPLETED")])
        indent(days / day / INDENT, [(f"{pd.Timestamp(day) - pd.Timedelta(days=k):%Y-%m-%d}", BLINK, "1", "77", 10, 4) for k in range(14)])
    (days / "2026-10-05 copy").mkdir()
    (days / ".answers").mkdir()
    zepto(d / "Zepto PO Dump.csv", [("P19", "2026-10-20", "AB-1", 5, 5, "COMPLETED")])
    stats = build_supply.fill(d, tmp_path / "huft.db", history=days)
    assert stats["files_read"] < 10                          # one a week is enough, the files overlap
    assert [r[0] for r in ask("SELECT DISTINCT indent_date FROM fact_dispatch ORDER BY 1")][-20:] == [
        f"2026-10-{i:02}" for i in range(1, 21)]
    assert {"P05", "P12", "P19"} <= {r[0] for r in ask(LINES)}
    assert build_supply.fill(d, tmp_path / "huft.db", history=days)["files_read"] == 0


def test_test_data_is_labelled(d, load, ask):
    load()
    assert ask("SELECT value FROM meta WHERE key='test_data'") == []
    (d / "TEST_DATA.txt").write_text("Planted stories, 21 to 27 Dec 2026")
    load()
    assert ask("SELECT value FROM meta WHERE key='test_data'") == [("Planted stories, 21 to 27 Dec 2026",)]
    (d / "TEST_DATA.txt").unlink()
    load()
    assert ask("SELECT value FROM meta WHERE key='test_data'") == []
