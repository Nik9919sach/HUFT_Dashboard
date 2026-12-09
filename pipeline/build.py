"""Build the page's summary files from the raw files in data/.

Run from the project root:  python -m pipeline.build

Files written to site/summaries/ (plan: docs/product-filter-plan.md):
  sales.json     one row per date x platform x city x variant, rows that sold
  products.json  the variant list: platform, brand, category, variant name, pack size
  listing.json   dark store listing sums and counts per date x platform x city x brand x category
  sizes.json     category size (SP) per date x platform x city x category, where HUFT sold
  supply.json    one row per PO date x platform x warehouse city
  geo.json       state and region of every city
"""
import time
from pathlib import Path

import pandas as pd

from pipeline import geo, load, products, summaries, supply

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "site" / "summaries"


def _report(path, rows, label):
    print(f"Wrote {path.relative_to(ROOT)}: {rows:,} {label} ({path.stat().st_size / 1024:.0f} KB)")


def main():
    start = time.perf_counter()
    huft = load.load_huft_offtake(DATA_DIR)
    master = load.load_huft_master(DATA_DIR)
    categories = pd.read_csv(DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
    print(f"HUFT rows: {len(huft):,}")

    product_list = products.build_products(huft, master)
    _report(summaries.write_products_json(product_list, OUT_DIR / "products.json"), len(product_list), "variants")

    sales = summaries.build_product_sales_summary(huft, product_list)
    _report(summaries.write_summary_json(sales, OUT_DIR / "sales.json", coded=["date", "platform", "city"]), len(sales), "rows")

    listing = summaries.build_listing_summary(huft, master)
    _report(summaries.write_summary_json(listing, OUT_DIR / "listing.json", coded=["date", "platform", "city", "brand", "category"]),
            len(listing), "rows")

    sizes = summaries.build_category_size_summary(huft, categories)
    _report(summaries.write_summary_json(sizes, OUT_DIR / "sizes.json", coded=["date", "platform", "city", "category"]),
            len(sizes), "rows")

    lines = supply.supply_lines(DATA_DIR)
    supply_summary = summaries.build_supply_summary(lines)
    path = summaries.write_summary_json(supply_summary, OUT_DIR / "supply.json", date_column="po_date")
    print(f"PO lines (Zepto, Instamart): {len(lines):,}")
    _report(path, len(supply_summary), "rows")

    cities = set(sales["city"]) | set(listing["city"]) | set(supply_summary["city"])
    path = geo.write_geo_json(geo.load_geo(DATA_DIR), cities, OUT_DIR / "geo.json")
    print(f"Wrote {path.relative_to(ROOT)} ({len(cities)} cities with state and region)")
    print(f"Done in {time.perf_counter() - start:.1f} s")


if __name__ == "__main__":
    main()
