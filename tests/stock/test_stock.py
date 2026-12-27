"""Stock in hand (pipeline/stock.py) and the engine's daily copies of stock files (engine/loader.py)."""
import datetime
import gzip
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from engine import loader, signatures
from pipeline import stock
from pipeline.generator import supply as gs
from tests.stock import fixtures as fx

NOW = datetime.datetime(2026, 12, 27, 10, 0, 0)


def zepto_inv(rows):
    return pd.DataFrame(rows, columns=["City", "SKU Name", "SKU Code", "EAN", "Units"])


def blinkit_inv(rows):
    return pd.DataFrame(rows, columns=["facility_id", "facility_name", "city", "item_id", "upc", "item_name",
                                       "sellable_quantity", "open_po_quantity"])


class TestRecognise(unittest.TestCase):
    def test_blinkit_stock_file_is_its_own_type(self):
        cols = gs.BLINKIT_STOCK_COLUMNS
        self.assertEqual(signatures.recognise(cols).report_type, "blinkit_inventory")
        self.assertIn("blinkit_inventory", signatures.STOCK)


class TestInstallKeepsADayCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, frame, day_name):
        src = self.d / "src.csv"
        frame.to_csv(src, index=False)
        loader.install(src, "zepto_inventory", day_name, self.d / "data", NOW)

    def test_day_from_folder_name_and_snapshot_kept(self):
        self.put("z", zepto_inv([["PUNE", "A", "a1", "1", "5"]]), "2026-10-05/Zepto Inventory Dump.csv")
        self.put("z", zepto_inv([["PUNE", "A", "a1", "1", "7"]]), "2026-10-06/Zepto Inventory Dump.csv")
        days = sorted(p.name for p in (self.d / "data/inbox/stock/zepto_inventory").iterdir())
        self.assertEqual(days, ["2026-10-05.csv.gz", "2026-10-06.csv.gz"])
        snap = pd.read_csv(self.d / "data" / "Zepto Inventory Dump.csv")
        self.assertEqual(int(snap["Units"].iloc[0]), 7)

    def test_same_day_again_replaces_and_no_day_uses_load_day(self):
        self.put("z", zepto_inv([["PUNE", "A", "a1", "1", "5"]]), "2026-10-05/Zepto Inventory Dump.csv")
        self.put("z", zepto_inv([["PUNE", "A", "a1", "1", "9"]]), "2026-10-05/Zepto Inventory Dump.csv")
        self.put("z", zepto_inv([["PUNE", "A", "a1", "1", "1"]]), "Zepto Inventory Dump.csv")
        folder = self.d / "data/inbox/stock/zepto_inventory"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["2026-10-05.csv.gz", "2026-12-27.csv.gz"])
        with gzip.open(folder / "2026-10-05.csv.gz", "rt") as fh:
            self.assertEqual(int(pd.read_csv(fh)["Units"].iloc[0]), 9)


class TestStockSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        fx.write_city_map(self.d)

    def tearDown(self):
        self.tmp.cleanup()

    def day_file(self, rtype, day, frame):
        p = self.d / "inbox" / "stock" / rtype / f"{day}.csv.gz"
        p.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(p, index=False, compression="gzip")

    def test_daily_files_one_row_per_day_platform_city(self):
        self.day_file("blinkit_inventory", "2026-10-05", blinkit_inv([
            ["1", "Farukhnagar F3 - Feeder Warehouse", "Gurgaon", "11", "8", "A", "10", "4"],
            ["1", "Farukhnagar F3 - Feeder Warehouse", "Gurgaon", "12", "8", "B", "0", "6"],
            ["2", "Pune P2 - Feeder Warehouse", "Pune", "11", "8", "A", "5", "0"],
        ]))
        self.day_file("zepto_inventory", "2026-10-05", zepto_inv([
            ["PUNE", "A", "a1", "1", "3"], ["Vadodra", "A", "a1", "1", "0"]]))
        s = stock.build_stock_summary(self.d, "2026-10-09")
        got = {(r.platform, r.city): (r.date, r.stock_units, r.stock_lines, r.oos_lines, r.open_po_units, r.warehouses)
               for r in s.itertuples()}
        self.assertEqual(got[("Blinkit", "Gurugram")], ("2026-10-05", 10, 2, 1, 10, 1))
        self.assertEqual(got[("Blinkit", "Pune")], ("2026-10-05", 5, 1, 0, 0, 1))
        self.assertEqual(got[("Zepto", "Pune")], ("2026-10-05", 3, 1, 0, 0, 1))
        self.assertEqual(got[("Zepto", "Vadodara")][3], 1)        # Zepto's spelling fixed, no stock

    def test_snapshot_goes_on_the_latest_sales_day(self):
        zepto_inv([["PUNE", "A", "a1", "1", "3"]]).to_csv(self.d / "Zepto Inventory Dump.csv", index=False)
        s = stock.build_stock_summary(self.d, "2026-10-01")
        self.assertEqual(s["date"].tolist(), ["2026-10-01"])


class TestMadeUpBlinkitStock(unittest.TestCase):
    def test_weighted_step_keeps_units_and_never_goes_below_zero(self):
        rng = np.random.default_rng(1)
        units = np.array([5, 0, 20], dtype=np.int64)
        w = np.array([1.0, 1.0, 2.0])
        out = gs.step_stock_weighted(units, 10, 12, w, rng)
        self.assertEqual(int(out.sum()), 25 + 10 - 12)
        self.assertTrue((out >= 0).all())
        out = gs.step_stock_weighted(out, 0, 1000, w, rng)         # sold more than the stock: shelf runs out
        self.assertEqual(int(out.sum()), 0)

    def test_template_has_one_row_per_warehouse_and_item(self):
        po = pd.DataFrame({"facility_name": ["A", "A", "B"], "item_id": ["1", "1", "1"], "upc": ["u"] * 3,
                           "name": ["n"] * 3, "units_ordered": ["4", "6", "2"]})
        cards = pd.DataFrame({"facility_name": ["A"], "facility_id": ["77"], "city": ["Pune"]})
        t = gs.blinkit_stock_template(po, cards)
        self.assertEqual(len(t), 2)
        self.assertEqual(t["weight"].tolist(), [10, 2])
        self.assertEqual(t["facility_id"].iloc[0], "77")
        self.assertEqual(t["city"].tolist(), ["Pune", "B"])
