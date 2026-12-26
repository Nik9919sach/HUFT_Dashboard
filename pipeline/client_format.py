"""The client's final sales file: one file a day for every platform and brand.

From Dec 2026 the client sends "QC Category Offtake & Share - All Platforms.csv" in place of seven
files: the four QC_Offtake_Fact files, the product master, the category size file and the city and
state list. Every column of those files sits on each row of the one file:

- the sales columns of the four offtake files, same names, same date format (2026-10-01)
- Product Title, Grammage, Brand and Item ID (product master). A row with an Item ID is HUFT's own
  product, the same rule the master used for "Own Brand SKU (has Item ID)".
- Est. Category Size and Est. Category Size (SP), the same on every row of a platform, date, city
  and category (category size file)
- State (city and state list)

split() turns the file into those four pieces, so the rest of the pipeline reads what it read before.
The numbers keep their full decimals, as the client sends them.
"""
from pathlib import Path

import pandas as pd

CLIENT_SALES_FILE = "QC Category Offtake & Share - All Platforms.csv"

# The client's column order (the 1 Oct 2026 sample). Test data is written in this order.
CLIENT_COLUMNS = [
    "Platform", "Date", "City", "Category", "Product ID", "Product Title", "Grammage", "Brand", "Item ID",
    "Offtake (MRP)", "Offtake (SP)", "Est. Category Share", "Est. Category Share (SP)",
    "Est. Category Size", "Est. Category Size (SP)", "Offtake (Qty)", "Wt. OSA %", "DS Listing %",
    "Avg. OSA %", "Avg. OSA % in LS", "Wt. Discount %", "MRP", "Selling Price", "State", "Wt. OSA % in LS",
]

# The 18 columns of each of the four old QC_Offtake_Fact files, in their order.
OLD_OFFTAKE_COLUMNS = [
    "Platform", "Date", "City", "Category", "Product ID", "Offtake (MRP)", "Offtake (SP)", "Offtake (Qty)",
    "Est. Category Share", "Est. Category Share (SP)", "Wt. OSA %", "Avg. OSA %", "DS Listing %",
    "Wt. OSA % in LS", "Avg. OSA % in LS", "Wt. Discount %", "MRP", "Selling Price",
]

PRODUCT_COLUMNS = ["Platform", "Product ID", "Brand", "Product Title", "Grammage", "Item ID"]
OWN_BRAND = "Own Brand SKU (has Item ID)"
MASTER_COLUMNS = PRODUCT_COLUMNS + [OWN_BRAND]
SIZE_KEY = ["Platform", "Date", "City", "Category"]
SIZE_COLUMNS = SIZE_KEY + ["Est. Category Size", "Est. Category Size (SP)"]
CITY_COLUMNS = ["City", "State"]


def _text(series):
    return series.fillna("").astype(str).str.strip()


def is_huft(frame):
    """True for HUFT's own rows: the row carries an Item ID."""
    return _text(frame["Item ID"]).ne("")


def product_master(frame):
    """One row per platform and product, in the product master's columns."""
    out = frame[PRODUCT_COLUMNS].copy()
    for c in PRODUCT_COLUMNS:
        out[c] = _text(out[c])
    out = out.drop_duplicates(["Platform", "Product ID"], keep="last")
    out[OWN_BRAND] = out["Item ID"].ne("").map({True: "Yes", False: "No"})
    return out.reset_index(drop=True)


def category_sizes(frame):
    """One row per platform, date, city and category, in the category size file's columns."""
    out = frame[SIZE_COLUMNS].copy()
    for c in SIZE_KEY:
        out[c] = _text(out[c])
    out["Date"] = out["Date"].str.slice(0, 10)
    return out.drop_duplicates(SIZE_KEY, keep="last").reset_index(drop=True)


def city_states(frame):
    """One row per city, in the city and state list's columns. A city keeps the first state it has."""
    out = frame[CITY_COLUMNS].copy()
    out["City"] = _text(out["City"])
    out["State"] = _text(out["State"])
    out = out[out["City"].ne("")]
    out = out.sort_values("State", ascending=False, kind="stable")   # a filled state before a blank one
    return out.drop_duplicates("City").sort_index().reset_index(drop=True)


