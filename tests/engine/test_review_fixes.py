"""Regression tests for the final review findings.

C1  a recognised file the pipeline cannot read must never be loaded as is
C2  a corrected Excel re-upload must replace rows, not double them
I1  a crash mid-run must not leave the dashboard numbers stale
I2  within one run, the later-modified file wins
I3  file names Windows forbids still load
I4  summary files are replaced in one step, never left half-written
"""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import pandas as pd

from engine.ledger import Ledger
from engine.loader import install
from engine.runner import run_once
from engine.sources import SourceFile
from pipeline import load, summaries
from tests.test_inbox_sales import OFFTAKE_HEADERS, offtake_row, write_csv

NOW = datetime(2026, 12, 10, 7, 0)
LATER = datetime(2026, 12, 11, 7, 0)
ZEPTO_PO = ["PO No.", "PO Date", "Status", "Del Location", "Line No", "SKU Code", "Qty", "Landing Cost"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data, self.incoming = root / "data", root / "incoming"
        self.data.mkdir()
        self.incoming.mkdir()

    def tearDown(self):
        self.tmp.cleanup()


class TestLoaderNormalises(Base):
    """C1"""

    def test_padded_headers_sales_installs_readable(self):
        p = self.incoming / "sales.csv"
        pd.DataFrame([offtake_row()]).rename(columns=lambda c: f" {c} ").to_csv(p, index=False)
        install(p, "sales", p.name, self.data, NOW)
        self.assertEqual(len(load.load_all_offtake(self.data)), 1)

    def test_xlsx_for_csv_snapshot_is_converted(self):
        p = self.incoming / "zepto po.xlsx"
        pd.DataFrame([dict.fromkeys(ZEPTO_PO, "1")]).to_excel(p, index=False)
        got = install(p, "zepto_po", p.name, self.data, NOW)
        self.assertEqual(got.name, "Zepto PO Dump.csv")
        self.assertEqual(list(pd.read_csv(got, dtype=str).columns), ZEPTO_PO)

    def test_csv_for_b2b_indent_is_converted_to_xlsx(self):
        cols = ["Indent Number", "Invoice/Dispatch Date", "Partner", "SKU Code", "Delivered Qty.", "Indent Status"]
        p = self.incoming / "indent.csv"
        pd.DataFrame([dict.fromkeys(cols, "1")]).to_csv(p, index=False)
        got = install(p, "b2b_indent", p.name, self.data, NOW)
        self.assertEqual(got.suffix, ".xlsx")
        self.assertEqual(list(pd.read_excel(got, dtype=str).columns), cols)

    def test_cp1252_csv_is_saved_as_utf8(self):
        p = self.incoming / "cities.csv"
        p.write_bytes("City,State\nBéngaluru,Karnataka\n".encode("cp1252"))
        got = install(p, "city_state_master", p.name, self.data, NOW)
        self.assertEqual(pd.read_csv(got, dtype=str)["City"].tolist(), ["Béngaluru"])


class TestExcelDatesDoNotDouble(Base):
    """C2"""

    def test_excel_style_date_replaces_same_row(self):
        write_csv(self.data / "QC_Offtake_Fact_Zepto.csv", [offtake_row(qty=5)])
        write_csv(self.data / "inbox" / "sales" / "0001__fix.csv", [offtake_row(date="2026-10-01 00:00:00", qty=7)])
        got = load.load_all_offtake(self.data)
        self.assertEqual(len(got), 1)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 7.0)

    def test_excel_reupload_through_install_replaces(self):
        write_csv(self.data / "QC_Offtake_Fact_Zepto.csv", [offtake_row(qty=5)])
        p = self.incoming / "fix.xlsx"
        row = offtake_row(qty=7)
        row["Date"] = datetime(2026, 10, 1)        # a real Excel date cell
        pd.DataFrame([row], columns=OFFTAKE_HEADERS).to_excel(p, index=False)
        install(p, "sales", p.name, self.data, NOW)
        got = load.load_all_offtake(self.data)
        self.assertEqual(len(got), 1)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 7.0)

    def test_category_size_excel_date_replaces(self):
        cols = ["Platform", "Date", "City", "Category", "Est. Category Size", "Est. Category Size (SP)"]
        base = {"Platform": "Zepto", "Date": "2026-10-01", "City": "Delhi", "Category": "Dog Food",
                "Est. Category Size": "100", "Est. Category Size (SP)": "80"}
        write_csv(self.data / "QC_Category_Size.csv", [base], cols)
        write_csv(self.data / "inbox" / "category_size" / "0001__a.csv", [dict(base, Date="2026-10-01 00:00:00")], cols)
        self.assertEqual(len(load.load_category_size(self.data)), 1)


