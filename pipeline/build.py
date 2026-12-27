"""Build the page's summary files from the raw files in data/.

Run from the project root:  python -m pipeline.build

Files written to site/summaries/ (plan: docs/product-filter-plan.md):
  sales.json     one row per date x platform x city x variant, rows that sold
  products.json  the variant list: platform, brand, category, variant name, pack size
  listed.json    the cities where a variant is listed but sold nothing, with its listing
  listing.json   dark store listing sums and counts per date x platform x city x brand x category
  sizes.json     category size (SP) per date x platform x city x category, where HUFT sold
  supply.json    one row per PO date x platform x warehouse city
  stock.json     one row per stock day x platform x warehouse city
  geo.json       state and region of every city
  latest/        sales, listing and sizes cut to the latest sales day (Home's first screen)
"""
import time
from pathlib import Path

from pipeline import geo, load, products, stock, summaries, supply, warehouse_check

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "site" / "summaries"


def _report(path, rows, label):
    print(f"Wrote {path.name}: {rows:,} {label} ({path.stat().st_size / 1024:.0f} KB)")


def build(data_dir, out_dir, cache=False):
    """Read the raw files in data_dir (and data_dir/inbox/) and write the summary files to out_dir.
    cache=True (the engine): keep the stacked sales table between builds, so a build after a new day
    reads only that day's files (pipeline/load.py load_all_offtake)."""
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    start = time.perf_counter()
    huft = load.load_huft_offtake(data_dir, cache=cache)
    master = load.load_huft_master(data_dir)
    categories = load.load_category_size(data_dir)
    print(f"HUFT rows: {len(huft):,}")

    product_list = products.build_products(huft, master)
    _report(summaries.write_products_json(product_list, out_dir / "products.json"), len(product_list), "variants")

    sales = summaries.build_product_sales_summary(huft, product_list)
    _report(summaries.write_summary_json(sales, out_dir / "sales.json", coded=summaries.SALES_CODED), len(sales), "rows")

    listed = summaries.build_listed_summary(huft, product_list)
    _report(summaries.write_summary_json(listed, out_dir / "listed.json", coded=summaries.SALES_CODED),
            len(listed), "rows (listed cities where nothing sold)")

    listing = summaries.build_listing_summary(huft, master, categories)
    _report(summaries.write_summary_json(listing, out_dir / "listing.json", coded=summaries.LISTING_CODED),
            len(listing), "rows")

    sizes = summaries.build_category_size_summary(huft, categories)
    _report(summaries.write_summary_json(sizes, out_dir / "sizes.json", coded=summaries.SIZES_CODED),
            len(sizes), "rows")

    latest_dir = summaries.write_latest_files(out_dir, sales, listing, sizes)
    kb = sum(f.stat().st_size for f in latest_dir.glob("*.json")) / 1024
    print(f"Wrote latest/ (the latest sales day, for Home's first screen): {kb:.0f} KB")

    lines = supply.supply_lines(data_dir)
    supply_summary = summaries.build_supply_summary(lines)
    path = summaries.write_summary_json(supply_summary, out_dir / "supply.json", date_column="po_date")
    print(f"PO lines (Blinkit, Zepto, Instamart): {len(lines):,}")
    _report(path, len(supply_summary), "rows")

    latest_day = str(sales["date"].max())[:10] if len(sales) else None
    stock_summary = stock.build_stock_summary(data_dir, latest_day)
    path = summaries.write_summary_json(stock_summary, out_dir / "stock.json")
    _report(path, len(stock_summary), "rows (stock by day, platform and city)")

    cities = set(sales["city"]) | set(listing["city"]) | set(supply_summary["city"]) | set(stock_summary["city"])
    path = geo.write_geo_json(geo.load_geo(data_dir), cities, out_dir / "geo.json")
    print(f"Wrote {path.name} ({len(cities)} cities with state and region)")
    try:   # a check only: it must never stop the rebuild
        missing = warehouse_check.write_check(data_dir, out_dir)
        print(f"Warehouses not in the city map: {len(missing)}")
    except Exception as exc:
        print(f"Warehouse check skipped: {exc}")
    print(f"Done in {time.perf_counter() - start:.1f} s")


def main():
    build(DATA_DIR, OUT_DIR)


if __name__ == "__main__":
    main()
