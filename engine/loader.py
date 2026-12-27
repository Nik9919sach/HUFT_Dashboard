"""Put an accepted file where the pipeline reads it, in a form the pipeline can read.

- Daily reports (sales, category size, category offtake and share) add a new compressed file
  (.csv.gz) to data/inbox/<type>/. File names start with a stamp so name order is load order,
  and the pipeline lets later rows replace earlier rows with the same key.
- A daily sales file keeps only what the dashboard uses: HUFT's products (and any product the
  product master does not know yet, so a new HUFT product is never lost) and the columns the
  pipeline reads. That is about 0.8 MB a day instead of 54 MB. The full file stays in Drive.
- Snapshot reports (product master, PO, GRN and inventory dumps, B2B indent) replace the file the
  pipeline reads. The old one is kept in data/archive/.
- Blinkit scorecards are weekly files and keep their own (cleaned) names.
- Stock files (Zepto, Instamart and Blinkit inventory) are snapshots too, and each also keeps a copy for
  its day in data/inbox/stock/<type>/<YYYY-MM-DD>.csv.gz. The day is read from the file's folder or name
  (2026-10-05/Zepto Inventory Dump.csv), else it is the day the file was loaded. A second file for the
  same day replaces the first.
- The client's one daily sales file (QC Category Offtake & Share - All Platforms, see
  pipeline/client_format.py) is split on arrival into the pieces the pipeline reads: HUFT's rows with
  the sales columns go to data/inbox/sales/, the category sizes to data/inbox/category_size/, and its
  products and cities are added to the product master and the city and state list. The full file
  (about 110 MB a day) is not kept; it stays in Drive.

Every file is checked by reading it fully as text. A clean file in the format the target needs is
copied byte for byte. Anything else (Excel where the pipeline reads CSV or the other way round,
spaces around column names, a CSV that is not UTF-8) is rewritten in the right format. A file
that cannot be read raises LoadError, so it is set aside instead of breaking the next update.

Files are written under a temporary name and then moved into place, so a failure never leaves
a half-written file and never touches the file that was there before.
"""
import os
import re
import shutil
from pathlib import Path

import pandas as pd

from engine.signatures import CANONICAL, DATED, REPORT_TYPES, STOCK
from pipeline import client_format as cf
from pipeline import geo as pipeline_geo
from pipeline import load as pipeline_load

SALES_NUMBERS = ["Offtake (MRP)", "Offtake (SP)", "Offtake (Qty)"]
B2B_SHEET = "B2B Fill Rate"


class LoadError(Exception):
    """The file was recognised but cannot be loaded. The message is shown to the admin."""


def safe_name(name):
    """A file name Windows accepts: letters, digits, spaces and . _ - ( ) & only."""
    cleaned = re.sub(r"[^A-Za-z0-9 ._()&-]", "_", Path(str(name)).name).strip(" .")
    return cleaned or "file"


def _clean(columns):
    return [str(c).replace("﻿", "").strip() for c in columns]


def _read(path, only=None):
    """The whole file as text. Returns (frame, needs_rewrite).
    only: read just these columns (matched after trimming spaces), for a CSV whose other columns are
    dropped anyway. A daily sales file keeps 11 of its columns, so this reads it about twice as fast."""
    pick = None if only is None else (lambda c: str(c).replace("\ufeff", "").strip() in only)
    try:
        if path.suffix.lower() == ".xlsx":
            frame, rewrite = pd.read_excel(path, dtype=str), False
        else:
            try:
                frame, rewrite = pd.read_csv(path, dtype=str, encoding="utf-8-sig", usecols=pick), False
            except UnicodeDecodeError:
                frame, rewrite = pd.read_csv(path, dtype=str, encoding="cp1252", usecols=pick), True
    except Exception as exc:
        raise LoadError(f"The file could not be read: {exc}") from exc
    cleaned = _clean(frame.columns)
    if cleaned != list(frame.columns):
        frame.columns, rewrite = cleaned, True
    return frame, rewrite


def _check(frame, report_type):
    if frame.empty:
        raise LoadError("The file has headers but no rows.")
    if report_type in ("sales", "category_offtake_share"):
        for column in SALES_NUMBERS:
            raw = frame[column].fillna("").str.strip()
            bad = raw.ne("") & pd.to_numeric(raw, errors="coerce").isna()
            if bad.any():
                raise LoadError(f"Column '{column}' has values that are not numbers, for example '{raw[bad].iloc[0]}'.")


def _slim_sales(frame, data_dir):
    """Only the columns the dashboard uses, and only rows that are HUFT's or not in the master yet.
    With no product master to check against, every row is kept."""
    frame = frame[list(pipeline_load.KEEP_COLUMNS)]
    master_path = Path(data_dir) / pipeline_load.PRODUCT_MASTER
    if not master_path.exists():
        return frame
    master = pd.read_csv(master_path, dtype=str)
    key = lambda f: list(zip(f["Platform"].fillna("").str.strip(), f["Product ID"].fillna("").str.strip()))
    own = master["Own Brand SKU (has Item ID)"].fillna("").str.strip().str.lower() == "yes"
    known, huft = set(key(master)), set(key(master[own]))
    keep = [k in huft or k not in known for k in key(frame)]
    return frame[keep]


