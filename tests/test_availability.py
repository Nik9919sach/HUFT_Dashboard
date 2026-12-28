"""Availability: weighted OSA and dark store listing.

Rules from HUFT_SKUJurney_Dashboard_Final.xlsx (Dashboard C27:E28):
- Weighted OSA: Gobble Cube weighted OSA, weighted by units sold, rows with an OSA value only.
- Dark store listing: plain average of DS listing over every row that has a value,
  including cities where nothing sold.
"""
import unittest

import pandas as pd

from pipeline import formulas as f
from pipeline import load
from tests import real_data as rd

# Excel Dashboard sheet, SKU 3 (Fresh dog food 300 g), all cities. Values as fractions.
EXCEL_SKU3 = {
    "Zepto": {"osa": 0.80723703703703709, "listing": 0.47453478260869575},
    "Instamart": {"osa": 0.82822074468085105, "listing": 0.72829999999999995},
    "Blinkit": {"osa": 0.87772085405706091, "listing": 0.89161921786833864},
}


class TestListing(unittest.TestCase):
    def test_listing_is_plain_average_of_rows_with_a_value(self):
        table = pd.DataFrame({"units": [5, 0, 2], "ds_listing_pct": [100.0, 40.0, None]})
        # (100 + 40) / 2. The zero-unit row counts; the blank row does not.
        self.assertAlmostEqual(f.dark_store_listing(table), 70.0)

    def test_listing_is_none_when_no_values(self):
        table = pd.DataFrame({"units": [1], "ds_listing_pct": [None]})
        self.assertIsNone(f.dark_store_listing(table))


class TestWeightedOsaSkipsBlanks(unittest.TestCase):
    def test_rows_without_osa_carry_no_weight(self):
        table = pd.DataFrame({"units": [3, 7], "wt_osa_pct": [50.0, None]})
        self.assertAlmostEqual(f.weighted_osa(table), 50.0)


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestAvailabilityMatchesExcel(unittest.TestCase):
    # OSA to 0.01 points: the Excel used rounded inputs, the client file has full decimals.
    @classmethod
    def setUpClass(cls):
        master = load.read_master(rd.DATA_DIR)
        lists = pd.read_excel(rd.EXCEL_FILE, sheet_name="Lists", nrows=5, dtype=str)
        cls.rows = {}
        for platform, column in [("Zepto", "Zepto item ID"), ("Instamart", "Instamart item ID"),
                                 ("Blinkit", "Blinkit item ID")]:
            item = str(lists.loc[2, column]).split(".")[0].lower()
            ids = master[(master["Platform"] == platform)
                         & (master["Item ID"].fillna("").str.split(".").str[0].str.lower() == item)]["Product ID"]
            df = rd.huft_offtake()
            cls.rows[platform] = df[(df["platform"] == platform) & df["product_id"].isin(set(ids))]

    def test_weighted_osa_matches_excel_for_sku_3(self):
        for platform, want in EXCEL_SKU3.items():
            with self.subTest(platform=platform):
                self.assertAlmostEqual(f.weighted_osa(self.rows[platform]) / 100, want["osa"], places=4)

    def test_out_of_stock_rate_is_100_minus_excel_osa_for_sku_3(self):
        for platform, want in EXCEL_SKU3.items():
            with self.subTest(platform=platform):
                got = f.out_of_stock_pct(f.weighted_osa(self.rows[platform]))
                self.assertAlmostEqual(got / 100, 1 - want["osa"], places=4)

    def test_dark_store_listing_matches_excel_for_sku_3(self):
        for platform, want in EXCEL_SKU3.items():
            with self.subTest(platform=platform):
                self.assertAlmostEqual(f.dark_store_listing(self.rows[platform]) / 100, want["listing"], places=5)


if __name__ == "__main__":
    unittest.main()
