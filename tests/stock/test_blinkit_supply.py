"""Blinkit's PO to GRN flow (pipeline/supply.py), on tiny hand-made files."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline import supply
from tests.stock import fixtures as fx

F3 = "Farukhnagar F3 - Feeder Warehouse"
PUNE = "Pune P2 - Feeder Warehouse"
PUNE3 = "Pune P3 - Feeder Warehouse"
DAY = "2026-10-13 00:00:00 +0000 UTC"


class TestBlinkitLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        fx.write_city_map(d)
        fx.blinkit_po(d, [
            ("1001", F3, DAY, "Fulfilled", "11", "10", "10"),
            ("1001", F3, DAY, "Fulfilled", "12", "5", "5"),
            ("1002", F3, DAY, "Expired", "11", "8", "0"),
            ("1.00300E+03", PUNE, DAY, "Scheduled", "11", "4", "0"),   # how Excel shows a long number
            ("1004", PUNE, DAY, "Unscheduled", "11", "6", "0"),
            ("1005", PUNE, DAY, "Fulfilled", "11", "3", "3"),         # one PO at two warehouses:
            ("1005", PUNE3, DAY, "Unscheduled", "11", "3", "0"),      # left out
        ])
        fx.blinkit_scorecard(d, "Blinkit PO Fill Rate Scorecard - 19 Oct 2026.csv", [
            ("1001", F3, "Gurgaon", "11", "2026-10-17 00:00:00.000"),
            ("1001", F3, "Gurgaon", "12", "2026-10-15 00:00:00.000"),
            ("1003", PUNE, "Pune", "11", ""),
        ])
        fx.indent(d, [("1001", "11", "13-10-2026", "10"), ("1001", "12", "15-10-2026", "5"),
                      ("1003", "11", "14-10-2026", "4")])
        mapping, fixes = supply.load_city_map(d)
        cls.lines = supply.blinkit_lines(d, mapping, fixes)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def line(self, po, sku):
        return self.lines[(self.lines["po_number"] == po) & (self.lines["sku"] == sku)].iloc[0]

    def test_po_at_two_warehouses_is_left_out(self):
        self.assertNotIn("1005", set(self.lines["po_number"]))
        self.assertEqual(len(self.lines), 5)

    def test_excel_style_po_number_is_read_in_full(self):
        self.assertIn("1003", set(self.lines["po_number"]))
        self.assertEqual(self.line("1003", "11")["dispatched"], 4)

    def test_stages(self):
        self.assertEqual(self.line("1001", "11")["stage"], "Received")
        self.assertEqual(self.line("1002", "11")["stage"], "Expired")
        self.assertEqual(self.line("1003", "11")["stage"], "Delivery booked")
        self.assertEqual(self.line("1004", "11")["stage"], "New PO, no delivery booked")

    def test_city_from_map_then_name(self):
        self.assertEqual(self.line("1001", "11")["city"], "Gurugram")
        self.assertEqual(self.line("1004", "11")["city"], "Pune")   # not in the map: scorecard, else the name

    def test_grn_date_from_scorecard_invoice_from_indent(self):
        r = self.line("1001", "11")
        self.assertEqual(r["grn_date"], "2026-10-17")
        self.assertEqual(r["invoice_date"], "2026-10-13")
        self.assertTrue(pd.isna(self.line("1003", "11")["grn_date"]))   # blank on the scorecard

    def test_metrics(self):
        lines = self.lines.copy()
        lines["closed"] = lines["stage"].isin(supply.CLOSED_STAGES)
        inv = pd.to_datetime(lines["invoice_date"], errors="coerce")
        grn = pd.to_datetime(lines["grn_date"], errors="coerce")
        lines["days_to_grn"] = (grn - inv).dt.days
        lines["lost"] = (lines["ordered"] - lines["received"]).where(lines["closed"])
        m = supply.supply_metrics(lines)
        self.assertEqual(m["pos_raised"], 4)
        self.assertEqual(m["units_ordered"], 10 + 5 + 8 + 4 + 6)
        self.assertEqual(m["units_received"], 15)
        self.assertAlmostEqual(m["grn_fill_rate_pct"], 100 * 15 / 23)   # closed: 1001 x2 and 1002
        self.assertEqual(m["units_lost"], 8)
        # Lines with both dates: 1001/11 (4 days) and 1001/12 (0 days). 1003 has no GRN date: left out.
        self.assertAlmostEqual(m["avg_days_dispatch_to_grn"], 2.0)


class TestFullPoNumber(unittest.TestCase):
    def test_turns_excel_numbers_back(self):
        got = supply.full_po_number(pd.Series(["1.00600E+13", "51925610772983", " 1234 "])).tolist()
        self.assertEqual(got, ["10060000000000", "51925610772983", "1234"])
