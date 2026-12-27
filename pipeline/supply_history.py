"""Reads one supply file at a time into plain lines, for the supply tables in huft.db (RCA plan, step 5).

pipeline/supply.py makes the Supply cards from the newest dumps only. This keeps history instead: the
engine moves a replaced dump to data/archive/, and Blinkit's weekly scorecards stay side by side, so
every PO line ever sent can be read again. api/build_supply.py puts the lines into the database.

Each file has an "as of" day, taken from its own dates. When two files hold the same line, the later
day wins, whatever order the files are read in.

Item IDs are the platform's own product IDs (Item ID in the product master), in lower case.
"""
import re
from pathlib import Path

import pandas as pd

from pipeline.supply import HUFT_VENDOR_PREFIX, INSTAMART_STAGE, ZEPTO_STAGE, _day, _num

# kind: file name. Read in this order: PO lines first, then the files that add to them.
FILES = {
    "blinkit": "Blinkit PO Fill Rate Scorecard*.csv",
    "zepto": "Zepto PO Dump.csv",
    "instamart": "Instamart PO Dump.csv",
    "zepto_grn": "Zepto GRN Dump.csv",
    "instamart_grn": "Instamart GRN Dump.csv",
    "indent": "B2B Indent Fill Rate - All Platforms.xlsx",
}
BLINKIT_STAGE = {"SERVICED": "Received", "EXPIRED": "Expired", "PENDING": "Open"}
LINE = ["platform", "po_number", "warehouse", "item_id", "po_date", "grn_date", "ordered", "received", "status"]
DISPATCH = ["platform", "partner", "item_id", "indent_date", "po_number", "asked", "delivered", "status", "stock_status", "remark"]


def find(data_dir):
    """[(kind, path)], oldest first inside each kind: the archive by its time stamp, then the file in use."""
    data_dir = Path(data_dir)
    return [(kind, p) for kind, name in FILES.items()
            for p in sorted((data_dir / "archive").glob("*__" + name)) + sorted(data_dir.glob(name))]


