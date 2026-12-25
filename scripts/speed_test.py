"""Speed test for page 1.

1. Times each pipeline step on the real data in data/ (median of 3 runs).
2. Stress test: makes copies of the real day with shifted dates to see how the
   pipeline and the page files grow with 7, 30, 90 and 365 days of data.
   The copies are written to site/summaries/stress/ (ignored by Git) so
   site/speed.html can time the page maths on them in the browser.

Run from the project root:  python -m scripts.speed_test
"""
import json
import statistics
import time
import tracemalloc
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from pipeline import load, products, summaries, supply

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
STRESS_DIR = ROOT / "site" / "summaries" / "stress"
RUNS = 3


def timed(fn, *args):
    start = time.perf_counter()
    out = fn(*args)
    return out, time.perf_counter() - start


def median_time(fn, *args):
    times, out = [], None
    for _ in range(RUNS):
        out, t = timed(fn, *args)
        times.append(t)
    return out, statistics.median(times)


def shifted(df, column, days):
    """Copies of df, one per day, with the date column moved forward."""
    base = pd.to_datetime(df[column].iloc[0])
    parts = []
    for k in range(days):
        part = df.copy()
        part[column] = (base + timedelta(days=k)).strftime("%Y-%m-%d")
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def main():
    report = {"real_day": {}, "stress": []}

    # ---------- 1. real data ----------
    _, t_stack = median_time(load.load_all_offtake, DATA_DIR)
    huft, t_huft = median_time(load.load_huft_offtake, DATA_DIR)
    categories = load.load_category_size(DATA_DIR)   # the old file, or the client's one sales file
    sales, t_sales = median_time(summaries.build_sales_summary, huft, categories)
    # Product filter files (docs/product-filter-plan.md)
    master = load.load_huft_master(DATA_DIR)
    prods, t_prods = median_time(products.build_products, huft, master)
    _, t_psales = median_time(summaries.build_product_sales_summary, huft, prods)
    _, t_listing = median_time(summaries.build_listing_summary, huft, master)
    _, t_sizes = median_time(summaries.build_category_size_summary, huft, categories)
    lines, t_lines = median_time(supply.supply_lines, DATA_DIR)
    sup, t_sup = median_time(summaries.build_supply_summary, lines)
    tmp = STRESS_DIR / "_real_sales.json"
    _, t_write = median_time(summaries.write_summary_json, sales, tmp)
    report["real_day"] = {
        "raw_offtake_rows": 534113,
        "huft_rows": len(huft),
        "read_and_stack_s": round(t_stack, 2),
        "read_stack_and_huft_filter_s": round(t_huft, 2),
        "sales_summary_s": round(t_sales, 3),
        "supply_lines_s": round(t_lines, 2),
        "supply_summary_s": round(t_sup, 3),
        "write_json_s": round(t_write, 3),
        "product_list_s": round(t_prods, 3),
        "product_sales_summary_s": round(t_psales, 3),
        "listing_summary_s": round(t_listing, 3),
        "category_size_summary_s": round(t_sizes, 3),
        "full_build_s": round(t_huft + t_sales + t_lines + t_sup + 2 * t_write, 2),
        "sales_json_kb": round((ROOT / "site/summaries/sales.json").stat().st_size / 1024, 1),
        "listing_json_kb": round((ROOT / "site/summaries/listing.json").stat().st_size / 1024, 1),
        "sizes_json_kb": round((ROOT / "site/summaries/sizes.json").stat().st_size / 1024, 1),
        "products_json_kb": round((ROOT / "site/summaries/products.json").stat().st_size / 1024, 1),
        "supply_json_kb": round((ROOT / "site/summaries/supply.json").stat().st_size / 1024, 1),
    }
    tmp.unlink(missing_ok=True)

    # ---------- 2. stress: N days of the real day ----------
    STRESS_DIR.mkdir(parents=True, exist_ok=True)
    for days in [7, 30, 90, 365]:
        entry = {"days": days}
        # Raw-side transform cost, measured on in-memory copies (no extra CSV reads)
        # up to 30 days; beyond that, projected from the per-day cost.
        if days <= 30:
            tracemalloc.start()
            many = shifted(huft, "date", days)
            cats = shifted(categories.rename(columns={"Date": "date"}), "date", days).rename(columns={"date": "Date"})
            big, t = timed(summaries.build_sales_summary, many, cats)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            entry["huft_rows"] = len(many)
            entry["sales_summary_s"] = round(t, 2)
            entry["peak_memory_mb"] = round(peak / 1e6)
            del many, cats
        else:
            big = shifted(sales, "date", days)
            entry["huft_rows"] = len(huft) * days
            entry["sales_summary_s"] = None
        entry["projected_raw_read_s"] = round(t_stack * days, 1)
        entry["sales_summary_rows"] = len(big)
        path = summaries.write_summary_json(big, STRESS_DIR / f"sales_{days}.json")
        entry["sales_json_kb"] = round(path.stat().st_size / 1024)
        report["stress"].append(entry)
        print(f"{days} days: {entry}")

    out = ROOT / "site" / "summaries" / "stress" / "python_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["real_day"], indent=2))
    print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
