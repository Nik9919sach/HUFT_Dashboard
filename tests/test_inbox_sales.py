"""Files the Drive engine drops into data/inbox/ are read by the pipeline.

Sales and category size arrive every day, so new files add to what is there.
A later row with the same key replaces the earlier one (a corrected re-upload),
so numbers are never counted twice.
"""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline import build, load
from tests import real_data as rd

OFFTAKE_HEADERS = [
    "Platform", "Date", "City", "Category", "Product ID", "Offtake (MRP)", "Offtake (SP)",
    "Offtake (Qty)", "Est. Category Share", "Est. Category Share (SP)", "Wt. OSA %", "Avg. OSA %",
    "DS Listing %", "Wt. OSA % in LS", "Avg. OSA % in LS", "Wt. Discount %", "MRP", "Selling Price",
]


def offtake_row(platform="Zepto", date="2026-10-01", city="Delhi", category="Dog Food", pid="P1", qty=5):
    row = dict.fromkeys(OFFTAKE_HEADERS, "1")
    row.update({"Platform": platform, "Date": date, "City": city, "Category": category,
                "Product ID": pid, "Offtake (Qty)": str(qty)})
    return row


def write_csv(path, rows, headers=OFFTAKE_HEADERS):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=headers).to_csv(path, index=False)


class TestInboxSales(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.inbox = self.data / "inbox" / "sales"

    def tearDown(self):
        self.tmp.cleanup()

    def test_inbox_file_adds_new_date(self):
        write_csv(self.data / "QC_Offtake_Fact_Zepto.csv", [offtake_row(date="2026-10-01")])
        write_csv(self.inbox / "0001__day2.csv", [offtake_row(date="2026-10-02")])
        got = load.load_all_offtake(self.data)
        self.assertEqual(sorted(got["Date"]), ["2026-10-01", "2026-10-02"])

    def test_same_key_later_file_replaces_earlier(self):
        write_csv(self.data / "QC_Offtake_Fact_Zepto.csv", [offtake_row(qty=5)])
        write_csv(self.inbox / "0001__fix.csv", [offtake_row(qty=7)])
        got = load.load_all_offtake(self.data)
        self.assertEqual(len(got), 1)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 7.0)

    def test_inbox_files_read_in_name_order(self):
        write_csv(self.inbox / "0002__second.csv", [offtake_row(qty=9)])
        write_csv(self.inbox / "0001__first.csv", [offtake_row(qty=3)])
        got = load.load_all_offtake(self.data)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 9.0)

    def test_blinkit_two_base_files_both_kept(self):
        write_csv(self.data / "QC_Offtake_Fact_Blinkit_Dog.csv",
                  [offtake_row(platform="Blinkit", category="Dog Food", pid="D1")])
        write_csv(self.data / "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
                  [offtake_row(platform="Blinkit", category="Cat Food", pid="C1")])
        got = load.load_all_offtake(self.data)
        self.assertEqual(sorted(got["Product ID"]), ["C1", "D1"])

    def test_missing_base_files_with_inbox_only(self):
        write_csv(self.inbox / "0001__a.csv", [offtake_row()])
        self.assertEqual(len(load.load_all_offtake(self.data)), 1)

    def test_category_size_inbox_adds_and_replaces(self):
        headers = ["Platform", "Date", "City", "Category", "Est. Category Size", "Est. Category Size (SP)"]
        base = {"Platform": "Zepto", "Date": "2026-10-01", "City": "Delhi", "Category": "Dog Food",
                "Est. Category Size": "100", "Est. Category Size (SP)": "80"}
        write_csv(self.data / "QC_Category_Size.csv", [base], headers)
        write_csv(self.data / "inbox" / "category_size" / "0001__a.csv",
                  [dict(base, **{"Est. Category Size (SP)": "90"}), dict(base, Date="2026-10-02")], headers)
        got = load.load_category_size(self.data)
        self.assertEqual(len(got), 2)
        day1 = got[got["Date"] == "2026-10-01"]
        self.assertEqual(float(day1["Est. Category Size (SP)"].iloc[0]), 90.0)


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestRealDataUnchanged(unittest.TestCase):
    def test_no_inbox_keeps_every_real_row(self):
        names = [n for n in rd.OFFTAKE_FILES if (rd.DATA_DIR / n).exists()]
        if rd.CLIENT_LAYOUT:
            names.append(rd.CLIENT_SALES_FILE)
        frames = [pd.read_csv(rd.DATA_DIR / n, usecols=list(load.KEEP_COLUMNS), dtype=str) for n in names]
        keys = pd.concat(frames)[["Platform", "Date", "City", "Category", "Product ID"]].drop_duplicates()
        self.assertEqual(len(load.load_all_offtake(rd.DATA_DIR)), len(keys))


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestBuildAcceptsPaths(unittest.TestCase):
    def test_build_writes_into_given_folder(self):
        with tempfile.TemporaryDirectory() as out:
            build.build(rd.DATA_DIR, Path(out))
            sales = json.loads((Path(out) / "sales.json").read_text(encoding="utf-8"))
            self.assertTrue(sales)


if __name__ == "__main__":
    unittest.main()
