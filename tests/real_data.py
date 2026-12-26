"""Shared helpers for tests that run on the real 1 Oct files in data/.

These tests are skipped, not failed, on a machine without the data/ folder,
because the raw files are kept out of Git.
"""
import functools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
GOLDEN_FILE = ROOT / "tests" / "golden" / "check_numbers_1oct2026.json"

OFFTAKE_FILES = [
    "QC_Offtake_Fact_Blinkit_Dog.csv",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
    "QC_Offtake_Fact_Zepto.csv",
    "QC_Offtake_Fact_Instamart.csv",
]
PRODUCT_MASTER = "QC_Product_Master.csv"

EXCEL_FILE = DATA_DIR / "HUFT_SKUJurney_Dashboard_Final.xlsx"
SUPPLY_FILES = [
    "Zepto PO Dump.csv", "Zepto GRN Dump.csv", "Instamart PO Dump.csv", "Instamart GRN Dump.csv",
    "B2B Indent Fill Rate - All Platforms.xlsx",
]

CLIENT_SALES_FILE = "QC Category Offtake & Share - All Platforms.csv"
# Old layout: the four offtake files and the product master. Client layout (Dec 2026): one sales file.
OLD_LAYOUT = all((DATA_DIR / name).exists() for name in OFFTAKE_FILES + [PRODUCT_MASTER])
CLIENT_LAYOUT = (DATA_DIR / CLIENT_SALES_FILE).exists()
HAS_DATA = (OLD_LAYOUT or CLIENT_LAYOUT) and EXCEL_FILE.exists()
HAS_SUPPLY_DATA = HAS_DATA and all((DATA_DIR / name).exists() for name in SUPPLY_FILES) \
    and any(DATA_DIR.glob("HUFT_Warehouse_City_Map*.xlsx"))
NO_DATA_REASON = "raw files not found in data/ (they are kept out of Git)"


@functools.lru_cache(maxsize=1)
def huft_offtake():
    from pipeline import load
    return load.load_huft_offtake(DATA_DIR)


@functools.lru_cache(maxsize=1)
def golden():
    """The frozen check numbers. On the old four offtake files (rounded to 2 decimals, no client file
    in data/) the few numbers listed under old_layout replace the client-file numbers."""
    with open(GOLDEN_FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    if OLD_LAYOUT and not CLIENT_LAYOUT:
        for platform, values in data.get("old_layout", {}).get("platforms", {}).items():
            data["platforms"][platform].update(values)
    return data


def rounded(value, places):
    """Round half away from zero, the way Excel shows numbers."""
    if value is None:
        return None
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(1).scaleb(-places)
    result = Decimal(str(value)).quantize(q, rounding=ROUND_HALF_UP)
    return int(result) if places == 0 else float(result)