def find_days(days_dir, every=7):
    """[(kind, path)] from a folder with one folder per day (2026-10-01, ...), oldest first inside each
    kind. Each dump holds two weeks or more, so one a week is enough. Every scorecard is read."""
    days = [p for p in sorted(Path(days_dir).iterdir()) if p.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d", p.name)]
    out = []
    for kind, name in FILES.items():
        have = [p for d in days for p in sorted(d.glob(name))]
        out += [(kind, p) for p in (have if kind == "blinkit" else have[::-1][::every][::-1])]
    return out


def _text(series):
    return series.fillna("").str.strip()


def _whole(series):
    return _num(series).fillna(0).round().astype(int)


def _stage(series, known):
    s = _text(series)
    return s.str.upper().map(known).fillna(s.str.title())


def _one_per_line(lines):
    key = ["platform", "po_number", "warehouse", "item_id"]
    if not lines.duplicated(key).any():      # the usual case, and adding up is most of the reading time
        return lines[LINE]
    return lines.groupby(key, as_index=False, sort=False).agg(
        po_date=("po_date", "first"), grn_date=("grn_date", "max"), ordered=("ordered", "sum"),
        received=("received", "sum"), status=("status", "first"))[LINE]


def _huft(po, vendor):
    return po[_text(po[vendor]).str.upper().str.startswith(HUFT_VENDOR_PREFIX)]


def blinkit(path):
    f = pd.read_csv(path, dtype=str)
    lines = pd.DataFrame({
        "platform": "Blinkit", "po_number": _text(f["po_number"]), "warehouse": _text(f["facility_name"]),
        "item_id": _text(f["item_id"]).str.lower(), "po_date": _day(f["po_issue_date"]), "grn_date": _day(f["grn_date"]),
        "ordered": _whole(f["po_qty"]), "received": _whole(f["grn_qty"]), "status": _stage(f["po_status"], BLINKIT_STAGE)})
    return _one_per_line(lines), _day(f["insert_dt_ist"]).max()


def zepto(path):
    f = _huft(pd.read_csv(path, dtype=str), "Vendor Name")
    lines = pd.DataFrame({
        "platform": "Zepto", "po_number": _text(f["PO No."]), "warehouse": _text(f["Del Location"]),
        "item_id": _text(f["SKU"]).str.lower(), "po_date": _day(f["PO Date"], fmt="%d %b %Y %I:%M %p"), "grn_date": None,
        "ordered": _whole(f["Qty"]), "received": _whole(f["GRN Quantity"]), "status": _stage(f["Status"], ZEPTO_STAGE)})
    return _one_per_line(lines), lines["po_date"].max()


def instamart(path):
    f = _huft(pd.read_csv(path, dtype=str), "VendorName")
    lines = pd.DataFrame({
        "platform": "Instamart", "po_number": _text(f["PoNumber"]), "warehouse": _text(f["FacilityName"]),
        "item_id": _text(f["SkuCode"]).str.lower(), "po_date": _day(f["PoCreatedAt"]), "grn_date": None,
        "ordered": _whole(f["OrderedQty"]), "received": _whole(f["ReceivedQty"]), "status": _stage(f["Status"], INSTAMART_STAGE)})
    return _one_per_line(lines), lines["po_date"].max()


def _grn(platform, path, po, item, day, qty):
    f = pd.read_csv(path, dtype=str)
    rows = pd.DataFrame({"platform": platform, "po_number": _text(f[po]), "item_id": _text(f[item]).str.lower(), "grn_date": _day(f[day]), "received": _whole(f[qty])})
    rows = rows.dropna(subset=["grn_date"])
    return rows.groupby(["platform", "po_number", "item_id"], as_index=False).agg(
        grn_date=("grn_date", "max"), received=("received", "sum")), rows["grn_date"].max()


def zepto_grn(path):
    return _grn("Zepto", path, "PO Code", "SKU ID", "GRN Date", "GRN Quantity")


def instamart_grn(path):
    return _grn("Instamart", path, "PurchaseOrderNumber", "SkuCode", "CreatedAtDate", "ReceivedQty")


def _platform(partner, po):
    """The indent has no platform column that can be trusted. The partner name says it for Blinkit and
    Zepto. Instamart buys through many companies, but its PO numbers all look like CMQPO70463."""
    if "BLINK" in partner.upper():
        return "Blinkit"
    if "ZEPTO" in partner.upper():
        return "Zepto"
    return "Instamart" if re.fullmatch(r"[A-Z0-9]{3}PO\d+", po) else None


def indent(path):
    f = pd.read_excel(path, dtype=str)
    out = pd.DataFrame({
        "partner": _text(f["Partner"]), "item_id": _text(f["External Product ID"]).str.lower(),
        "indent_date": _day(f["Indent Date"], fmt="%d-%m-%Y"), "po_number": _text(f["Source"]),
        "asked": _whole(f["Demand Qty."]), "delivered": _whole(f["Delivered Qty."]),
        "status": _text(f["Sale Status"]), "stock_status": _text(f["Indent Status"])})
    sister, reason = (_text(f[c]).replace("-", "") for c in ("Inventory Remark", "Exception Reason"))
    out["remark"] = sister.where(sister != "", reason)
    out["platform"] = [_platform(p, n) for p, n in zip(out["partner"], out["po_number"])]
    return out[DISPATCH].dropna(subset=["indent_date"]), out["indent_date"].max()


READ = {"blinkit": blinkit, "zepto": zepto, "instamart": instamart, "zepto_grn": zepto_grn,
        "instamart_grn": instamart_grn, "indent": indent}

# Names HUFT writes in a way no rule can turn into the platform's name.
SAME_WAREHOUSE = {"guwahatiguwahati2": "guwahatig2"}


def short_name(name):
    """A warehouse name cut down to what both sides write the same way:
    'BLINK COMMERCE PRIVATE LIMITED -Pune P2 Feeder warehouse' and 'Pune P2 - Feeder Warehouse' give 'punep2'."""
    s = re.sub(r"^.*\blimited\b", "", name.lower())
    s = re.sub(r"[^a-z0-9]", "", re.sub(r"feeder|warehouse|super store", "", s))
    return SAME_WAREHOUSE.get(s, s)


def warehouses(data_dir):
    """[(platform, warehouse, city)] confirmed in the warehouse city map. Nothing is guessed."""
    path = next(iter(sorted(Path(data_dir).glob("HUFT_Warehouse_City_Map*.xlsx"))), None)
    if path is None:
        return []
    m = pd.read_excel(path, sheet_name="Warehouse map", header=2, dtype=str)
    m = m[["Platform", "Warehouse name in file", "Serving city (cleaned)"]].apply(_text)
    m = m[(m != "").all(axis=1)]
    return list(m.drop_duplicates(["Platform", "Warehouse name in file"]).itertuples(index=False, name=None))
