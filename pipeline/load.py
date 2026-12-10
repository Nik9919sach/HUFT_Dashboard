"""Load the Gobble Cube offtake files.

Rules (CLAUDE.md and the rulebook doc):
- The four offtake files have the same columns and stack into one table.
- Keep HUFT products only, using the product master ("Own Brand SKU (has Item ID)" = Yes),
  matched on platform and product ID.
- Keep only the columns the page needs. Everything else, including any customer level
  column, is dropped here.
"""
from pathlib import Path

import pandas as pd

OFFTAKE_FILES = [
    "QC_Offtake_Fact_Blinkit_Dog.csv",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
    "QC_Offtake_Fact_Zepto.csv",
    "QC_Offtake_Fact_Instamart.csv",
]
PRODUCT_MASTER = "QC_Product_Master.csv"

# Raw column name -> name used everywhere else in the code.
KEEP_COLUMNS = {
    "Platform": "platform",
    "Date": "date",
    "City": "city",
    "Category": "category",
    "Product ID": "product_id",
    "Offtake (MRP)": "gmv",
    "Offtake (SP)": "net_sales",
    "Offtake (Qty)": "units",
    "Wt. Discount %": "wt_discount_pct",
    "Wt. OSA %": "wt_osa_pct",
    "DS Listing %": "ds_listing_pct",
}
TEXT_COLUMNS = ["Platform", "Date", "City", "Category", "Product ID"]
MONEY_AND_UNITS = ["gmv", "net_sales", "units"]
PERCENT_COLUMNS = ["wt_discount_pct", "wt_osa_pct", "ds_listing_pct"]


INBOX = "inbox"
CATEGORY_SIZE = "QC_Category_Size.csv"
CATEGORY_SIZE_KEY = ["Platform", "Date", "City", "Category"]


def _base_and_inbox(data_dir, base_names, inbox_name):
    """Paths in reading order: the base files that exist, then data/inbox/<inbox_name>/*.csv and
    *.csv.gz by name. The Drive engine names inbox files so that name order is load order."""
    data_dir = Path(data_dir)
    paths = [data_dir / n for n in base_names if (data_dir / n).exists()]
    inbox = data_dir / INBOX / inbox_name
    paths += sorted([*inbox.glob("*.csv"), *inbox.glob("*.csv.gz")], key=lambda p: p.name)
    return paths


def _clean_keys(frame, keys):
    """Make keys comparable across files before dropping repeats: trim spaces, and keep only
    the day part of Date (an Excel date cell arrives as '2026-10-01 00:00:00')."""
    for key in keys:
        text = frame[key].where(frame[key].isna(), frame[key].astype(str).str.strip())
        frame[key] = text.str.slice(0, 10) if key == "Date" else text
    return frame


def load_all_offtake(data_dir):
    """Stack the four offtake files and any sales files the engine loaded, all brands,
    only the columns we keep. A later row with the same key replaces an earlier one."""
    frames = [
        pd.read_csv(path, usecols=list(KEEP_COLUMNS), dtype={c: str for c in TEXT_COLUMNS})
        for path in _base_and_inbox(data_dir, OFFTAKE_FILES, "sales")
    ]
    if not frames:
        raise FileNotFoundError(f"No sales files in {data_dir}")
    stacked = _clean_keys(pd.concat(frames, ignore_index=True), TEXT_COLUMNS)
    return stacked.drop_duplicates(subset=TEXT_COLUMNS, keep="last").reset_index(drop=True)


def load_category_size(data_dir):
    """Category size file plus any the engine loaded. A later row for the same
    platform, date, city and category replaces an earlier one."""
    frames = [pd.read_csv(p, dtype={"Date": str}) for p in _base_and_inbox(data_dir, [CATEGORY_SIZE], "category_size")]
    stacked = _clean_keys(pd.concat(frames, ignore_index=True), CATEGORY_SIZE_KEY)
    return stacked.drop_duplicates(subset=CATEGORY_SIZE_KEY, keep="last").reset_index(drop=True)


def huft_product_keys(data_dir):
    """(platform, product ID) pairs that are HUFT's own products."""
    master = pd.read_csv(Path(data_dir) / PRODUCT_MASTER, dtype=str)
    own = master["Own Brand SKU (has Item ID)"].str.strip().str.lower() == "yes"
    keys = master.loc[own, ["Platform", "Product ID"]].drop_duplicates()
    return keys


def load_huft_master(data_dir):
    """HUFT's own products from the product master: platform, product ID, brand, title, pack size.
    Used by the product filter. The category is not in the master; it comes from the offtake files."""
    master = pd.read_csv(Path(data_dir) / PRODUCT_MASTER, dtype=str)
    own = master["Own Brand SKU (has Item ID)"].str.strip().str.lower() == "yes"
    out = master.loc[own, ["Platform", "Product ID", "Brand", "Product Title", "Grammage"]].rename(columns={
        "Platform": "platform", "Product ID": "product_id", "Brand": "brand", "Product Title": "title", "Grammage": "size"})
    out["brand"] = out["brand"].fillna("").str.strip()
    out["size"] = out["size"].fillna("").str.strip()
    return out.drop_duplicates(["platform", "product_id"]).reset_index(drop=True)


def load_huft_offtake(data_dir):
    """HUFT rows only, with clean column names and numbers ready to add up."""
    offtake = load_all_offtake(data_dir)
    keys = huft_product_keys(data_dir)
    huft = offtake.merge(keys, on=["Platform", "Product ID"], how="inner")
    huft = huft.rename(columns=KEEP_COLUMNS)[list(KEEP_COLUMNS.values())]
    for column in MONEY_AND_UNITS:
        huft[column] = pd.to_numeric(huft[column], errors="coerce").fillna(0.0)
    for column in PERCENT_COLUMNS:
        huft[column] = pd.to_numeric(huft[column], errors="coerce")
    huft["date"] = huft["date"].str.slice(0, 10)
    return huft.reset_index(drop=True)
