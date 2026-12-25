"""Build the small summary files the page loads.

The page never loads the raw files. It loads one row per date x platform x city
with only additive columns, adds up the rows that pass the filters, and works out
every ratio from those totals (rulebook step 6: never average ratios).
"""
import json
import os
import time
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
    # Availability, stored as sums and counts so any filter can combine them:
    # weighted OSA = osa_x_units / osa_units, listing = listing_sum / listing_count.
    "osa_x_units",
    "osa_units",
    "listing_sum",
    "listing_count",
]

SUPPLY_GRAIN = ["po_date", "platform", "city"]
SUPPLY_COLUMNS = SUPPLY_GRAIN + [
    "pos_raised",
    "po_lines",
    "units_ordered",
    "units_dispatched",
    "units_received",
    "closed_ordered",
    "closed_received",
    "units_lost",
    "days_sum",
    "days_lines",
]


def build_sales_summary(huft, categories):
    """huft: output of load.load_huft_offtake. categories: QC_Category_Size.csv as read."""
    rows = huft.copy()
    rows["units_without_discount"] = formulas.row_units_without_discount(rows)
    osa = pd.to_numeric(rows["wt_osa_pct"], errors="coerce")
    has_osa = (rows["units"] > 0) & osa.notna()
    rows["osa_x_units"] = (osa * rows["units"]).where(has_osa, 0.0)
    rows["osa_units"] = rows["units"].where(has_osa, 0.0)
    listing = pd.to_numeric(rows["ds_listing_pct"], errors="coerce")
    rows["listing_sum"] = listing.fillna(0.0)
    rows["listing_count"] = listing.notna().astype(int)

    sales = (
        rows.groupby(GRAIN, as_index=False)[
            ["gmv", "net_sales", "units", "units_without_discount",
             "osa_x_units", "osa_units", "listing_sum", "listing_count"]
        ].sum()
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


# ---------- product filter (docs/product-filter-plan.md) ----------
PRODUCT_GRAIN = ["date", "platform", "city", "product"]
PRODUCT_SALES_COLUMNS = PRODUCT_GRAIN + [
    "gmv", "net_sales", "units", "units_without_discount", "osa_x_units", "osa_units",
    # Listing of the selling rows. With build_listed_summary it gives a picked variant's listing in
    # every listed city, as the Excel does for one SKU.
    "listing_sum", "listing_count",
]
LISTING_GRAIN = ["date", "platform", "city", "brand", "category"]
SIZE_GRAIN = ["date", "platform", "city", "category"]


def _availability_columns(rows):
    rows = rows.copy()
    osa = pd.to_numeric(rows["wt_osa_pct"], errors="coerce")
    has_osa = (rows["units"] > 0) & osa.notna()
    rows["osa_x_units"] = (osa * rows["units"]).where(has_osa, 0.0)
    rows["osa_units"] = rows["units"].where(has_osa, 0.0)
    listing = pd.to_numeric(rows["ds_listing_pct"], errors="coerce")
    rows["listing_sum"] = listing.fillna(0.0)
    rows["listing_count"] = listing.notna().astype(int)
    return rows


def build_product_sales_summary(huft, products):
    """One row per date x platform x city x variant, rows that sold only.

    Rows with no units carry no GMV or net sales, so dropping them loses nothing the
    sales cards use. The cities where a variant is listed but sold nothing are in
    build_listed_summary. products: products.build_products output (gives the variant number).
    """
    rows = huft[huft["units"] > 0]
    rows = _availability_columns(rows)
    rows["units_without_discount"] = formulas.row_units_without_discount(rows)
    rows = rows.merge(products[["platform", "product_id", "product"]], on=["platform", "product_id"], how="inner")
    out = rows.groupby(PRODUCT_GRAIN, as_index=False)[PRODUCT_SALES_COLUMNS[len(PRODUCT_GRAIN):]].sum()
    return out[PRODUCT_SALES_COLUMNS].sort_values(PRODUCT_GRAIN).reset_index(drop=True)


LISTED_COLUMNS = ["date", "platform", "city", "product", "listing_sum", "listing_count", "osa_sum", "osa_count"]


def build_listed_summary(huft, products):
    """The cities where a variant is listed but sold nothing that day: one row per date x platform
    x city x variant, with its listing sum and count (0 when Gobble Cube left listing blank)
    and the same for availability, so a day with no sale can be told from a day with no stock.

    The Excel (HUFT_SKUJurney_Dashboard) averages one SKU's listing over every city where it is
    listed and adds the category size of every such city, sold or not. With the sold rows in
    build_product_sales_summary this gives the same for any picked variants."""
    rows = _availability_columns(huft[huft["units"] <= 0])
    osa = pd.to_numeric(rows["wt_osa_pct"], errors="coerce")
    rows["osa_sum"], rows["osa_count"] = osa.fillna(0.0), osa.notna().astype(int)
    rows = rows.merge(products[["platform", "product_id", "product"]], on=["platform", "product_id"], how="inner")
    out = rows.groupby(["date", "platform", "city", "product"], as_index=False)[LISTED_COLUMNS[4:]].sum()
    return out[LISTED_COLUMNS].sort_values(LISTED_COLUMNS[:4]).reset_index(drop=True)


def build_listing_summary(huft, master, categories=None):
    """Dark store listing sums and counts per date x platform x city x brand x category,
    over every HUFT row, including rows where nothing sold (as in the Excel). A row with a blank
    listing adds 0 to both, so the average is the same, but its brand, category and city still
    count as listed (the category size of a listed city is added, as the Excel does).
    categories: QC_Category_Size as read; each row then also carries its category's size (SP) in
    that city, so the API can add the size of every city where a picked brand is listed."""
    rows = _availability_columns(huft)
    rows = rows.merge(master[["platform", "product_id", "brand"]], on=["platform", "product_id"], how="left")
    rows["brand"] = rows["brand"].fillna("Other")
    out = rows.groupby(LISTING_GRAIN, as_index=False)[["listing_sum", "listing_count"]].sum()
    if categories is None:
        out["category_size_sp"] = 0.0
    else:
        sizes = _category_sizes(categories)
        out = out.merge(sizes, on=SIZE_GRAIN, how="left").fillna({"category_size_sp": 0.0})
    return out.sort_values(LISTING_GRAIN).reset_index(drop=True)


def _category_sizes(categories):
    """Category size (SP) per date x platform x city x category, from QC_Category_Size as read."""
    sizes = categories.rename(columns={"Date": "date", "Platform": "platform", "City": "city", "Category": "category",
                                       "Est. Category Size (SP)": "category_size_sp"})[SIZE_GRAIN + ["category_size_sp"]].copy()
    sizes["date"] = sizes["date"].astype(str).str.slice(0, 10)
    sizes["category_size_sp"] = pd.to_numeric(sizes["category_size_sp"], errors="coerce").fillna(0.0)
    return sizes.groupby(SIZE_GRAIN, as_index=False)["category_size_sp"].sum()


def build_category_size_summary(huft, categories):
    """Category size (SP) per date x platform x city x category, wherever HUFT has a product
    listed in that category (sold or not), as the Excel adds it. The page adds a size only where
    the picked products are listed."""
    listed = huft[SIZE_GRAIN].drop_duplicates()
    sizes = categories.rename(columns={"Date": "date", "Platform": "platform", "City": "city", "Category": "category",
                                       "Est. Category Size (SP)": "category_size_sp"})[SIZE_GRAIN + ["category_size_sp"]].copy()
    sizes["date"] = sizes["date"].astype(str).str.slice(0, 10)
    sizes["category_size_sp"] = pd.to_numeric(sizes["category_size_sp"], errors="coerce").fillna(0.0)
    sizes = sizes.groupby(SIZE_GRAIN, as_index=False)["category_size_sp"].sum()
    out = listed.merge(sizes, on=SIZE_GRAIN, how="left").fillna({"category_size_sp": 0.0})
    return out.sort_values(SIZE_GRAIN).reset_index(drop=True)


def build_supply_summary(lines):
    """lines: output of supply.supply_lines. One row per PO date x platform x city.

    A PO belongs to one warehouse and one date, so PO counts add up across rows.
    """
    rows = lines.copy()
    rows["closed_ordered"] = rows["ordered"].where(rows["closed"], 0.0)
    rows["closed_received"] = rows["received"].where(rows["closed"], 0.0)
    days = pd.to_numeric(rows["days_to_grn"], errors="coerce")
    rows["days_sum"] = days.fillna(0.0)
    # Excel AVERAGEIFS: every line with both dates counts, 0 days too.
    rows["days_lines"] = days.notna().astype(int)
    rows["dispatched"] = pd.to_numeric(rows["dispatched"], errors="coerce").fillna(0.0)
    rows["lost"] = pd.to_numeric(rows["lost"], errors="coerce").fillna(0.0)
    out = rows.groupby(SUPPLY_GRAIN, as_index=False).agg(
        pos_raised=("po_number", "nunique"),
        po_lines=("po_number", "size"),
        units_ordered=("ordered", "sum"),
        units_dispatched=("dispatched", "sum"),
        units_received=("received", "sum"),
        closed_ordered=("closed_ordered", "sum"),
        closed_received=("closed_received", "sum"),
        units_lost=("lost", "sum"),
        days_sum=("days_sum", "sum"),
        days_lines=("days_lines", "sum"),
    )
    return out[SUPPLY_COLUMNS].sort_values(SUPPLY_GRAIN).reset_index(drop=True)


def _number(value):
    v = round(float(value), 4)
    return int(v) if v.is_integer() else v


def write_atomic(path, text):
    """Write text to path in one step: a reader sees the old file or the new one, never half of one.
    On Windows a reader holding the file open can block the swap for a moment, so retry briefly."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            return path
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def write_summary_json(summary, path, date_column="date", coded=None, only_date=None, extra=None):
    """Compact file: column names once, then rows as lists, plus the filter lists.

    coded: text columns written as a number pointing into data["lists"][column], which
    keeps big files small. The page turns them back into text (metrics.js toRecords).
    only_date: keep only that day's rows. The lists and filter values still come from the
    whole summary, so the cut file reads exactly like the full one.
    extra: more keys to add to the file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    coded = list(coded or [])
    text_columns = {date_column, "platform", "city", "brand", "category"} - set(coded)
    lists = {c: sorted(summary[c].astype(str).unique().tolist()) for c in coded}
    index = {c: {v: i for i, v in enumerate(lists[c])} for c in coded}
    kept = summary if only_date is None else summary[summary[date_column].astype(str) == only_date]
    # Column by column (each value goes through the same str() or _number() as before), then joined
    # into rows: the same file, about three times faster than walking row by row.
    values = []
    for column in summary.columns:
        items = kept[column].tolist()
        if column in index:
            look = index[column]
            values.append([look[str(v)] for v in items])
        elif column in text_columns:
            values.append([str(v) for v in items])
        else:
            values.append([_number(v) for v in items])
    rows = [list(r) for r in zip(*values)] if values else []
    data = {
        "columns": list(summary.columns),
        "rows": rows,
        "dates": sorted(summary[date_column].astype(str).unique().tolist()),
        "platforms": sorted(summary["platform"].unique().tolist()),
        "cities": sorted(summary["city"].unique().tolist()),
    }
    if coded:
        data["lists"] = lists
    data.update(extra or {})
    write_atomic(path, json.dumps(data, separators=(",", ":")))
    return path


SALES_CODED = ["date", "platform", "city"]
LISTING_CODED = ["date", "platform", "city", "brand", "category"]
SIZES_CODED = ["date", "platform", "city", "category"]


def write_latest_files(out_dir, sales, listing, sizes):
    """out_dir/latest/: sales, listing and sizes cut to the latest sales day.

    Home draws its first screen from these small files, then loads the full ones. The
    sales file also carries each variant's net sales over all days, which the page uses
    to order the product filter the same way the full data would."""
    latest_dir = Path(out_dir) / "latest"
    day = str(sales["date"].astype(str).max())
    totals = sales.groupby("product")["net_sales"].sum()
    product_net_sales = {str(int(p)): _number(v) for p, v in totals.items()}
    write_summary_json(sales, latest_dir / "sales.json", coded=SALES_CODED, only_date=day,
                       extra={"product_net_sales": product_net_sales})
    write_summary_json(listing, latest_dir / "listing.json", coded=LISTING_CODED, only_date=day)
    write_summary_json(sizes, latest_dir / "sizes.json", coded=SIZES_CODED, only_date=day)
    return latest_dir


def write_products_json(products, path):
    """The variant list the product filter offers, in variant-number order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["platform", "product_id", "item_id", "brand", "category", "variant", "size", "group"]
    data = {"columns": ["product"] + cols,
            "rows": [[int(r.product)] + [int(getattr(r, c)) if c == "group" else str(getattr(r, c)) for c in cols]
                     for r in products.itertuples(index=False)]}
    write_atomic(path, json.dumps(data, separators=(",", ":")))
    return path
