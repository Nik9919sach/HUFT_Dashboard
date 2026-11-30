"""Build the page's summary files from the raw files in data/.

Run from the project root:  python -m pipeline.build
"""
import time
from pathlib import Path

import pandas as pd

from pipeline import load, summaries

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "site" / "summaries"


def main():
    start = time.perf_counter()
    huft = load.load_huft_offtake(DATA_DIR)
    categories = pd.read_csv(DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
    sales = summaries.build_sales_summary(huft, categories)
    path = summaries.write_summary_json(sales, OUT_DIR / "sales.json")
    seconds = time.perf_counter() - start
    print(f"HUFT rows: {len(huft):,}. Summary rows: {len(sales):,}.")
    print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB) in {seconds:.1f} s")


if __name__ == "__main__":
    main()
