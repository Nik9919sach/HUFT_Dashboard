"""Build the page's summary files from the raw files in data/.

Run from the project root:  python -m pipeline.build
"""
import time
from pathlib import Path

import pandas as pd

from pipeline import geo, load, summaries, supply

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "site" / "summaries"


def main():
    start = time.perf_counter()
    huft = load.load_huft_offtake(DATA_DIR)
    categories = pd.read_csv(DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
    sales = summaries.build_sales_summary(huft, categories)
    path = summaries.write_summary_json(sales, OUT_DIR / "sales.json")
    print(f"HUFT rows: {len(huft):,}. Sales summary rows: {len(sales):,}.")
    print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB)")

    lines = supply.supply_lines(DATA_DIR)
    supply_summary = summaries.build_supply_summary(lines)
    path = summaries.write_summary_json(supply_summary, OUT_DIR / "supply.json", date_column="po_date")
    print(f"PO lines (Zepto, Instamart): {len(lines):,}. Supply summary rows: {len(supply_summary):,}.")
    print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB)")

    cities = set(sales["city"]) | set(supply_summary["city"])
    path = geo.write_geo_json(geo.load_geo(DATA_DIR), cities, OUT_DIR / "geo.json")
    print(f"Wrote {path.relative_to(ROOT)} ({len(cities)} cities with state and region)")
    print(f"Done in {time.perf_counter() - start:.1f} s")


if __name__ == "__main__":
    main()
