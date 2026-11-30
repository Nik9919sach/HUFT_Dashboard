"""Build the small summary files the page loads.

The page never loads the raw files. It loads one row per date x platform x city
with only additive columns, adds up the rows that pass the filters, and works out
every ratio from those totals (rulebook step 6: never average ratios).
"""
import json
from pathlib import Path

import pandas as pd

from pipeline import formulas

GRAIN = ["date", "platform", "city"]
SALES_COLUMNS = GRAIN + [
    "gmv",
    "net_sales",
    "units",
    "units_without_discount",
    "category_size_sp",
]


def build_sales_summary(huft, categories):
    """huft: output of load.load_huft_offtake. categories: QC_Category_Size.csv as read."""
    rows = huft.copy()
    rows["units_without_discount"] = formulas.row_units_without_discount(rows)

    sales = (
        rows.groupby(GRAIN, as_index=False)[["gmv", "net_sales", "units", "units_without_discount"]]
        .sum()
    )

    # Category size: only the categories in which HUFT sold at least 1 unit,
    # in that platform, city and date.
    sold = rows.loc[rows["units"] > 0, GRAIN + ["category"]].drop_duplicates()
    sizes = categories.rename(
        columns={
            "Date": "date",
            "Platform": "platform",
            "City": "city",
            "Category": "category",
            "Est. Category Size (SP)": "category_size_sp",
        }
    )[GRAIN + ["category", "category_size_sp"]]
    sizes["date"] = sizes["date"].astype(str).str.slice(0, 10)
    sizes["category_size_sp"] = pd.to_numeric(sizes["category_size_sp"], errors="coerce").fillna(0.0)
    present = sold.merge(sizes, on=GRAIN + ["category"], how="left").fillna({"category_size_sp": 0.0})
    size_by_city = present.groupby(GRAIN, as_index=False)["category_size_sp"].sum()

    summary = sales.merge(size_by_city, on=GRAIN, how="left").fillna({"category_size_sp": 0.0})
    return summary[SALES_COLUMNS].sort_values(GRAIN).reset_index(drop=True)


def write_summary_json(summary, path):
    """Compact file: column names once, then rows as lists, plus the filter lists."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    numeric = [c for c in summary.columns if c not in GRAIN]
    rows = []
    for record in summary.itertuples(index=False):
        row = []
        for column, value in zip(summary.columns, record):
            row.append(round(float(value), 4) if column in numeric else str(value))
        rows.append(row)
    data = {
        "columns": list(summary.columns),
        "rows": rows,
        "dates": sorted(summary["date"].astype(str).unique().tolist()),
        "platforms": sorted(summary["platform"].unique().tolist()),
        "cities": sorted(summary["city"].unique().tolist()),
    }
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return path
