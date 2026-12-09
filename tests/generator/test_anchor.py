"""Rules 5 and 6: 1 Oct is the frozen real day, and HUFT rows stay HUFT rows."""
import hashlib
import unittest

import pandas as pd

from pipeline import load
from tests import real_data as rd
from tests.generator import gen_fixture as g


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestAnchor(unittest.TestCase):
    def test_day_one_offtake_files_are_the_real_files_byte_for_byte(self):
        for name in g.OFFTAKE:
            self.assertEqual(sha(g.day_dir(1) / name), sha(rd.DATA_DIR / name), name)

    def test_day_one_still_gives_the_frozen_check_numbers(self):
        # Unit totals from CLAUDE.md section 7 and the 68,535 HUFT rows.
        huft = load.load_huft_offtake(g.day_dir(1)) if (g.day_dir(1) / load.PRODUCT_MASTER).exists() \
            else None
        self.assertIsNotNone(huft, "each day folder must also carry QC_Product_Master.csv")
        self.assertEqual(len(huft), 68535)
        units = huft.groupby("platform")["units"].sum().to_dict()
        self.assertEqual(units, {"Blinkit": 18315.0, "Zepto": 2978.0, "Instamart": 1293.0})

    def test_every_day_has_the_same_huft_sku_list_as_the_product_master(self):
        keys = load.huft_product_keys(rd.DATA_DIR)
        master = {tuple(r) for r in keys[["Platform", "Product ID"]].itertuples(index=False)}
        for n in range(1, 8):
            huft = load.load_huft_offtake(g.day_dir(n))
            got = {tuple(r) for r in huft[["platform", "product_id"]].drop_duplicates().itertuples(index=False)}
            self.assertTrue(got <= master, f"day {n}: SKUs outside the master")

    def test_row_count_per_day_stays_close_to_the_real_day(self):
        # Same city x product grid every day, so about the same number of rows.
        real_rows = len(load.load_all_offtake(rd.DATA_DIR))
        for n in range(2, 8):
            rows = len(load.load_all_offtake(g.day_dir(n)))
            self.assertLess(abs(rows - real_rows) / real_rows, 0.05, f"day {n}: {rows} rows")

    def test_product_master_is_copied_unchanged_each_day(self):
        for n in range(1, 8):
            self.assertEqual(sha(g.day_dir(n) / load.PRODUCT_MASTER), sha(rd.DATA_DIR / load.PRODUCT_MASTER))


if __name__ == "__main__":
    unittest.main()
