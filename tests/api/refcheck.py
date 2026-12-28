"""Shared helpers for the reference tests: the real database built from site/summaries/, the
reference answers saved by tests/reference/make_reference.py, and a tolerant deep compare."""
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SUMMARIES = ROOT / "site" / "summaries"
REFERENCE = ROOT / "tests" / "reference" / "reference.json"
HAVE = SUMMARIES.joinpath("sales.json").exists() and REFERENCE.exists()
SKIP = pytest.mark.skipif(not HAVE, reason="needs site/summaries/ and tests/reference/reference.json (kept out of Git)")


def load_reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


# The reference holds the old page's answers. On 22 Dec 2026 Nikhil moved these to the Excel rules
# (CLAUDE.md section 9b) and dropped the estimate flags, so they are left out of the compare. The
# new rules have their own hand-worked tests in tests/api/test_metrics.py and tests/test_supply.py.
CHANGED_BY_EXCEL_CHECK = {"share_of_units_pct", "contribution_pct", "ds_listing_pct", "ds_listing_estimate",
                          "avg_days_dispatch_to_grn", "estimate"}


# The reference was saved when Monthly needed 3 months of data. Now it needs 1.
REFERENCE_MIN_MONTHS = 3


def by_sales(rows):
    """City rows in one fixed order. The old page ordered cities with equal sales by float noise."""
    return sorted(rows, key=lambda r: (-round(r["net_sales"], 2), r["city"]))


def same(a, b, path="", rel=1e-9, abs_=1e-6):
    """Exact for text, flags and counts; money and percentages within float rounding noise."""
    if isinstance(a, bool) or isinstance(b, bool):
        assert a is b or a == b, f"{path}: {a!r} != {b!r}"
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        assert math.isclose(a, b, rel_tol=rel, abs_tol=abs_), f"{path}: {a!r} != {b!r}"
    elif isinstance(a, dict) and isinstance(b, dict):
        a = {k: v for k, v in a.items() if k not in CHANGED_BY_EXCEL_CHECK}
        b = {k: v for k, v in b.items() if k not in CHANGED_BY_EXCEL_CHECK}
        assert set(a) == set(b), f"{path}: keys differ {sorted(set(a) ^ set(b))}"
        for k in a:
            same(a[k], b[k], f"{path}.{k}", rel, abs_)
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), f"{path}: {len(a)} items != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{path}[{i}]", rel, abs_)
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"
