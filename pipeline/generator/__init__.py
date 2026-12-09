"""Synthetic HUFT quick commerce data, built from the real 1 Oct files.

    from pipeline import generator
    generator.generate(start="2026-10-01", days=7, seed=42, data_dir="data", out_dir="data/generated")

See docs/data-generator-plan.md. The tests in tests/generator/ define what correct means.
"""
from .engine import generate  # noqa: F401