def merge_master(old, new):
    """Products seen before stay; a product in the new file takes the new file's details."""
    if old is None or old.empty:
        return new.reset_index(drop=True)
    old = old.reindex(columns=MASTER_COLUMNS).fillna("")
    both = pd.concat([old, new[MASTER_COLUMNS]], ignore_index=True)
    return both.drop_duplicates(["Platform", "Product ID"], keep="last").reset_index(drop=True)


def merge_cities(old, new):
    """Cities seen before stay; a blank state is filled when a later file has one."""
    if old is None or old.empty:
        return new.reset_index(drop=True)
    old = old.reindex(columns=CITY_COLUMNS).fillna("")
    both = pd.concat([old, new[CITY_COLUMNS]], ignore_index=True)
    both["_blank"] = both["State"].str.strip().eq("")
    both = both.sort_values("_blank", kind="stable")
    return both.drop_duplicates("City").sort_index().drop(columns="_blank").reset_index(drop=True)


def read(path, usecols=None):
    """The client file as text, every column kept as written."""
    return pd.read_csv(Path(path), dtype=str, keep_default_na=False, encoding="utf-8-sig", usecols=usecols)


def base_file(data_dir):
    """The client file kept in data_dir itself (a folder of the client's files), or None."""
    path = Path(data_dir) / CLIENT_SALES_FILE
    return path if path.exists() else None


def to_client(offtake, master, sizes, cities, huft_only=False):
    """Join old-layout pieces into the client's one sales file (for test data).

    offtake: the four old offtake files stacked (their 18 columns, as text)
    master:  the product master (Platform, Product ID, Brand, Product Title, Grammage, Item ID)
    sizes:   the category size file (Platform, Date, City, Category and the two sizes)
    cities:  the city and state list (City, State)
    huft_only: keep only HUFT's rows (a row with an Item ID). The dashboard reads only those,
               and every row carries its own category size, so the numbers stay the same.
    Returns the frame in the client's column order, every value as text."""
    out = offtake.copy()
    for c in ["Platform", "Product ID", "City", "Category"]:
        out[c] = _text(out[c])
    out["Date"] = _text(out["Date"]).str.slice(0, 10)
    prod = master[PRODUCT_COLUMNS].copy()
    for c in PRODUCT_COLUMNS:
        prod[c] = _text(prod[c])
    prod = prod.drop_duplicates(["Platform", "Product ID"], keep="last")
    out = out.drop(columns=[c for c in PRODUCT_COLUMNS[2:] if c in out.columns])
    out = out.merge(prod, on=["Platform", "Product ID"], how="left")
    size = category_sizes(sizes.astype(str).where(sizes.notna(), ""))
    out = out.drop(columns=[c for c in SIZE_COLUMNS[4:] if c in out.columns])
    out = out.merge(size, on=SIZE_KEY, how="left")
    cs = city_states(cities.astype(str).where(cities.notna(), ""))
    out = out.drop(columns=["State"], errors="ignore").merge(cs, on="City", how="left")
    out = out.reindex(columns=CLIENT_COLUMNS).fillna("")
    if huft_only:
        out = out[out["Item ID"].str.strip().ne("")]
    return out.reset_index(drop=True)


def split_old(frame):
    """The client file cut back into the four old offtake files, for code that still works per file
    (the test data maker). Blinkit's dog categories went to the Dog file, the rest to Cat and Other."""
    names = {
        "QC_Offtake_Fact_Blinkit_Dog.csv": (frame["Platform"] == "Blinkit") & frame["Category"].str.contains("Dog"),
        "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv": (frame["Platform"] == "Blinkit") & ~frame["Category"].str.contains("Dog"),
        "QC_Offtake_Fact_Zepto.csv": frame["Platform"] == "Zepto",
        "QC_Offtake_Fact_Instamart.csv": frame["Platform"] == "Instamart",
    }
    return {name: frame.loc[mask, OLD_OFFTAKE_COLUMNS].reset_index(drop=True) for name, mask in names.items()}
