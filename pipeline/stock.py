"""Stock in hand for Blinkit, Zepto and Instamart, from the platforms' inventory files.

Built 27 Dec 2026 (Blinkit supply plan, Nikhil's picks 1b 2a 3a 4a).

- The engine keeps one copy of every stock file per day in data/inbox/stock/<type>/<YYYY-MM-DD>.csv.gz
  (engine/loader.py). Each file is the stock at the end of that day.
- A data folder with no such copies (the real 1 Oct folder, a test folder) has only the snapshot file
  in data_dir. It is taken as the stock on the latest sales day.
- Zepto's file is by city (City, Units). Instamart's is by warehouse (FacilityName, City,
  WarehouseQtyAvailable, OpenPoQuantity). Blinkit sends no stock file yet: we assume one by warehouse,
  like Instamart's (facility_id, facility_name, city, item_id, upc, item_name, sellable_quantity,
  open_po_quantity). Zepto's file has no open PO column, so its open PO units are 0.
- The city is the warehouse map's serving city, as for supply (pipeline/supply.py). Zepto's city gets
  our name fixes.
- One row per date x platform x city: units in stock, stock lines (warehouse x product rows), lines
  with no stock, units on open POs and the number of warehouses.
- Days of cover is worked out by the API from these rows and the units sold (api/metrics.py).
"""
from pathlib import Path

import pandas as pd

from pipeline import supply

STOCK_FILES = {
    "zepto_inventory": ("Zepto", "Zepto Inventory Dump.csv"),
    "instamart_inventory": ("Instamart", "Instamart Inventory Dump.csv"),
    "blinkit_inventory": ("Blinkit", "Blinkit Inventory Dump.csv"),
}
# Zepto stock city names that differ from the sales files' names (Zepto 1 Oct file). They are not in the
# warehouse map's Name fixes tab, because no Zepto PO uses them.
ZEPTO_CITY_FIXES = {"BELGAVI": "Belagavi", "MYSURU": "Mysore", "PUDUCHERRY": "Pondicherry", "ROORKE": "Roorkee",
                    "SAS NAGAR": "Mohali", "TIRUPPUR": "Tirupur", "TUMKURU": "Tumakuru", "VADODRA": "Vadodara"}
STOCK_GRAIN = ["date", "platform", "city"]
STOCK_COLUMNS = STOCK_GRAIN + ["stock_units", "stock_lines", "oos_lines", "open_po_units", "warehouses"]


def stock_files(data_dir):
    """(platform, day or None, path) for every stock file. Day None: the snapshot, no daily copies."""
    data_dir = Path(data_dir)
    out = []
    for rtype, (platform, name) in STOCK_FILES.items():
        daily = sorted((data_dir / "inbox" / "stock" / rtype).glob("*.csv.gz"))
        if daily:
            out += [(platform, p.name[:10], p) for p in daily]
        elif (data_dir / name).exists():
            out.append((platform, None, data_dir / name))
    return out


def _num(series):
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def _zepto(frame, mapping, fixes):
    zf = fixes[fixes["platform"] == "Zepto"]
    fix = {r.upper(): s for r, s in zip(zf["raw"], zf["standard"])}
    allf = {r.upper(): s for r, s in zip(fixes["raw"], fixes["standard"])}

    def city(raw):
        raw = str(raw).strip()
        up = raw.upper()
        return fix.get(up) or allf.get(up) or ZEPTO_CITY_FIXES.get(up) or raw.title() or "Not mapped"
    return pd.DataFrame({
        "city": frame["City"].map(city),
        "warehouse": frame["City"].astype(str).str.strip().str.upper(),
        "units": _num(frame["Units"]),
        "open_po": 0.0,
    })


def _instamart(frame, mapping, fixes):
    return pd.DataFrame({
        "city": [supply._city_for("Instamart", w, c, mapping, fixes)
                 for w, c in zip(frame["FacilityName"], frame["City"])],
        "warehouse": frame["FacilityName"].astype(str).str.strip().str.upper(),
        "units": _num(frame["WarehouseQtyAvailable"]),
        "open_po": _num(frame["OpenPoQuantity"]),
    })


def _blinkit(frame, mapping, fixes):
    cities = frame["city"] if "city" in frame.columns else pd.Series([None] * len(frame))
    return pd.DataFrame({
        "city": [supply._city_for("Blinkit", w, c, mapping, fixes)
                 for w, c in zip(frame["facility_name"], cities)],
        "warehouse": frame["facility_name"].astype(str).str.strip().str.upper(),
        "units": _num(frame["sellable_quantity"]),
        "open_po": _num(frame["open_po_quantity"]),
    })


READERS = {"Zepto": _zepto, "Instamart": _instamart, "Blinkit": _blinkit}


def _summarise(rows, day, platform):
    rows = rows.assign(oos=(rows["units"] <= 0).astype(int))
    out = rows.groupby("city", as_index=False).agg(
        stock_units=("units", "sum"), stock_lines=("units", "size"), oos_lines=("oos", "sum"),
        open_po_units=("open_po", "sum"), warehouses=("warehouse", "nunique"))
    out.insert(0, "platform", platform)
    out.insert(0, "date", day)
    return out


def build_stock_summary(data_dir, latest_sales_day=None):
    """One row per date x platform x city. Snapshot files (no daily copies) go on latest_sales_day."""
    files = stock_files(data_dir)
    if not files:
        return pd.DataFrame(columns=STOCK_COLUMNS)
    mapping, fixes = supply.load_city_map(data_dir)
    parts = []
    for platform, day, path in files:
        day = day or latest_sales_day
        if day is None:
            continue
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        parts.append(_summarise(READERS[platform](frame, mapping, fixes), day, platform))
    if not parts:
        return pd.DataFrame(columns=STOCK_COLUMNS)
    out = pd.concat(parts, ignore_index=True)
    for c in ("stock_units", "stock_lines", "oos_lines", "open_po_units", "warehouses"):
        out[c] = out[c].astype(int)
    return out[STOCK_COLUMNS].sort_values(STOCK_GRAIN).reset_index(drop=True)
