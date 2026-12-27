"""Which report is a file? Decided from its column headers alone.

A report type matches when all its required columns are in the file. When several match,
the one with the most required columns wins (the category offtake share file holds every
sales column and more). A tie between the top two is ambiguous, and the file is set aside.
"""
from dataclasses import dataclass
from typing import Iterable, Literal

from pipeline.load import KEEP_COLUMNS

_SALES = frozenset(KEEP_COLUMNS)

REPORT_TYPES = {
    "sales": _SALES,
    "category_offtake_share": _SALES | {"Product Title", "Grammage", "Brand", "Item ID", "State",
                                        "Est. Category Size"},
    "product_master": frozenset({"Platform", "Product ID", "Brand", "Product Title", "Grammage", "Item ID",
                                 "Own Brand SKU (has Item ID)"}),
    "category_size": frozenset({"Platform", "Date", "City", "Category", "Est. Category Size",
                                "Est. Category Size (SP)"}),
    "city_state_master": frozenset({"City", "State"}),
    "blinkit_po_dump": frozenset({"po_number", "facility_name", "po_state", "item_id", "units_ordered",
                                  "total_grn_quantity", "remaining_quantity", "landing_rate"}),
    "blinkit_scorecard": frozenset({"po_number", "po_type", "po_issue_date", "facility_id", "item_id", "po_qty",
                                    "grn_qty", "grn_date", "new_po_status"}),
    "instamart_po": frozenset({"PoNumber", "FacilityName", "PoCreatedAt", "SkuCode", "OrderedQty", "ReceivedQty",
                               "BalancedQty"}),
    "instamart_grn": frozenset({"GrnNumber", "PurchaseOrderNumber", "SkuCode", "ReceivedQty", "InvoiceDate",
                                "CreatedAtDate"}),
    "instamart_inventory": frozenset({"StorageType", "FacilityName", "SkuCode", "DaysOnHand", "OpenPoQuantity",
                                      "WarehouseQtyAvailable"}),
    "zepto_po": frozenset({"PO No.", "PO Date", "Del Location", "Line No", "SKU Code", "Qty", "Landing Cost"}),
    "zepto_grn": frozenset({"PO Code", "Batch ID", "SKU ID", "GRN Quantity", "GRN Date", "To Store Name"}),
    "zepto_inventory": frozenset({"City", "SKU Name", "SKU Code", "EAN", "Units"}),
    # Blinkit sends no stock file yet. We assume one at warehouse level, like Instamart's (27 Dec 2026).
    "blinkit_inventory": frozenset({"facility_id", "facility_name", "item_id", "sellable_quantity",
                                    "open_po_quantity"}),
    "b2b_indent": frozenset({"Indent Number", "Invoice/Dispatch Date", "Partner", "SKU Code", "Delivered Qty.",
                             "Indent Status"}),
}

# Plain names for the Settings page.
LABELS = {
    "sales": "Sales (offtake)",
    "category_offtake_share": "Daily sales, all platforms",
    "product_master": "Product master",
    "category_size": "Category size",
    "city_state_master": "City and state list",
    "blinkit_po_dump": "Blinkit PO dump",
    "blinkit_scorecard": "Blinkit PO fill rate scorecard",
    "instamart_po": "Instamart PO dump",
    "instamart_grn": "Instamart GRN dump",
    "instamart_inventory": "Instamart inventory",
    "zepto_po": "Zepto PO dump",
    "zepto_grn": "Zepto GRN dump",
    "zepto_inventory": "Zepto inventory",
    "blinkit_inventory": "Blinkit inventory",
    "b2b_indent": "B2B indent fill rate",
}

# What the client sends (Dec 2026 format), in the order the Settings page lists it. The scorecard
# comes once a week; the rest every day.
CLIENT_SET = [
    "category_offtake_share", "blinkit_po_dump", "blinkit_scorecard", "zepto_po", "zepto_grn",
    "zepto_inventory", "instamart_po", "instamart_grn", "instamart_inventory", "b2b_indent",
]
WEEKLY = {"blinkit_scorecard"}

# Reports that arrive day by day: each new file adds to data/inbox/<type>/. The client's one sales
# file (category_offtake_share) is split into sales and category_size there (engine/loader.py).
DATED = {"sales", "category_size", "category_offtake_share"}

# Stock files have no date inside. Each one also keeps a copy per day in data/inbox/stock/<type>/,
# dated from the day folder in its name (2026-10-05/Zepto Inventory Dump.csv), so the dashboard can
# show stock on any day. The newest still replaces the snapshot file as before.
STOCK = {"zepto_inventory", "instamart_inventory", "blinkit_inventory"}

# Snapshot reports: the newest file replaces the one the pipeline reads.
CANONICAL = {
    "product_master": "QC_Product_Master.csv",
    "city_state_master": "QC_City_State_Master.csv",
    "blinkit_po_dump": "Blinkit PO Dump.csv",
    "instamart_po": "Instamart PO Dump.csv",
    "instamart_grn": "Instamart GRN Dump.csv",
    "instamart_inventory": "Instamart Inventory Dump.csv",
    "zepto_po": "Zepto PO Dump.csv",
    "zepto_grn": "Zepto GRN Dump.csv",
    "zepto_inventory": "Zepto Inventory Dump.csv",
    "blinkit_inventory": "Blinkit Inventory Dump.csv",
    "b2b_indent": "B2B Indent Fill Rate - All Platforms.xlsx",
}


@dataclass(frozen=True)
class Recognition:
    status: Literal["ok", "none", "ambiguous"]
    report_type: str | None
    candidates: tuple[str, ...]


def recognise(columns: Iterable[str], types=None) -> Recognition:
    types = REPORT_TYPES if types is None else types
    have = {str(c).strip() for c in columns}
    matches = sorted((name for name, need in types.items() if need <= have), key=lambda n: -len(types[n]))
    if not matches:
        return Recognition("none", None, ())
    if len(matches) > 1 and len(types[matches[0]]) == len(types[matches[1]]):
        top = tuple(n for n in matches if len(types[n]) == len(types[matches[0]]))
        return Recognition("ambiguous", None, top)
    return Recognition("ok", matches[0], tuple(matches))
