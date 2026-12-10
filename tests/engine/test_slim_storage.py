"""Daily files are stored small: the full originals stay in Google Drive.

A daily sales file keeps only HUFT's products (and any product the product master does not
know yet, so a new HUFT product is never lost) and only the columns the dashboard uses.
Daily files are stored compressed. The pipeline reads them as before.
"""
import gzip
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import pandas as pd

from engine.loader import install
from pipeline import load
from tests.test_inbox_sales import offtake_row, write_csv

NOW = datetime(2026, 12, 11, 7, 0, 0)
MASTER = ("Platform,Product ID,Brand,Product Title,Grammage,Item ID,Own Brand SKU (has Item ID)\n"
          "Zepto,H1,HUFT,Dog food,1kg,I1,Yes\n"
          "Zepto,C1,Other,Rival food,1kg,,No\n")


class TestSlimSales(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data, self.incoming = root / "data", root / "incoming"
        self.data.mkdir()
        self.incoming.mkdir()
        (self.data / load.PRODUCT_MASTER).write_text(MASTER, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def install_sales(self, rows):
        src = self.incoming / "QC_Offtake_Fact_Zepto.csv"
        write_csv(src, rows)
        return install(src, "sales", src.name, self.data, NOW)

    def stored(self, path):
        return pd.read_csv(path, dtype=str)

    def test_sales_stored_compressed(self):
        got = self.install_sales([offtake_row(pid="H1")])
        self.assertTrue(got.name.endswith(".csv.gz"), got.name)
        with gzip.open(got, "rt", encoding="utf-8") as f:
            self.assertTrue(f.readline().startswith("Platform,"))

    def test_sales_keeps_only_dashboard_columns(self):
        got = self.install_sales([offtake_row(pid="H1")])
        self.assertEqual(list(self.stored(got).columns), list(load.KEEP_COLUMNS))

    def test_sales_keeps_huft_and_unknown_products_only(self):
        got = self.install_sales([offtake_row(pid="H1"), offtake_row(pid="C1"), offtake_row(pid="NEW9")])
        self.assertEqual(sorted(self.stored(got)["Product ID"]), ["H1", "NEW9"])

    def test_sales_without_product_master_keeps_every_row(self):
        (self.data / load.PRODUCT_MASTER).unlink()
        got = self.install_sales([offtake_row(pid="H1"), offtake_row(pid="C1")])
        self.assertEqual(len(self.stored(got)), 2)

    def test_pipeline_reads_slim_sales_with_same_numbers(self):
        self.install_sales([offtake_row(pid="H1", qty=7), offtake_row(pid="C1", qty=99)])
        huft = load.load_huft_offtake(self.data)
        self.assertEqual(huft["units"].sum(), 7)

    def test_later_slim_file_still_replaces_same_key(self):
        self.install_sales([offtake_row(pid="H1", qty=7)])
        self.install_sales([offtake_row(pid="H1", qty=3)])
        self.assertEqual(load.load_huft_offtake(self.data)["units"].sum(), 3)

    def test_old_uncompressed_inbox_files_still_read(self):
        write_csv(self.data / "inbox" / "sales" / "20261201T070000_000000__old.csv", [offtake_row(pid="H1", date="2026-09-30", qty=2)])
        self.install_sales([offtake_row(pid="H1", qty=7)])
        self.assertEqual(load.load_huft_offtake(self.data)["units"].sum(), 9)


class TestSlimCategorySize(unittest.TestCase):
    def test_category_size_stored_compressed_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, src = Path(tmp) / "data", Path(tmp) / "QC_Category_Size.csv"
            data.mkdir()
            src.write_text("Platform,Date,City,Category,Est. Category Size,Est. Category Size (SP)\n"
                           "Zepto,2026-10-02,Delhi,Dog,5,6\n", encoding="utf-8")
            got = install(src, "category_size", src.name, data, NOW)
            self.assertTrue(got.name.endswith(".csv.gz"), got.name)
            sizes = load.load_category_size(data)
            self.assertEqual(sizes["Est. Category Size"].astype(float).sum(), 5)


if __name__ == "__main__":
    unittest.main()
