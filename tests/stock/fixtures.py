"""Tiny supply and stock files, written into a temporary folder, for the Blinkit and stock tests.
Every number here is small enough to work out by hand in the tests."""
from pathlib import Path

import pandas as pd


def write_city_map(folder):
    """HUFT_Warehouse_City_Map.xlsx in the layout pipeline/supply.py reads (two lines above each header)."""
    wm = pd.DataFrame([
        ["Blinkit", "Farukhnagar F3 - Feeder Warehouse", "Gurgaon", "Gurugram"],
        ["Instamart", "PUN IM1", "PUNE", "Pune"],
    ], columns=["Platform", "Warehouse name in file", "City given by platform", "Serving city (cleaned)"])
    fixes = pd.DataFrame([["Blinkit", "Gurgaon", "Gurugram", ""], ["Zepto", "Hub code PUN", "Pune", ""]],
                         columns=["Platform", "Name in the platform file", "Standard name used", "Why"])
    path = Path(folder) / "HUFT_Warehouse_City_Map.xlsx"
    with pd.ExcelWriter(path) as xw:
        wm.to_excel(xw, sheet_name="Warehouse map", startrow=2, index=False)
        fixes.to_excel(xw, sheet_name="Name fixes", startrow=2, index=False)
    return path


PO_COLS = ["po_number", "facility_name", "manufacturer_name", "vendor_name", "order_date", "po_state",
           "item_id", "name", "upc", "units_ordered", "total_grn_quantity", "remaining_quantity", "landing_rate"]


def blinkit_po(folder, rows):
    df = pd.DataFrame(rows, columns=["po_number", "facility_name", "order_date", "po_state", "item_id",
                                     "units_ordered", "total_grn_quantity"])
    df["manufacturer_name"] = df["vendor_name"] = "Tisef Private Limited"
    df["name"], df["upc"], df["landing_rate"] = "Item", "890", "100"
    df["remaining_quantity"] = df["units_ordered"].astype(int) - df["total_grn_quantity"].astype(int)
    df[PO_COLS].to_csv(Path(folder) / "Blinkit PO Dump.csv", index=False)


def blinkit_scorecard(folder, name, rows):
    cols = ["po_number", "po_type", "po_issue_date", "facility_id", "facility_name", "city", "item_id",
            "po_qty", "grn_qty", "grn_date", "new_po_status"]
    df = pd.DataFrame(rows, columns=["po_number", "facility_name", "city", "item_id", "grn_date"])
    df["po_type"], df["po_issue_date"], df["facility_id"] = "Parent_PO", "2026-10-01 00:00:00.000", "1"
    df["po_qty"], df["grn_qty"], df["new_po_status"] = "1", "1", "PO Fully Serviced"
    df[cols].to_csv(Path(folder) / name, index=False)


def indent(folder, rows):
    """rows: (po_number, sku, invoice date dd-mm-yyyy, delivered)"""
    df = pd.DataFrame(rows, columns=["Source", "External Product ID", "Invoice/Dispatch Date", "Delivered Qty."])
    df.to_excel(Path(folder) / "B2B Indent Fill Rate - All Platforms.xlsx", index=False)
