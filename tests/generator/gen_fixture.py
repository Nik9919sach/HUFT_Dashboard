"""Shared setup for the generator tests.

The generator is built after these tests (tests first, rule 10 in CLAUDE.md).
Wished for API, in pipeline/generator/__init__.py:

    generate(start="2026-10-01", days=7, seed=42, data_dir=<real data folder>, out_dir=<folder>)

It writes one folder per day, out_dir/<YYYY-MM-DD>/, holding the files below under the
same names as the real files. Day one's offtake files are the real 1 Oct files, byte for byte.
PO, GRN and inventory files are snapshots up to and including that day, as in the real dumps.
"""
import functools
import tempfile
from pathlib import Path

import pandas as pd

from tests import real_data as rd

START = "2026-10-01"
DAYS = 7
SEED = 42

OFFTAKE = list(rd.OFFTAKE_FILES)
SUPPLY = [
    "Blinkit PO Dump.csv",
    "Zepto PO Dump.csv", "Zepto GRN Dump.csv", "Zepto Inventory Dump.csv",
    "Instamart PO Dump.csv", "Instamart GRN Dump.csv", "Instamart Inventory Dump.csv",
]
CATEGORY_SIZE = "QC_Category_Size.csv"
ALL_FILES = OFFTAKE + SUPPLY + [CATEGORY_SIZE]
GENERATOR_SKIP_REASON = "raw files not found in data/ (they are kept out of Git)"
# These tests check the old layout file by file (generate(layout="old")), so they need the old
# offtake files as the real day. tests/generator/test_client_layout.py checks the client layout.
HAS_ALL = rd.HAS_DATA and rd.OLD_LAYOUT and all((rd.DATA_DIR / n).exists() for n in SUPPLY)


def run_generator(out_dir, days=DAYS, seed=SEED):
    from pipeline import generator  # does not exist yet: the tests fail here first
    generator.generate(start=START, days=days, seed=seed, data_dir=rd.DATA_DIR, out_dir=out_dir, layout="old")
    return Path(out_dir)


@functools.lru_cache(maxsize=1)
def generated_dir():
    """One 7 day run, shared by all generator tests."""
    return run_generator(tempfile.mkdtemp(prefix="huft_gen_"))


def day_dirs():
    root = generated_dir()
    return sorted(p for p in root.iterdir() if p.is_dir())


def day_dir(n):
    """n = 1 for 1 Oct."""
    return day_dirs()[n - 1]


def read(day, name, **kw):
    return pd.read_csv(day_dir(day) / name, low_memory=False, **kw)


def real(name, **kw):
    return pd.read_csv(rd.DATA_DIR / name, low_memory=False, **kw)


def real_columns(name):
    return list(pd.read_csv(rd.DATA_DIR / name, nrows=0).columns)

INDENT = "B2B Indent Fill Rate - All Platforms.xlsx"
INDENT_SHEET = "B2B Fill Rate"
REAL_SCORECARD = "Blinkit PO Fill Rate Scorecard - 19 Oct 2026.csv"


def scorecard_name(day_folder):
    """Weekly Blinkit scorecard, written on Mondays, named like the real file."""
    import datetime as dt
    d = dt.date.fromisoformat(day_folder.name)
    return f"Blinkit PO Fill Rate Scorecard - {d:%d %b %Y}.csv"


def read_indent(n):
    return pd.read_excel(day_dir(n) / INDENT, sheet_name=INDENT_SHEET, dtype=str)


def blinkit_full_number(sci):
    """Blinkit PO numbers are written like 5.19256E+13 in the PO dump, and in full elsewhere."""
    return str(int(round(float(sci))))
