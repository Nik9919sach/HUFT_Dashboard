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


def same(a, b, path="", rel=1e-9, abs_=1e-6):
    """Exact for text, flags and counts; money and percentages within float rounding noise."""
    if isinstance(a, bool) or isinstance(b, bool):
        assert a is b or a == b, f"{path}: {a!r} != {b!r}"
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        assert math.isclose(a, b, rel_tol=rel, abs_tol=abs_), f"{path}: {a!r} != {b!r}"
    elif isinstance(a, dict) and isinstance(b, dict):
        assert set(a) == set(b), f"{path}: keys differ {sorted(set(a) ^ set(b))}"
        for k in a:
            same(a[k], b[k], f"{path}.{k}", rel, abs_)
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), f"{path}: {len(a)} items != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{path}[{i}]", rel, abs_)
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"
