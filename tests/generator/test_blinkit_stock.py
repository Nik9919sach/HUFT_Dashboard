"""The made-up Blinkit stock file (27 Dec 2026). Blinkit sends no stock file yet, so the generator
writes one shaped like Instamart's (warehouse level). Needs the client's sales file in data/."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from engine import signatures
from pipeline import generator
from pipeline.generator import supply as gs
from tests import real_data as rd

HAS = rd.CLIENT_LAYOUT and (rd.DATA_DIR / "Blinkit PO Dump.csv").exists()
NAME = "Blinkit Inventory Dump.csv"


@unittest.skipUnless(HAS, rd.NO_DATA_REASON)
class TestBlinkitStockFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.full = generator.generate(start="2026-10-01", days=4, data_dir=rd.DATA_DIR, out_dir=root / "full", huft_only=True)
        cls.only = generator.generate(start="2026-10-01", days=4, data_dir=rd.DATA_DIR, out_dir=root / "only",
                                      huft_only=True, blinkit_stock_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_day_has_one_and_the_engine_knows_it(self):
        for day in sorted(p for p in Path(self.full).iterdir() if p.is_dir()):
            f = pd.read_csv(day / NAME, dtype=str)
            self.assertEqual(list(f.columns), gs.BLINKIT_STOCK_COLUMNS)
            self.assertEqual(signatures.recognise(f.columns).report_type, "blinkit_inventory")
            self.assertTrue((pd.to_numeric(f["sellable_quantity"]) >= 0).all())

    def test_stock_only_run_writes_the_same_file_and_nothing_else(self):
        for day in sorted(p for p in Path(self.only).iterdir() if p.is_dir()):
            self.assertEqual([p.name for p in day.iterdir()], [NAME])
            self.assertEqual((day / NAME).read_bytes(), (Path(self.full) / day.name / NAME).read_bytes())
