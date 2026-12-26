"""Load the Gobble Cube offtake files.

Rules (CLAUDE.md and the rulebook doc):
- The four offtake files have the same columns and stack into one table.
- Keep HUFT products only, using the product master ("Own Brand SKU (has Item ID)" = Yes),
  matched on platform and product ID.
- Keep only the columns the page needs. Everything else, including any customer level
  column, is dropped here.
"""
import hashlib
import json
import os
from pathlib import Path

import pandas as pd

from pipeline import client_format as cf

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
    *.csv.gz by name. The Drive engine names inbox files so that name order is load order.
    A folder that holds the client's one sales file (pipeline/client_format.py) counts it as a
    base sales file, after the four old offtake files."""
    data_dir = Path(data_dir)
    paths = [data_dir / n for n in base_names if (data_dir / n).exists()]
    if inbox_name == "sales" and cf.base_file(data_dir) is not None:
        paths.append(cf.base_file(data_dir))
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


def _read_offtake(paths):
    return [pd.read_csv(path, usecols=list(KEEP_COLUMNS), dtype={c: str for c in TEXT_COLUMNS}) for path in paths]


def _stack(frames):
    stacked = _clean_keys(pd.concat(frames, ignore_index=True), TEXT_COLUMNS)
    return stacked.drop_duplicates(subset=TEXT_COLUMNS, keep="last").reset_index(drop=True)


CACHE_DIR = "cache"
OFFTAKE_CACHE = "offtake_stack.pkl"
OFFTAKE_MANIFEST = "offtake_stack.json"


def _code_stamp():
    """Changes when this file changes, so a cache made by older code is never used."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]


def _stat(path):
    st = Path(path).stat()
    return [Path(path).name, st.st_size, st.st_mtime_ns]


def clear_cache(data_dir):
    """Rebuild everything: the next build reads every sales file again."""
    for name in (OFFTAKE_CACHE, OFFTAKE_MANIFEST):
        p = Path(data_dir) / CACHE_DIR / name
        if p.exists():
            p.unlink()


def load_all_offtake(data_dir, cache=False):
    """Stack the four offtake files and any sales files the engine loaded, all brands,
    only the columns we keep. A later row with the same key replaces an earlier one.

    cache=True (the engine's rebuild): keep the stacked table in data_dir/cache/. The engine only ever
    adds inbox files, named so that they sort after the older ones. So when every file the cache was
    made from is still there unchanged and first in the list, only the files after them are read and
    stacked on top. "A later row replaces an earlier one" gives the same table as reading them all.
    Anything else (a base file changed, a file removed, new code) reads everything again."""
    paths = _base_and_inbox(data_dir, OFFTAKE_FILES, "sales")
    if not paths:
        raise FileNotFoundError(f"No sales files in {data_dir}")
    if not cache:
        return _stack(_read_offtake(paths))
    folder = Path(data_dir) / CACHE_DIR
    pkl, manifest = folder / OFFTAKE_CACHE, folder / OFFTAKE_MANIFEST
    stats = [_stat(p) for p in paths]
    stamp = _code_stamp()
    old = None
    if pkl.exists() and manifest.exists():
        try:
            info = json.loads(manifest.read_text(encoding="utf-8"))
            used = info.get("files", [])
            if info.get("code") == stamp and len(used) <= len(stats) and stats[:len(used)] == used:
                old = (pd.read_pickle(pkl), len(used))
        except (OSError, ValueError, EOFError, KeyError, TypeError, AttributeError, ImportError):
            old = None
    if old is not None and old[1] == len(stats):
        return old[0]
    if old is not None:
        added = _clean_keys(pd.concat(_read_offtake(paths[old[1]:]), ignore_index=True), TEXT_COLUMNS)
        both = pd.concat([old[0], added], ignore_index=True)
        result = both.drop_duplicates(subset=TEXT_COLUMNS, keep="last").reset_index(drop=True)
    else:
        result = _stack(_read_offtake(paths))
    folder.mkdir(parents=True, exist_ok=True)
    tmp = pkl.with_name(pkl.name + ".part")
    result.to_pickle(tmp)
    os.replace(tmp, pkl)
    tmp = manifest.with_name(manifest.name + ".part")
    tmp.write_text(json.dumps({"code": stamp, "files": stats}), encoding="utf-8")
    os.replace(tmp, manifest)
    return result


