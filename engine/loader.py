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

from engine.signatures import CANONICAL, DATED, REPORT_TYPES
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
    if report_type == "sales":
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


def install(src, report_type, original_name, data_dir, now):
    """Put src into data_dir for this report type and return where it went."""
    src, data_dir = Path(src), Path(data_dir)
    if report_type not in REPORT_TYPES:
        raise LoadError(f"Unknown report type: {report_type}")
    only = set(pipeline_load.KEEP_COLUMNS) if report_type == "sales" else None
    frame, rewrite = _read(src, only)
    if only is not None and set(frame.columns) != only:
        frame, rewrite = _read(src)        # a column is missing: read it all, so the problem shows as before
    _check(frame, report_type)
    stamp = f"{now:%Y%m%dT%H%M%S}"
    stem = Path(safe_name(original_name)).stem
    if report_type in DATED:
        folder = data_dir / "inbox" / report_type
        count = len(list(folder.glob("*"))) if folder.exists() else 0
        if report_type == "sales":
            frame = _slim_sales(frame, data_dir)
        return _write_compressed(frame, folder / f"{stamp}_{count:06d}__{stem}.csv.gz")
    if report_type in CANONICAL:
        target = data_dir / CANONICAL[report_type]
        if target.exists():
            archive = data_dir / "archive"
            archive.mkdir(exist_ok=True)
            shutil.copyfile(target, archive / f"{stamp}__{target.name}")
        return _write(src, frame, rewrite, target)
    return _write(src, frame, rewrite, data_dir / f"{stem}.csv")
