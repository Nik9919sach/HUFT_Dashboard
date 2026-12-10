"""An accepted file goes where the pipeline reads it."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from engine.loader import LoadError, install
from tests.test_inbox_sales import offtake_row, write_csv

NOW = datetime(2026, 12, 9, 7, 0, 0)


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data, self.incoming = root / "data", root / "incoming"
        self.data.mkdir()
        self.incoming.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def sales_file(self, name="QC_Offtake_Fact_Zepto.csv", rows=None):
        p = self.incoming / name
        write_csv(p, rows if rows is not None else [offtake_row()])
        return p

    def test_sales_goes_to_inbox_in_install_order(self):
        made = [install(self.sales_file(f"{n}.csv"), "sales", f"{n}.csv", self.data, NOW) for n in ("c", "a", "b")]
        inbox = sorted((self.data / "inbox" / "sales").iterdir())
        self.assertEqual(inbox, made)
        self.assertTrue(all(p.name.endswith(n) for p, n in zip(inbox, ("c.csv.gz", "a.csv.gz", "b.csv.gz"))))

    def test_category_size_goes_to_its_inbox(self):
        p = self.incoming / "QC_Category_Size.csv"
        p.write_text("Platform,Date,City,Category,Est. Category Size,Est. Category Size (SP)\nZepto,2026-10-02,Delhi,Dog,1,1\n",
                     encoding="utf-8")
        got = install(p, "category_size", p.name, self.data, NOW)
        self.assertEqual(got.parent, self.data / "inbox" / "category_size")

    def test_dump_overwrites_canonical_and_archives_old(self):
        (self.data / "Zepto PO Dump.csv").write_text("old,file\n1,2\n", encoding="utf-8")
        new = self.incoming / "zepto po 9 dec.csv"
        new.write_text("new,file\n3,4\n", encoding="utf-8")
        got = install(new, "zepto_po", new.name, self.data, NOW)
        self.assertEqual(got, self.data / "Zepto PO Dump.csv")
        self.assertEqual(got.read_text(encoding="utf-8"), "new,file\n3,4\n")
        archived = list((self.data / "archive").iterdir())
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_text(encoding="utf-8"), "old,file\n1,2\n")

    def test_scorecards_keep_own_names(self):
        p = self.incoming / "Blinkit PO Fill Rate Scorecard - 2 Nov 2026.csv"
        p.write_text("po_number\n1\n", encoding="utf-8")
        self.assertEqual(install(p, "blinkit_scorecard", p.name, self.data, NOW), self.data / p.name)

    def test_zero_row_file_raises(self):
        p = self.incoming / "h.csv"
        p.write_text("City,State\n", encoding="utf-8")
        with self.assertRaises(LoadError) as ctx:
            install(p, "city_state_master", p.name, self.data, NOW)
        self.assertEqual(str(ctx.exception), "The file has headers but no rows.")

    def test_bad_numbers_raise_with_column_name(self):
        p = self.sales_file(rows=[offtake_row(qty="lots")])
        with self.assertRaises(LoadError) as ctx:
            install(p, "sales", p.name, self.data, NOW)
        self.assertIn("Offtake (Qty)", str(ctx.exception))
        self.assertFalse((self.data / "inbox" / "sales").exists() and any((self.data / "inbox" / "sales").iterdir()))

    def test_failed_install_leaves_existing_file_untouched(self):
        (self.data / "QC_City_State_Master.csv").write_text("City,State\nDelhi,Delhi\n", encoding="utf-8")
        p = self.incoming / "c.csv"
        p.write_text("City,State\n", encoding="utf-8")
        with self.assertRaises(LoadError):
            install(p, "city_state_master", p.name, self.data, NOW)
        self.assertEqual((self.data / "QC_City_State_Master.csv").read_text(encoding="utf-8"), "City,State\nDelhi,Delhi\n")
        self.assertFalse((self.data / "archive").exists())

    def test_dated_excel_file_is_saved_as_csv(self):
        import pandas as pd
        p = self.incoming / "sales.xlsx"
        pd.DataFrame([offtake_row()]).to_excel(p, index=False)
        got = install(p, "sales", p.name, self.data, NOW)
        self.assertTrue(got.name.endswith(".csv.gz"), got.name)
        self.assertEqual(pd.read_csv(got, dtype=str)["Product ID"].tolist(), ["P1"])

    def test_unknown_type_raises(self):
        with self.assertRaises(LoadError):
            install(self.sales_file(), "mystery", "x.csv", self.data, NOW)


if __name__ == "__main__":
    unittest.main()
