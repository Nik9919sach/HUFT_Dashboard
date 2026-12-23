"""Supply flow, PO to GRN, for Zepto and Instamart.

Rules follow HUFT_SKUJurney_Dashboard_Final.xlsx (the SKU flow sheets):
- One line per platform PO and SKU. All PO lines are HUFT's (vendor TISEF in the masked files).
- Units ordered and units received come from the platform PO dump.
- Units dispatched and the HUFT invoice date come from HUFT's B2B indent file,
  matched on PO number and the platform item ID (Zepto). Instamart has no indent rows,
  so its invoice date comes from the Instamart GRN dump.
- GRN date comes from the platform GRN dump.
- A PO is closed when it is Received, Cancelled by platform or Expired.
- GRN fill rate = units received over units ordered, closed POs only.
- Units lost = units ordered minus units received, closed POs only.
- Days dispatch to GRN = GRN date minus invoice date. The average is over every line that
  has both dates, 0 days too, as the Excel's AVERAGEIFS does.

Blinkit supply needs the fill rate scorecards and a different join. It comes later.
"""
from pathlib import Path

import pandas as pd

ZEPTO_STAGE = {
    "COMPLETED": "Received",
    "GRN_DONE": "Received",
    "CANCELLED": "Cancelled by platform",
    "PENDING_ACKNOWLEDGEMENT": "New PO, not yet accepted",
    "PENDING_GRN": "Dispatched, waiting for GRN",
}
INSTAMART_STAGE = {
    "COMPLETED": "Received",
    "CONFIRMED": "Open",
    "EXPIRED": "Expired",
}
CLOSED_STAGES = {"Received", "Cancelled by platform", "Expired"}
HUFT_VENDOR_PREFIX = "TISEF"

LINE_COLUMNS = [
    "platform", "po_number", "po_date", "warehouse", "city", "sku",
    "stage", "closed", "ordered", "dispatched", "received",
    "invoice_date", "grn_date", "days_to_grn", "lost",
]


def _num(series):
    return pd.to_numeric(series, errors="coerce")


def _day(series, fmt=None, dayfirst=False):
    """Parse to a calendar date (no time), as text YYYY-MM-DD."""
    parsed = pd.to_datetime(series, format=fmt, dayfirst=dayfirst, errors="coerce", utc=True)
    return parsed.dt.strftime("%Y-%m-%d")


def load_city_map(data_dir):
    """(platform, warehouse name) -> serving city, from HUFT_Warehouse_City_Map."""
    data_dir = Path(data_dir)
    path = next(data_dir.glob("HUFT_Warehouse_City_Map*.xlsx"))
    wm = pd.read_excel(path, sheet_name="Warehouse map", header=2, dtype=str)
    wm = wm.dropna(subset=["Platform", "Warehouse name in file"])
    mapping = {
        (p.strip(), w.strip().upper()): c.strip()
        for p, w, c in zip(wm["Platform"], wm["Warehouse name in file"], wm["Serving city (cleaned)"])
        if isinstance(c, str) and c.strip()
    }
    fixes = pd.read_excel(path, sheet_name="Name fixes", header=2, dtype=str).iloc[:, :3]
    fixes.columns = ["platform", "raw", "standard"]
    fixes = fixes.dropna()
    return mapping, fixes


def _city_for(platform, warehouse, raw_city, mapping, fixes):
    key = (platform, str(warehouse).strip().upper())
    if key in mapping:
        return mapping[key]
    pf = fixes[fixes["platform"] == platform]
    if platform == "Instamart" and isinstance(raw_city, str):
        hit = pf[pf["raw"].str.upper() == raw_city.strip().upper()]
        return hit["standard"].iloc[0] if len(hit) else raw_city.strip().title()
    if platform == "Zepto" and isinstance(warehouse, str):
        code = warehouse.strip()[:3].upper()
        hit = pf[pf["raw"].str.upper() == f"HUB CODE {code}"]
        if len(hit):
            return hit["standard"].iloc[0]
        # Last part of the warehouse name, e.g. KTPL-PAT-DRY-MH-RAJPURA_3 -> Rajpura
        tail = warehouse.strip().split("-")[-1].split("_")[0]
        if tail.isalpha() and len(tail) > 3:
            return tail.title()
    return "Not mapped"


_INDENT_MEMO = {}


def _indent(data_dir):
    """The indent file grouped by PO and SKU. Reading the Excel takes seconds and both platforms need
    it, so the result is kept while the file's size and time stay the same."""
    path = Path(data_dir) / "B2B Indent Fill Rate - All Platforms.xlsx"
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _INDENT_MEMO:
        _INDENT_MEMO.clear()
        _INDENT_MEMO[key] = _read_indent(path)
    return _INDENT_MEMO[key].copy()


def _read_indent(path):
    ind = pd.read_excel(path, dtype=str)
    ind = ind.rename(columns={
        "Source": "po_number",
        "External Product ID": "sku",
        "Invoice/Dispatch Date": "invoice_date",
        "Delivered Qty.": "dispatched",
    })
    ind["sku"] = ind["sku"].str.strip().str.lower()
    ind["dispatched"] = _num(ind["dispatched"]).fillna(0.0)
    ind["invoice_date"] = _day(ind["invoice_date"].where(ind["invoice_date"] != "-"), fmt="%d-%m-%Y")
    return (
        ind.groupby(["po_number", "sku"], as_index=False)
        .agg(dispatched=("dispatched", "sum"), invoice_date=("invoice_date", "max"))
    )


