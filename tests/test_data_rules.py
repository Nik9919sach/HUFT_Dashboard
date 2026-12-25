"""Data rules from CLAUDE.md: stack the four offtake files, keep HUFT products only
(using the product master), and drop every column the page does not need.
"""
import unittest

import pandas as pd

from pipeline import load
from tests import real_data as rd

# The only columns allowed in the loaded HUFT table. Anything else, including any
# customer level column, must be dropped while loading.
ALLOWED_COLUMNS = {
    "platform",
    "date",
    "city",
    "category",
    "product_id",
    "gmv",
    "net_sales",
    "units",
    "wt_discount_pct",
    "wt_osa_pct",
    "ds_listing_pct",
}


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestLoading(unittest.TestCase):
    def test_four_offtake_files_stack_to_534113_rows(self):
        self.assertEqual(len(load.load_all_offtake(rd.DATA_DIR)), 534113)

    def test_huft_filter_keeps_68535_rows(self):
        self.assertEqual(len(rd.huft_offtake()), 68535)

    def test_only_allowed_columns_are_kept(self):
        extra = set(rd.huft_offtake().columns) - ALLOWED_COLUMNS
        self.assertEqual(extra, set(), f"columns that should have been dropped: {extra}")

    def test_every_row_is_a_huft_product_in_the_master(self):
        master = load.read_master(rd.DATA_DIR)   # the master file, or the client file's products
        own = master[master["Own Brand SKU (has Item ID)"].str.strip().str.lower() == "yes"]
        huft_keys = set(zip(own["Platform"], own["Product ID"]))
        df = rd.huft_offtake()
        loaded_keys = set(zip(df["platform"], df["product_id"].astype(str)))
        self.assertTrue(loaded_keys <= huft_keys, f"{len(loaded_keys - huft_keys)} non HUFT products loaded")

    def test_three_platforms_present(self):
        self.assertEqual(set(rd.huft_offtake()["platform"].unique()), {"Blinkit", "Zepto", "Instamart"})

    def test_money_and_units_are_numbers(self):
        df = rd.huft_offtake()
        for column in ["gmv", "net_sales", "units"]:
            with self.subTest(column=column):
                self.assertTrue(pd.api.types.is_numeric_dtype(df[column]))


if __name__ == "__main__":
    unittest.main()