class ListSource:
    """A source with a fixed file list; content per file id."""

    def __init__(self, files, content, crash_on=None):
        self.files, self.content, self.crash_on = files, content, crash_on

    def list_files(self):
        return list(self.files)

    def download(self, file, dest):
        if file.file_id == self.crash_on:
            raise KeyboardInterrupt("power cut")
        Path(dest).write_bytes(self.content[file.file_id])


def sales_bytes(qty, pid="P1"):
    return pd.DataFrame([offtake_row(qty=qty, pid=pid)], columns=OFFTAKE_HEADERS).to_csv(index=False).encode("utf-8")


class TestRunner(Base):
    def setUp(self):
        super().setUp()
        self.led = Ledger(":memory:")
        self.fid = self.led.add_folder("drive", "x", "Drive")
        self.builds = []

    def run_with(self, source, now=NOW):
        return run_once(now=now, ledger=self.led, make_source=lambda f: source, data_dir=self.data,
                        out_dir=self.data / "out", build_fn=lambda d, o: self.builds.append(d))

    def test_crash_mid_run_still_rebuilds_next_run(self):
        """I1"""
        files = [SourceFile("a", "a.csv", "2026-12-10T01:00:00Z", "ca", 1),
                 SourceFile("b", "b.csv", "2026-12-10T02:00:00Z", "cb", 1)]
        source = ListSource(files, {"a": sales_bytes(5), "b": sales_bytes(6, "P2")}, crash_on="b")
        with self.assertRaises(KeyboardInterrupt):
            self.run_with(source)
        self.assertEqual(self.builds, [])
        report = self.run_with(ListSource(files[:1], source.content), LATER)
        self.assertTrue(report.rebuilt)

    def test_later_modified_file_wins_within_one_run(self):
        """I2: Drive 'keep both' gives two ids with the same name; the newer must win."""
        files = [SourceFile("new", "sales.csv", "2026-12-10T05:00:00Z", "c2", 1),
                 SourceFile("old", "sales.csv", "2026-12-10T01:00:00Z", "c1", 1)]
        self.run_with(ListSource(files, {"new": sales_bytes(7), "old": sales_bytes(5)}))
        got = load.load_all_offtake(self.data)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 7.0)

    def test_windows_forbidden_name_loads(self):
        """I3"""
        files = [SourceFile("a", 'Sales 01:10 "final"?.csv', "2026-12-10T01:00:00Z", "ca", 1)]
        report = self.run_with(ListSource(files, {"a": sales_bytes(5)}))
        self.assertEqual(report.loaded, 1, self.led.files_view())
        names = [p.name for p in (self.data / "inbox" / "sales").iterdir()]
        self.assertEqual(len(names), 1)
        self.assertFalse(any(ch in names[0] for ch in ':"?*<>|'))
        self.assertEqual(self.led.files_view()["loaded"][0]["name"], 'Sales 01:10 "final"?.csv')


class TestAtomicSummaries(Base):
    """I4"""

    def test_failed_write_leaves_old_summary_whole(self):
        path = self.data / "sales.json"
        frame = pd.DataFrame({"date": ["2026-10-01"], "platform": ["Zepto"], "city": ["Delhi"], "units": [1.0]})
        summaries.write_summary_json(frame, path)
        before = path.read_bytes()
        real = Path.write_text

        def half_then_fail(self, text, *a, **k):
            real(self, text[: len(text) // 2], *a, **k)
            raise OSError("disk full")

        with mock.patch.object(Path, "write_text", half_then_fail):
            with self.assertRaises(OSError):
                summaries.write_summary_json(frame.assign(units=[2.0]), path)
        self.assertEqual(path.read_bytes(), before)
        json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
