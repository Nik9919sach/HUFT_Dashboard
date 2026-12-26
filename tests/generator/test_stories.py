"""Planted stories: linked problems with a known answer, laid over made-up day folders."""
import pandas as pd
import pytest

from pipeline import client_format as cf
from pipeline.generator import stories as st

W1, W2 = "Pune P2 - Feeder Warehouse", "Pune P3 - Feeder Warehouse"
INDENT = "B2B Indent Fill Rate - All Platforms.xlsx"
DAYS = [f"2026-12-{d}" for d in range(18, 24)]          # 21 Dec is a Monday
STORIES = [
    dict(kind="short", name="Short", platform="Blinkit", city="Pune", item_id="77", start="2026-12-21", end="2026-12-23",
         arrive_from="2026-12-19", keep=0.25),
    dict(kind="stuck", name="Stuck", platform="Blinkit", city="Pune", item_id="78", start="2026-12-21", end="2026-12-23", keep=0.3),
    dict(kind="offer", name="Offer", platform="Instamart", city=None, item_id="im1", start="2026-12-18", end="2026-12-20",
         extra_discount=10.0, lift=0.6),
    dict(kind="delist", name="Delist", platform="Zepto", city=None, item_id="ab-1", start="2026-12-21", end="2026-12-23", keep=0.2),
]
ROWS = [("Blinkit", "Pune", "77"), ("Blinkit", "Delhi", "77"), ("Blinkit", "Pune", "78"), ("Blinkit", "Pune", "79"),
        ("Instamart", "Pune", "IM1"), ("Zepto", "Pune", "AB-1")]


def sales(day):
    out = pd.DataFrame([{**{c: "" for c in cf.CLIENT_COLUMNS}, "Platform": p, "Date": day, "City": c, "Category": "Dog Food",
                         "Product ID": "p" + i, "Item ID": i, "Offtake (MRP)": "100000.00", "Offtake (SP)": "90000.00",
                         "Offtake (Qty)": "1000", "Est. Category Share": "5.0", "Est. Category Share (SP)": "5.0", "Wt. OSA %": "90.0",
                         "Avg. OSA %": "90.0", "DS Listing %": "80.0", "Wt. OSA % in LS": "92.0", "Avg. OSA % in LS": "92.0",
                         "Wt. Discount %": "10.0", "MRP": "100", "Selling Price": "90.0"} for p, c, i in ROWS])
    return out[cf.CLIENT_COLUMNS]


# po, warehouse, item, qty, arrives
POS = [("11050200000000", W1, "77", 100, "2026-12-20"), ("11040200000000", W1, "77", 40, "2026-12-15"),
       ("11050300000000", W2, "77", 60, "2026-12-21"), ("11050400000000", W1, "78", 80, "2026-12-20")]


