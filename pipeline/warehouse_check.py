"""Warehouses in the client's supply files that are not in our HUFT_Warehouse_City_Map.

The supply numbers put each PO line in a city through the warehouse map (pipeline/supply.py).
The client can start shipping to a new warehouse at any time. Such a warehouse is not in the map, so
the dashboard falls back to a guess from the name (Zepto hub code or the last part of the name,
Instamart's own City column with our name fixes) or shows it as "Not mapped". Nothing breaks, so it
is easy to miss. This check lists every such warehouse, with the city the dashboard uses for it now,
so we can add it to the map.

It runs in every rebuild (pipeline/build.py writes warehouse_check.json next to the page files, and
Settings shows it in the Files tab), and on its own:

    python -m scripts.check_warehouses --data-dir D:/HUFT_data
"""
import json
from pathlib import Path

import pandas as pd

from pipeline import supply

# (platform, file name or pattern, warehouse column, the platform's own city column or None, used by)
SOURCES = [
    ("Blinkit", "Blinkit PO Dump.csv", "facility_name", None, "supply numbers"),
    ("Blinkit", "Blinkit PO Fill Rate Scorecard*.csv", "facility_name", "city", "supply numbers"),
    ("Zepto", "Zepto PO Dump.csv", "Del Location", None, "supply numbers"),
    ("Zepto", "Zepto GRN Dump.csv", "To Store Name", None, "supply numbers"),
    ("Instamart", "Instamart PO Dump.csv", "FacilityName", "City", "supply numbers"),
    ("Instamart", "Instamart GRN Dump.csv", "FacilityName", None, "supply numbers"),
    ("Instamart", "Instamart Inventory Dump.csv", "FacilityName", "City", "stock numbers"),
    ("Blinkit", "Blinkit Inventory Dump.csv", "facility_name", "city", "stock numbers"),
]
COLUMNS = ["platform", "warehouse", "city_used", "guessed", "files", "lines", "used_by"]
OUT_FILE = "warehouse_check.json"


def _paths(data_dir, pattern):
    return sorted(Path(data_dir).glob(pattern)) if "*" in pattern else [Path(data_dir) / pattern]


def unmapped_warehouses(data_dir):
    """One row per platform and warehouse that the map does not know.
    city_used: the city the dashboard gives it now ("Not mapped" when it has none).
    guessed: True when that city is a guess from the name, not from the map."""
    mapping, fixes = supply.load_city_map(data_dir)
    found = {}
    for platform, pattern, column, city_column, used_by in SOURCES:
        for path in _paths(data_dir, pattern):
            if not path.exists():
                continue
            cols = [column] + ([city_column] if city_column else [])
            try:
                frame = pd.read_csv(path, dtype=str, usecols=cols, keep_default_na=False)
            except ValueError:          # a column is missing: the file's own check reports that
                continue
            frame[column] = frame[column].str.strip()
            frame = frame[frame[column] != ""]
            for warehouse, rows in frame.groupby(column):
                if (platform, warehouse.upper()) in mapping:
                    continue
                key = (platform, warehouse.upper())
                raw_city = rows[city_column].iloc[0] if city_column else None
                item = found.setdefault(key, {"platform": platform, "warehouse": warehouse, "raw_city": raw_city,
                                              "files": [], "lines": 0, "used_by": set()})
                item["files"].append(path.name)
                item["lines"] += len(rows)
                item["used_by"].add(used_by)
                if item["raw_city"] in (None, "") and raw_city:
                    item["raw_city"] = raw_city
    rows = []
    for item in found.values():
        city = supply._city_for(item["platform"], item["warehouse"], item["raw_city"], mapping, fixes)
        rows.append({
            "platform": item["platform"], "warehouse": item["warehouse"], "city_used": city,
            "guessed": city != "Not mapped", "files": sorted(set(item["files"])), "lines": item["lines"],
            "used_by": ", ".join(sorted(item["used_by"])),
        })
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out.sort_values(["platform", "warehouse"]).reset_index(drop=True)


def write_check(data_dir, out_dir):
    """warehouse_check.json in out_dir, for the Settings page. Returns the rows."""
    rows = unmapped_warehouses(data_dir)
    from pipeline.summaries import write_atomic
    write_atomic(Path(out_dir) / OUT_FILE, json.dumps({"warehouses": rows.to_dict("records")}, separators=(",", ":")))
    return rows


def read_check(out_dir):
    """What the last rebuild found, or None when no rebuild has written it yet."""
    path = Path(out_dir) / OUT_FILE
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("warehouses", [])
    except (OSError, ValueError):
        return None
