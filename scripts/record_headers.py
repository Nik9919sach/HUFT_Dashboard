"""Record the header row of every real report file in data/ into tests/engine/headers.json.

    python -m scripts.record_headers

Only column names are stored, never any rows, so the file can live in Git. Files that are not in
data/ keep what headers.json already holds, so a folder of the client's files (Dec 2026, no old
offtake files) and a folder in the old layout can both be recorded. The tests use it
to check that the Drive engine recognises every real report from its headers alone.
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT = ROOT / "tests" / "engine" / "headers.json"

EXPECTED = {
    "QC_Offtake_Fact_Blinkit_Dog.csv": "sales",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv": "sales",
    "QC_Offtake_Fact_Zepto.csv": "sales",
    "QC_Offtake_Fact_Instamart.csv": "sales",
    "QC Category Offtake & Share - All Platforms.csv": "category_offtake_share",
    "QC_Product_Master.csv": "product_master",
    "QC_Category_Size.csv": "category_size",
    "QC_City_State_Master.csv": "city_state_master",
    "Blinkit PO Dump.csv": "blinkit_po_dump",
    "Blinkit PO Fill Rate Scorecard - 19 Oct 2026.csv": "blinkit_scorecard",
    "Blinkit PO Fill Rate Scorecard - 26 Oct 2026.csv": "blinkit_scorecard",
    "Instamart PO Dump.csv": "instamart_po",
    "Instamart GRN Dump.csv": "instamart_grn",
    "Instamart Inventory Dump.csv": "instamart_inventory",
    "Zepto PO Dump.csv": "zepto_po",
    "Zepto GRN Dump.csv": "zepto_grn",
    "Zepto Inventory Dump.csv": "zepto_inventory",
    "B2B Indent Fill Rate - All Platforms.xlsx": "b2b_indent",
}


def main():
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for name, expected in EXPECTED.items():
        path = DATA_DIR / name
        if not path.exists():
            continue
        if path.suffix == ".xlsx":
            columns = list(pd.read_excel(path, nrows=0).columns)
        else:
            columns = list(pd.read_csv(path, nrows=0).columns)
        out[name] = {"expected": expected, "columns": [str(c) for c in columns]}
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(out)} files)")


if __name__ == "__main__":
    main()
