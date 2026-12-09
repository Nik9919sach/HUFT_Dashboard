"""The engine tells which report a file is from its header row alone."""
import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from engine.headers import read_headers
from engine.signatures import CANONICAL, REPORT_TYPES, recognise

HEADERS = json.loads((Path(__file__).parent / "headers.json").read_text(encoding="utf-8"))


class TestRecognise(unittest.TestCase):
    def test_every_recorded_real_header_maps_to_expected_type(self):
        for name, item in HEADERS.items():
            with self.subTest(file=name):
                got = recognise(item["columns"])
                self.assertEqual(got.status, "ok", got)
                self.assertEqual(got.report_type, item["expected"])

    def test_category_share_file_is_not_taken_for_sales(self):
        cols = HEADERS["QC Category Offtake & Share - All Platforms.csv"]["columns"]
        self.assertEqual(recognise(cols).report_type, "category_offtake_share")
        self.assertIn("sales", recognise(cols).candidates)

    def test_unknown_headers_give_none(self):
        got = recognise(["a", "b"])
        self.assertEqual((got.status, got.report_type, got.candidates), ("none", None, ()))

    def test_two_equal_matches_are_ambiguous(self):
        types = {"one": frozenset({"a", "b"}), "two": frozenset({"b", "c"})}
        got = recognise(["a", "b", "c"], types=types)
        self.assertEqual(got.status, "ambiguous")
        self.assertIsNone(got.report_type)
        self.assertEqual(set(got.candidates), {"one", "two"})

    def test_extra_columns_still_match(self):
        cols = HEADERS["QC_Offtake_Fact_Zepto.csv"]["columns"] + ["New Col"]
        self.assertEqual(recognise(cols).report_type, "sales")

    def test_missing_required_column_does_not_match(self):
        cols = [c for c in HEADERS["Zepto PO Dump.csv"]["columns"] if c != "Qty"]
        self.assertNotEqual(recognise(cols).report_type, "zepto_po")

    def test_every_type_has_a_place_to_go(self):
        for name in REPORT_TYPES:
            with self.subTest(type=name):
                self.assertTrue(name in CANONICAL or name in {"sales", "category_size", "category_offtake_share",
                                                              "blinkit_scorecard"})


class TestReadHeaders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bom_and_padding_stripped(self):
        p = self.dir / "a.csv"
        p.write_bytes("﻿Platform , Date\n1,2\n".encode("utf-8"))
        self.assertEqual(read_headers(p), ["Platform", "Date"])

    def test_empty_file_raises(self):
        p = self.dir / "empty.csv"
        p.write_bytes(b"")
        with self.assertRaises(ValueError):
            read_headers(p)

    def test_header_only_file_returns_headers(self):
        p = self.dir / "h.csv"
        p.write_text("City,State\n", encoding="utf-8")
        self.assertEqual(read_headers(p), ["City", "State"])

    def test_xlsx_headers(self):
        p = self.dir / "b2b.xlsx"
        wb = Workbook()
        wb.active.append(HEADERS["B2B Indent Fill Rate - All Platforms.xlsx"]["columns"])
        wb.active.append(["x"] * 3)
        wb.save(p)
        self.assertEqual(recognise(read_headers(p)).report_type, "b2b_indent")

    def test_unsupported_extension_raises(self):
        p = self.dir / "a.txt"
        p.write_text("City,State\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            read_headers(p)


if __name__ == "__main__":
    unittest.main()