# The generator names a partner at random, so its dispatch sits at the wrong warehouse.
WRONG = {"Indent Date": "12-12-2026", "Partner": "ZEPTO LIMITED - Goa G1", "Source": "P1", "External Product ID": "AB-1", "Demand Qty.": 5,
         "Reserved Qty.": 5, "Delivered Qty.": 5, "Sale Status": "Fully Delivered", "Indent Status": "Done", "Inventory Remark": "-",
         "Exception Reason": "-"}


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    src, out = tmp_path_factory.mktemp("src"), tmp_path_factory.mktemp("out")
    for day in DAYS:
        f = src / day
        f.mkdir()
        sales(day).to_csv(f / cf.CLIENT_SALES_FILE, index=False, lineterminator="\n")
        pd.DataFrame([{"po_number": f"{float(p):.5E}", "facility_name": w, "order_date": "2026-12-12 00:00:00 +0000 UTC", "po_state": "Fulfilled",
                       "item_id": i, "units_ordered": q, "total_grn_quantity": q if a <= day else 0,
                       "remaining_quantity": 0 if a <= day else q} for p, w, i, q, a in POS]).to_csv(f / "Blinkit PO Dump.csv", index=False)
        pd.DataFrame([{"Indent Date": "12-12-2026", "Partner": "BLINK COMMERCE PRIVATE LIMITED -" + w.replace(" -", ""), "Source": p,
                       "External Product ID": i, "Demand Qty.": q, "Reserved Qty.": q, "Delivered Qty.": q, "Sale Status": "Fully Delivered",
                       "Indent Status": "Done", "Inventory Remark": "-", "Exception Reason": "-"} for p, w, i, q, _a in POS] + [WRONG]
                     ).to_excel(f / INDENT, index=False, sheet_name="B2B Fill Rate")
        pd.DataFrame([{"PO No.": "P1", "SKU": "AB-1", "Del Location": "PUN-DRY-MH2-KOREGAON", "PO Date": "12 Dec 2026 05:30 am"}]).to_csv(
            f / "Zepto PO Dump.csv", index=False)
        (f / "Zepto GRN Dump.csv").write_text("a,b\n1,2\n")
    pd.DataFrame([{"po_number": p, "facility_name": w, "item_id": i, "po_issue_date": "2026-12-12 00:00:00.000", "po_qty": q, "grn_qty": q,
                   "grn_value": q * 10.0, "grn_date": a + " 00:00:00.000", "po_status": "Serviced", "item_status": "Item Fully Serviced",
                   "new_po_status": "PO Fully Serviced"} for p, w, i, q, a in POS]).to_csv(
        src / "2026-12-21" / "Blinkit PO Fill Rate Scorecard - 21 Dec 2026.csv", index=False)
    before = {p.relative_to(src): p.read_bytes() for p in src.rglob("*") if p.is_file()}
    answers = st.plant(src, out, STORIES, [("Blinkit", W1.upper(), "Pune"), ("Blinkit", W2, "Pune")])
    assert {p.relative_to(src): p.read_bytes() for p in src.rglob("*") if p.is_file()} == before     # the source is only read
    return src, out, answers


def row(out, day, platform, city, item):
    f = pd.read_csv(out / day / cf.CLIENT_SALES_FILE, dtype=str, keep_default_na=False)
    return f[(f["Platform"] == platform) & (f["City"] == city) & (f["Item ID"] == item)].iloc[0]


@pytest.mark.parametrize("item, keep", [("77", 0.25), ("78", 0.3)])
def test_out_of_stock_cuts_availability_and_units_together(done, item, keep):
    r = row(done[1], "2026-12-22", "Blinkit", "Pune", item)
    assert float(r["Wt. OSA %"]) == pytest.approx(90 * keep, abs=6)
    assert int(r["Offtake (Qty)"]) == pytest.approx(1000 * keep, rel=0.25)
    assert float(r["Offtake (SP)"]) == pytest.approx(int(r["Offtake (Qty)"]) * 90)
    assert float(r["Offtake (MRP)"]) == pytest.approx(int(r["Offtake (Qty)"]) * 100)
    assert (r["DS Listing %"], r["Wt. Discount %"], r["Selling Price"]) == ("80.0", "10.0", "90.0")


def test_nothing_else_moves(done):
    src, out, _ = done
    for day in DAYS:
        for p, c, i in [("Blinkit", "Delhi", "77"), ("Blinkit", "Pune", "79")]:
            assert row(out, day, p, c, i).equals(row(src, day, p, c, i))
        assert (out / day / "Zepto GRN Dump.csv").read_bytes() == (src / day / "Zepto GRN Dump.csv").read_bytes()
    assert row(out, "2026-12-20", "Blinkit", "Pune", "77").equals(row(src, "2026-12-20", "Blinkit", "Pune", "77"))


def test_huft_short_cuts_the_receipts_and_the_dispatch_of_the_same_pos(done):
    _, out, _ = done
    s = pd.read_csv(out / "2026-12-21" / "Blinkit PO Fill Rate Scorecard - 21 Dec 2026.csv", dtype=str).set_index("po_number")
    assert s["grn_qty"].astype(int).to_dict() == {"11050200000000": 25, "11040200000000": 40, "11050300000000": 15, "11050400000000": 80}
    assert s["item_status"]["11050200000000"] == "Item Partially Serviced"
    assert s["item_status"]["11050400000000"] == "Item Fully Serviced"
    i = pd.read_excel(out / "2026-12-22" / INDENT, dtype=str).set_index("Source")
    assert i["Delivered Qty."].astype(int).to_dict() == {"11050200000000": 25, "11040200000000": 40, "11050300000000": 15, "11050400000000": 80, "P1": 5}
    assert i["Indent Status"]["11050200000000"] == "Out of Stock"
    assert "sister location" in i["Inventory Remark"]["11050200000000"]
    assert i["Demand Qty."]["11050200000000"] == "100"
    b = pd.read_csv(out / "2026-12-22" / "Blinkit PO Dump.csv", dtype=str)
    assert list(b["total_grn_quantity"].astype(int)) == [25, 40, 15, 80]
    assert list(b["remaining_quantity"].astype(int)) == [75, 0, 45, 0]


