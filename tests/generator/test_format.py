"""Rules 1 to 3: every generated file looks exactly like the real file."""
import re
import unittest

import pandas as pd

from tests.generator import gen_fixture as g

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestFormat(unittest.TestCase):
    def test_seven_day_folders_are_written(self):
        names = [p.name for p in g.day_dirs()]
        self.assertEqual(names, [f"2026-10-0{d}" for d in range(1, 8)])

    def test_every_file_is_present_every_day(self):
        for day in g.day_dirs():
            for name in g.ALL_FILES:
                self.assertTrue((day / name).exists(), f"{day.name}/{name} missing")

    def test_columns_and_order_match_the_real_file(self):
        for n in range(1, 8):
            for name in g.ALL_FILES:
                got = list(pd.read_csv(g.day_dir(n) / name, nrows=0).columns)
                self.assertEqual(got, g.real_columns(name), f"day {n}: {name}")

    def test_offtake_dates_are_the_day_of_the_folder(self):
        for n in range(1, 8):
            for name in g.OFFTAKE:
                dates = set(g.read(n, name, usecols=["Date"])["Date"].astype(str).str.slice(0, 10))
                self.assertEqual(dates, {f"2026-10-0{n}"}, f"day {n}: {name}")

    def test_category_size_dates_are_the_day_of_the_folder(self):
        for n in range(1, 8):
            dates = set(g.read(n, g.CATEGORY_SIZE, usecols=["Date"])["Date"].astype(str).str.slice(0, 10))
            self.assertEqual(dates, {f"2026-10-0{n}"}, f"day {n}")

    def test_blinkit_po_date_format(self):
        pat = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \+0000 UTC$")
        df = g.read(7, "Blinkit PO Dump.csv")
        for col in ["order_date", "appointment_date", "expiry_date"]:
            bad = df[col].dropna().astype(str)[~df[col].dropna().astype(str).str.match(pat)]
            self.assertEqual(len(bad), 0, f"{col}: {bad.head(3).tolist()}")

    def test_zepto_po_date_format(self):
        pat = re.compile(r"^\d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2} (am|pm)$")
        df = g.read(7, "Zepto PO Dump.csv")
        for col in ["PO Date", "PO Expiry Date"]:
            s = df[col].dropna().astype(str)
            self.assertEqual(len(s[~s.str.match(pat)]), 0, col)

    def test_instamart_po_date_format(self):
        pat = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        df = g.read(7, "Instamart PO Dump.csv")
        for col in ["PoCreatedAt", "PoModifiedAt"]:
            s = df[col].dropna().astype(str)
            self.assertEqual(len(s[~s.str.match(pat)]), 0, col)

    def test_zepto_grn_date_format(self):
        s = g.read(7, "Zepto GRN Dump.csv")["GRN Date"].dropna().astype(str)
        self.assertEqual(len(s[~s.str.match(r"^\d{4}-\d{2}-\d{2}T00:00:00Z$")]), 0)

    def test_product_id_style_per_platform(self):
        blinkit = pd.concat([g.read(3, n, usecols=["Product ID"], dtype=str) for n in g.OFFTAKE[:2]])
        self.assertTrue(blinkit["Product ID"].str.fullmatch(r"\d+").all(), "Blinkit ids are whole numbers")
        zepto = g.read(3, "QC_Offtake_Fact_Zepto.csv", usecols=["Product ID"], dtype=str)
        self.assertTrue(zepto["Product ID"].str.match(UUID).all(), "Zepto ids are UUIDs")
        im = g.read(3, "QC_Offtake_Fact_Instamart.csv", usecols=["Product ID"], dtype=str)
        self.assertTrue(im["Product ID"].str.fullmatch(r"[A-Z0-9]{10}").all(), "Instamart ids are 10 characters")


if __name__ == "__main__":
    unittest.main()
