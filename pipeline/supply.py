"""Supply flow, PO to GRN, for Blinkit, Zepto and Instamart.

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

Blinkit (27 Dec 2026, Nikhil's picks 1b 2a 3a 4a):
- Units ordered, units received (total_grn_quantity) and the PO state come from the Blinkit PO dump.
- Units dispatched and HUFT's invoice date come from the B2B indent file, on PO number and item ID.
- The GRN date comes from the weekly fill rate scorecards. The PO dump has none, and a line that is on
  no scorecard has no GRN date, so it stays out of the days to GRN average (pick 2a).
- A Blinkit line is closed when it is Fulfilled or Expired (the forecast plan's rule).
- The city comes from the warehouse map, else the scorecard's city with our name fixes, else the
  first word of the warehouse name.
- A PO number that sits at two warehouses is left out, as the warehouse map's Logic tab does, so its
  units are not counted twice.
- The generated PO dumps write the PO number the way Excel shows a long number (1.00600E+13). The
  scorecards and the indent have it in full, so the number is turned back into full digits.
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
BLINKIT_STAGE = {
    "FULFILLED": "Received",
    "EXPIRED": "Expired",
    "CANCELLED": "Cancelled by platform",
    "SCHEDULED": "Delivery booked",
    "PARTIALLY SCHEDULED": "Delivery partly booked",
    "UNSCHEDULED": "New PO, no delivery booked",
}
CLOSED_STAGES = {"Received", "Cancelled by platform", "Expired"}
BLINKIT_PO_FILE = "Blinkit PO Dump.csv"
BLINKIT_SCORECARDS = "Blinkit PO Fill Rate Scorecard*.csv"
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
    if platform == "Blinkit":
        if isinstance(raw_city, str) and raw_city.strip():
            hit = fixes[fixes["raw"].str.upper() == raw_city.strip().upper()]
            return hit["standard"].iloc[0] if len(hit) else raw_city.strip().title()
        if isinstance(warehouse, str) and warehouse.strip():
            first = warehouse.strip().split(" ")[0]
            if first.isalpha() and len(first) > 2:
                return first.title()
        return "Not mapped"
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


def full_po_number(series):
    """1.00600E+13 (how Excel shows a long number) back to 10060000000000. Full numbers stay as they are."""
    text = series.astype(str).str.strip()
    sci = text.str.contains(r"^[0-9.]+[eE][+]?[0-9]+$", regex=True)
    if sci.any():
        text = text.where(~sci, text[sci].map(lambda v: str(int(round(float(v))))))
    return text


def _scorecards(data_dir):
    """GRN date and city by PO line, from every weekly scorecard in data_dir."""
    paths = sorted(Path(data_dir).glob(BLINKIT_SCORECARDS))
    if not paths:
        return (pd.DataFrame(columns=["po_number", "sku", "grn_date"]), {})
    cards = pd.concat([pd.read_csv(p, dtype=str, usecols=["po_number", "item_id", "facility_name", "city", "grn_date"])
                       for p in paths], ignore_index=True)
    cards["po_number"] = full_po_number(cards["po_number"])
    cards["sku"] = cards["item_id"].str.strip().str.lower()
    cards["grn_date"] = _day(cards["grn_date"].where(cards["grn_date"].fillna("").str.strip() != ""))
    grn = cards.groupby(["po_number", "sku"], as_index=False)["grn_date"].max()
    cities = (cards.dropna(subset=["facility_name", "city"])
              .assign(f=lambda d: d["facility_name"].str.strip().str.upper())
              .groupby("f")["city"].agg(lambda c: c.mode().iloc[0]).to_dict())
    return grn, cities


def blinkit_lines(data_dir, mapping, fixes):
    d = Path(data_dir)
    po = pd.read_csv(d / BLINKIT_PO_FILE, dtype=str)
    po = po[po["vendor_name"].str.upper().str.startswith(HUFT_VENDOR_PREFIX)
            | po["manufacturer_name"].str.upper().str.startswith(HUFT_VENDOR_PREFIX)]
    lines = pd.DataFrame({
        "platform": "Blinkit",
        "po_number": full_po_number(po["po_number"]),
        "po_date": _day(po["order_date"].str.replace(" UTC", "", regex=False)),
        "warehouse": po["facility_name"].str.strip(),
        "sku": po["item_id"].str.strip().str.lower(),
        "status": po["po_state"].str.strip().str.upper(),
        "ordered": _num(po["units_ordered"]).fillna(0.0),
        "received": _num(po["total_grn_quantity"]).fillna(0.0),
    })
    # A PO number at two warehouses is left out (warehouse map, Logic tab), so nothing counts twice.
    two = lines.groupby("po_number")["warehouse"].transform("nunique") > 1
    lines = lines[~two]
    lines = (
        lines.groupby(["platform", "po_number", "sku"], as_index=False)
        .agg(po_date=("po_date", "first"), warehouse=("warehouse", "first"), status=("status", "first"),
             ordered=("ordered", "sum"), received=("received", "sum"))
    )
    lines["stage"] = lines["status"].map(BLINKIT_STAGE).fillna(lines["status"].str.title())
    grn, card_city = _scorecards(d)
    lines = lines.merge(_indent(d), on=["po_number", "sku"], how="left")
    lines = lines.merge(grn, on=["po_number", "sku"], how="left")
    lines["city"] = [_city_for("Blinkit", w, card_city.get(str(w).strip().upper()), mapping, fixes)
                     for w in lines["warehouse"]]
    return lines


def supply_lines(data_dir):
    """All Blinkit, Zepto and Instamart PO lines with stage, units, dates and days to GRN.
    Blinkit is left out when its PO dump is not in data_dir (older test folders)."""
    mapping, fixes = load_city_map(data_dir)
    parts = []
    if (Path(data_dir) / BLINKIT_PO_FILE).exists():
        parts.append(blinkit_lines(data_dir, mapping, fixes))
    parts += [zepto_lines(data_dir, mapping, fixes), instamart_lines(data_dir, mapping, fixes)]
    lines = pd.concat(parts, ignore_index=True)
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