def load_category_size(data_dir):
    """Category size file plus any the engine loaded. A later row for the same
    platform, date, city and category replaces an earlier one. The client's one sales file in
    data_dir carries the sizes on its rows; they count after the old category size file."""
    paths = _base_and_inbox(data_dir, [CATEGORY_SIZE], "category_size")
    frames = [pd.read_csv(p, dtype={"Date": str}) for p in paths]
    base = cf.base_file(data_dir)
    if base is not None:
        frames.insert(1 if (Path(data_dir) / CATEGORY_SIZE).exists() else 0,
                      cf.category_sizes(cf.read(base, usecols=cf.SIZE_COLUMNS)))
    if not frames:
        raise FileNotFoundError(f"No category size in {data_dir}")
    stacked = _clean_keys(pd.concat(frames, ignore_index=True), CATEGORY_SIZE_KEY)
    for column in ("Est. Category Size", "Est. Category Size (SP)"):   # numbers, whichever file they came from
        stacked[column] = pd.to_numeric(stacked[column], errors="coerce")
    return stacked.drop_duplicates(subset=CATEGORY_SIZE_KEY, keep="last").reset_index(drop=True)


def read_master(data_dir):
    """The product master: the file in data_dir, with the products of the client's one sales file
    (if data_dir holds it) added on top. With neither, FileNotFoundError."""
    path = Path(data_dir) / PRODUCT_MASTER
    master = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else None
    base = cf.base_file(data_dir)
    if base is not None:
        master = cf.merge_master(master, cf.product_master(cf.read(base, usecols=cf.PRODUCT_COLUMNS)))
    if master is None:
        raise FileNotFoundError(f"No product master in {data_dir}")
    return master


def huft_product_keys(data_dir):
    """(platform, product ID) pairs that are HUFT's own products."""
    master = read_master(data_dir)
    own = master["Own Brand SKU (has Item ID)"].str.strip().str.lower() == "yes"
    keys = master.loc[own, ["Platform", "Product ID"]].drop_duplicates()
    return keys


def load_huft_master(data_dir):
    """HUFT's own products from the product master: platform, product ID, item ID, brand, title, pack size.
    Used by the product filter. The category is not in the master; it comes from the offtake files."""
    master = read_master(data_dir)
    own = master["Own Brand SKU (has Item ID)"].str.strip().str.lower() == "yes"
    out = master.loc[own, ["Platform", "Product ID", "Item ID", "Brand", "Product Title", "Grammage"]].rename(columns={
        "Platform": "platform", "Product ID": "product_id", "Item ID": "item_id", "Brand": "brand", "Product Title": "title", "Grammage": "size"})
    out["brand"] = out["brand"].fillna("").str.strip()
    out["size"] = out["size"].fillna("").str.strip()
    # The ID the platform's PO and GRN files use. Excel may have added .0 to a number.
    out["item_id"] = out["item_id"].fillna("").str.strip().str.lower().str.replace(r"\.0$", "", regex=True)
    return out.drop_duplicates(["platform", "product_id"]).reset_index(drop=True)


def load_huft_offtake(data_dir, cache=False):
    """HUFT rows only, with clean column names and numbers ready to add up."""
    offtake = load_all_offtake(data_dir, cache=cache)
    keys = huft_product_keys(data_dir)
    huft = offtake.merge(keys, on=["Platform", "Product ID"], how="inner")
    huft = huft.rename(columns=KEEP_COLUMNS)[list(KEEP_COLUMNS.values())]
    for column in MONEY_AND_UNITS:
        huft[column] = pd.to_numeric(huft[column], errors="coerce").fillna(0.0)
    for column in PERCENT_COLUMNS:
        huft[column] = pd.to_numeric(huft[column], errors="coerce")
    huft["date"] = huft["date"].str.slice(0, 10)
    return huft.reset_index(drop=True)
