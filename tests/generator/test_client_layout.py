"""Test data in the client's layout (Dec 2026): one sales file a day in place of the four offtake
files, the product master and the category size file. The numbers are the old layout's numbers.
"""
import functools
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline import client_format as cf
from pipeline import load
from tests import real_data as rd
from tests.generator import gen_fixture as g

DAYS = 3
OLD_SALES_SIDE = set(g.OFFTAKE) | {load.PRODUCT_MASTER, g.CATEGORY_SIZE}


@functools.lru_cache(maxsize=1)
def client_dir():
    """Three days, same seed as the old-layout run, HUFT rows only except day 2 (every brand)."""
    from pipeline import generator
    out = tempfile.mkdtemp(prefix="huft_gen_client_")
    generator.generate(start=g.START, days=DAYS, seed=g.SEED, data_dir=rd.DATA_DIR, out_dir=out,
                       huft_only=True, full_days=(2,))
    return Path(out)


def client_day(n):
    return sorted(p for p in client_dir().iterdir() if p.is_dir())[n - 1]


def totals(frame):
    return frame.groupby("platform")[["gmv", "net_sales", "units"]].sum().round(2).to_dict()


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestClientLayout(unittest.TestCase):
    def test_each_day_has_one_sales_file_and_no_old_sales_files(self):
        for n in range(1, DAYS + 1):
            names = {p.name for p in client_day(n).iterdir()}
            self.assertIn(cf.CLIENT_SALES_FILE, names)
            self.assertEqual(names & OLD_SALES_SIDE, set(), f"day {n}")
            for supply in g.SUPPLY:
                self.assertIn(supply, names, f"day {n}")

    def test_columns_are_the_clients_columns_in_order(self):
        for n in range(1, DAYS + 1):
            got = list(pd.read_csv(client_day(n) / cf.CLIENT_SALES_FILE, nrows=0).columns)
            self.assertEqual(got, cf.CLIENT_COLUMNS)

    def test_huft_only_days_keep_only_rows_with_an_item_id(self):
        for n, full in [(1, False), (2, True), (3, False)]:
            frame = cf.read(client_day(n) / cf.CLIENT_SALES_FILE, usecols=["Item ID", "Date"])
            self.assertEqual(set(frame["Date"]), {f"2026-10-0{n}"})
            has_other = (frame["Item ID"].str.strip() == "").any()
            self.assertEqual(has_other, full, f"day {n}")

    def test_same_huft_numbers_as_the_old_layout_each_day(self):
        for n in range(1, DAYS + 1):
            new = load.load_huft_offtake(client_day(n))
            old = load.load_huft_offtake(g.day_dir(n))
            self.assertEqual(len(new), len(old), f"day {n}")
            self.assertEqual(totals(new), totals(old), f"day {n}")

    def test_converting_the_old_layout_gives_the_same_files(self):
        from scripts import convert_to_client_format as cv
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "old"
            for n in range(1, DAYS + 1):          # the first three days of the old-layout run
                day = g.day_dir(n)
                (src / day.name).mkdir(parents=True)
                for p in day.iterdir():
                    (src / day.name / p.name).symlink_to(p)
            cv.main(["--src", str(src), "--dst", str(Path(tmp) / "new"), "--masters", str(rd.DATA_DIR),
                     "--full-days", "0"])
            for n in (1, 3):                       # HUFT-only days in both
                a = cf.read(Path(tmp) / "new" / g.day_dir(n).name / cf.CLIENT_SALES_FILE)
                b = cf.read(client_day(n) / cf.CLIENT_SALES_FILE)
                self.assertTrue(a.equals(b), f"day {n}")


if __name__ == "__main__":
    unittest.main()