def zepto_lines(data_dir, mapping, fixes):
    d = Path(data_dir)
    po = pd.read_csv(d / "Zepto PO Dump.csv", dtype=str)
    po = po[po["Vendor Name"].str.upper().str.startswith(HUFT_VENDOR_PREFIX)]
    lines = pd.DataFrame({
        "platform": "Zepto",
        "po_number": po["PO No."].str.strip(),
        "po_date": _day(po["PO Date"], fmt="%d %b %Y %I:%M %p"),
        "warehouse": po["Del Location"].str.strip(),
        "sku": po["SKU"].str.strip().str.lower(),
        "status": po["Status"].str.strip().str.upper(),
        "ordered": _num(po["Qty"]).fillna(0.0),
        "received": _num(po["GRN Quantity"]).fillna(0.0),
    })
    lines = (
        lines.groupby(["platform", "po_number", "sku"], as_index=False)
        .agg(po_date=("po_date", "first"), warehouse=("warehouse", "first"), status=("status", "first"),
             ordered=("ordered", "sum"), received=("received", "sum"))
    )
    lines["stage"] = lines["status"].map(ZEPTO_STAGE).fillna(lines["status"].str.title())

    grn = pd.read_csv(d / "Zepto GRN Dump.csv", dtype=str)
    grn = pd.DataFrame({
        "po_number": grn["PO Code"].str.strip(),
        "sku": grn["SKU ID"].str.strip().str.lower(),
        "grn_date": _day(grn["GRN Date"]),
    }).groupby(["po_number", "sku"], as_index=False)["grn_date"].max()

    lines = lines.merge(_indent(d), on=["po_number", "sku"], how="left")
    lines = lines.merge(grn, on=["po_number", "sku"], how="left")
    lines["city"] = [
        _city_for("Zepto", w, None, mapping, fixes) for w in lines["warehouse"]
    ]
    return lines


def instamart_lines(data_dir, mapping, fixes):
    d = Path(data_dir)
    po = pd.read_csv(d / "Instamart PO Dump.csv", dtype=str)
    po = po[po["VendorName"].str.upper().str.startswith(HUFT_VENDOR_PREFIX)]
    lines = pd.DataFrame({
        "platform": "Instamart",
        "po_number": po["PoNumber"].str.strip(),
        "po_date": _day(po["PoCreatedAt"]),
        "warehouse": po["FacilityName"].str.strip(),
        "raw_city": po["City"],
        "sku": po["SkuCode"].str.strip().str.lower(),
        "status": po["Status"].str.strip().str.upper(),
        "ordered": _num(po["OrderedQty"]).fillna(0.0),
        "received": _num(po["ReceivedQty"]).fillna(0.0),
    })
    lines = (
        lines.groupby(["platform", "po_number", "sku"], as_index=False)
        .agg(po_date=("po_date", "first"), warehouse=("warehouse", "first"), raw_city=("raw_city", "first"),
             status=("status", "first"), ordered=("ordered", "sum"), received=("received", "sum"))
    )
    lines["stage"] = lines["status"].map(INSTAMART_STAGE).fillna(lines["status"].str.title())

    grn = pd.read_csv(d / "Instamart GRN Dump.csv", dtype=str)
    grn = pd.DataFrame({
        "po_number": grn["PurchaseOrderNumber"].str.strip(),
        "sku": grn["SkuCode"].str.strip().str.lower(),
        "grn_date": _day(grn["CreatedAtDate"]),
        "invoice_date": _day(grn["InvoiceDate"]),
    }).groupby(["po_number", "sku"], as_index=False).agg(grn_date=("grn_date", "max"), invoice_date=("invoice_date", "max"))

    lines = lines.merge(grn, on=["po_number", "sku"], how="left")
    indent = _indent(d).rename(columns={"invoice_date": "indent_invoice_date"})
    lines = lines.merge(indent, on=["po_number", "sku"], how="left")
    # HUFT's own invoice date when the indent has it, else the invoice date on the GRN.
    lines["invoice_date"] = lines["indent_invoice_date"].fillna(lines["invoice_date"])
    lines = lines.drop(columns=["indent_invoice_date"])
    lines["city"] = [
        _city_for("Instamart", w, c, mapping, fixes) for w, c in zip(lines["warehouse"], lines["raw_city"])
    ]
    return lines.drop(columns=["raw_city"])


def supply_lines(data_dir):
    """All Zepto and Instamart PO lines with stage, units, dates and days to GRN."""
    mapping, fixes = load_city_map(data_dir)
    lines = pd.concat([zepto_lines(data_dir, mapping, fixes), instamart_lines(data_dir, mapping, fixes)],
                      ignore_index=True)
    lines["closed"] = lines["stage"].isin(CLOSED_STAGES)
    inv = pd.to_datetime(lines["invoice_date"], errors="coerce")
    grn = pd.to_datetime(lines["grn_date"], errors="coerce")
    lines["days_to_grn"] = (grn - inv).dt.days
    lines["lost"] = (lines["ordered"] - lines["received"]).where(lines["closed"])
    return lines[LINE_COLUMNS].reset_index(drop=True)


def supply_metrics(lines):
    """Supply numbers for a set of PO lines. Ratios from totals."""
    closed = lines[lines["closed"]]
    days = lines["days_to_grn"]
    positive = int(days.notna().sum())
    closed_ordered = float(closed["ordered"].sum())
    return {
        "pos_raised": int(lines["po_number"].nunique()),
        "po_lines": int(len(lines)),
        "units_ordered": float(lines["ordered"].sum()),
        "units_dispatched": float(lines["dispatched"].fillna(0.0).sum()),
        "units_received": float(lines["received"].sum()),
        "grn_fill_rate_pct": (100.0 * float(closed["received"].sum()) / closed_ordered) if closed_ordered else None,
        "units_lost": float(closed["lost"].sum()),
        "avg_days_dispatch_to_grn": (float(days.fillna(0).sum()) / positive) if positive else None,
    }