def _write_compressed(frame, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    frame.to_csv(tmp, index=False, encoding="utf-8", compression="gzip")
    os.replace(tmp, target)
    return target


def _write(src, frame, rewrite, target):
    """Move a file in the target's format into place via a temporary name."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    same_format = src.suffix.lower() == target.suffix.lower()
    if same_format and not rewrite:
        shutil.copyfile(src, tmp)
    elif target.suffix.lower() == ".xlsx":
        frame.to_excel(tmp, index=False, sheet_name=B2B_SHEET, engine="openpyxl")
    else:
        frame.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, target)
    return target


def _write_csv(frame, target):
    tmp = target.with_name(target.name + ".part")
    frame.to_csv(tmp, index=False, encoding="utf-8")
    os.replace(tmp, target)
    return target


def _read_plain(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else None


def _install_client_sales(frame, data_dir, stamp, stem):
    """Split the client's one sales file into the pieces the pipeline reads (see the module notes).
    Returns the sales file written to the inbox."""
    for column in cf.PRODUCT_COLUMNS + cf.SIZE_COLUMNS + cf.CITY_COLUMNS:
        if column not in frame.columns:
            raise LoadError(f"Column '{column}' is missing.")
    sales_dir = data_dir / "inbox" / "sales"
    size_dir = data_dir / "inbox" / "category_size"
    n_sales = len(list(sales_dir.glob("*"))) if sales_dir.exists() else 0
    n_size = len(list(size_dir.glob("*"))) if size_dir.exists() else 0
    huft = frame[cf.is_huft(frame)][list(pipeline_load.KEEP_COLUMNS)]
    if huft.empty:
        raise LoadError("The file has no HUFT rows (no row carries an Item ID).")
    master_path = data_dir / pipeline_load.PRODUCT_MASTER
    cities_path = data_dir / pipeline_geo.CITY_STATE_MASTER
    master = cf.merge_master(_read_plain(master_path), cf.product_master(frame))
    cities = cf.merge_cities(_read_plain(cities_path), cf.city_states(frame))
    _write_compressed(cf.category_sizes(frame), size_dir / f"{stamp}_{n_size:06d}__{stem}.csv.gz")
    _write_csv(master, master_path)
    _write_csv(cities, cities_path)
    return _write_compressed(huft, sales_dir / f"{stamp}_{n_sales:06d}__{stem}.csv.gz")


_DAY_IN_NAME = re.compile(r"(20\d\d)-(\d\d)-(\d\d)")


def stock_day(original_name, now):
    """The day a stock file is for: the first YYYY-MM-DD in its name or folder, else the load day."""
    m = _DAY_IN_NAME.search(str(original_name))
    if m:
        try:
            return pd.Timestamp(f"{m.group(1)}-{m.group(2)}-{m.group(3)}").strftime("%Y-%m-%d")
        except ValueError:
            pass
    return f"{now:%Y-%m-%d}"


def install(src, report_type, original_name, data_dir, now):
    """Put src into data_dir for this report type and return where it went."""
    src, data_dir = Path(src), Path(data_dir)
    if report_type not in REPORT_TYPES:
        raise LoadError(f"Unknown report type: {report_type}")
    only = None
    if report_type == "sales":
        only = set(pipeline_load.KEEP_COLUMNS)
    elif report_type == "category_offtake_share":   # the columns the split needs, not all 25
        only = set(pipeline_load.KEEP_COLUMNS) | set(cf.PRODUCT_COLUMNS + cf.SIZE_COLUMNS + cf.CITY_COLUMNS)
    frame, rewrite = _read(src, only)
    if only is not None and set(frame.columns) != only:
        frame, rewrite = _read(src)        # a column is missing: read it all, so the problem shows as before
    _check(frame, report_type)
    stamp = f"{now:%Y%m%dT%H%M%S}"
    stem = Path(safe_name(original_name)).stem
    if report_type == "category_offtake_share":
        data_dir.mkdir(parents=True, exist_ok=True)
        return _install_client_sales(frame, data_dir, stamp, stem)
    if report_type in DATED:
        folder = data_dir / "inbox" / report_type
        count = len(list(folder.glob("*"))) if folder.exists() else 0
        if report_type == "sales":
            frame = _slim_sales(frame, data_dir)
        return _write_compressed(frame, folder / f"{stamp}_{count:06d}__{stem}.csv.gz")
    if report_type in STOCK:
        day = stock_day(original_name, now)
        _write_compressed(frame, data_dir / "inbox" / "stock" / report_type / f"{day}.csv.gz")
    if report_type in CANONICAL:
        target = data_dir / CANONICAL[report_type]
        if target.exists():
            archive = data_dir / "archive"
            archive.mkdir(exist_ok=True)
            shutil.copyfile(target, archive / f"{stamp}__{target.name}")
        return _write(src, frame, rewrite, target)
    return _write(src, frame, rewrite, data_dir / f"{stem}.csv")