def test_a_po_that_has_not_landed_yet_still_shows_nothing_received(done):
    b = pd.read_csv(done[1] / "2026-12-19" / "Blinkit PO Dump.csv", dtype=str)
    assert list(b["total_grn_quantity"].astype(int)) == [0, 40, 0, 0]


def test_stock_stuck_at_the_warehouse_leaves_the_supply_files_alone(done):
    i = pd.read_excel(done[1] / "2026-12-22" / INDENT, dtype=str).set_index("Source")
    assert (i["Delivered Qty."]["11050400000000"], i["Indent Status"]["11050400000000"]) == ("80", "Done")


def test_an_offer_runs_first_and_then_ends(done):
    _, out, _ = done
    on, off = row(out, "2026-12-19", "Instamart", "Pune", "IM1"), row(out, "2026-12-21", "Instamart", "Pune", "IM1")
    assert (float(on["Wt. Discount %"]), float(on["Selling Price"])) == (20.0, 80.0)
    assert int(on["Offtake (Qty)"]) == pytest.approx(1600, rel=0.1)
    assert float(on["Offtake (SP)"]) == pytest.approx(int(on["Offtake (Qty)"]) * 80)
    assert (off["Wt. Discount %"], off["Offtake (Qty)"]) == ("10.0", "1000")


def test_a_delisted_variant_keeps_its_availability_where_it_is_listed(done):
    r = row(done[1], "2026-12-22", "Zepto", "Pune", "AB-1")
    assert float(r["DS Listing %"]) == pytest.approx(16, abs=3)
    assert r["Wt. OSA %"] == "90.0"
    assert int(r["Offtake (Qty)"]) == pytest.approx(200, rel=0.3)


def test_the_answers_and_the_label_are_written(done):
    _, out, answers = done
    f = pd.read_csv(out / ".answers" / "planted_stories.csv", dtype=str)
    assert list(f["event"]) == ["Short", "Stuck", "Offer", "Delist"] == list(answers["event"])
    assert f["likely_reason"].notna().all()
    assert "test data" in (out / "TEST_DATA.txt").read_text().lower()


def test_the_same_stories_give_the_same_files(done, tmp_path):
    src, out, _ = done
    st.plant(src, tmp_path / "again", STORIES, [("Blinkit", W1, "Pune"), ("Blinkit", W2, "Pune")])
    f = "2026-12-22/" + cf.CLIENT_SALES_FILE
    assert (tmp_path / "again" / f).read_bytes() == (out / f).read_bytes()


def test_it_never_writes_over_the_source_or_an_existing_folder(done, tmp_path):
    src, out, _ = done
    with pytest.raises(ValueError):
        st.plant(src, src, STORIES, [])
    with pytest.raises(ValueError):
        st.plant(src, out, STORIES, [])


def test_a_story_that_matches_nothing_is_an_error(done, tmp_path):
    with pytest.raises(ValueError, match="Ghost"):
        st.plant(done[0], tmp_path / "x", [dict(STORIES[1], name="Ghost", item_id="nope")], [])


def test_every_dispatch_line_names_the_warehouse_of_its_po(done):
    from pipeline.supply_history import short_name
    i = pd.read_excel(done[1] / "2026-12-18" / INDENT, dtype=str).set_index("Source")["Partner"]
    assert short_name(i["P1"]) == short_name("PUN-DRY-MH2-KOREGAON") and "ZEPTO" in i["P1"]
    assert short_name(i["11050300000000"]) == short_name(W2)
