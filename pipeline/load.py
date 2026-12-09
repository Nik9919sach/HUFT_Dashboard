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


def load_all_offtake(data_dir):
    """Stack the four offtake files as they are, all brands, only the columns we keep."""
    data_dir = Path(data_dir)
    frames = [
        pd.read_csv(
            data_dir / name,
            usecols=list(KEEP_COLUMNS),
            dtype={c: str for c in TEXT_COLUMNS},
        )
        for name in OFFTAKE_FILES
    ]
    return pd.concat(frames, ignore_index=True)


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
