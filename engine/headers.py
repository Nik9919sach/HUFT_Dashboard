"""Read only the header row of a CSV or Excel file."""
import csv
from pathlib import Path

from openpyxl import load_workbook


def _clean(names):
    return [str(n).replace("﻿", "").strip() for n in names if n is not None and str(n).strip() != ""]


def read_headers(path):
    """Column names from the first row (CSV) or the first row of the first sheet (.xlsx).
    Strips a byte order mark and spaces. Raises ValueError for an empty file or another file type."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
            row = next(csv.reader(fh), None)
    elif suffix == ".xlsx":
        wb = load_workbook(path, read_only=True)
        try:
            row = next(wb.worksheets[0].iter_rows(max_row=1, values_only=True), None)
        finally:
            wb.close()
    else:
        raise ValueError(f"Only CSV and Excel files can be read, not {suffix or 'files without an extension'}.")
    names = _clean(row or [])
    if not names:
        raise ValueError("empty file")
    return names
