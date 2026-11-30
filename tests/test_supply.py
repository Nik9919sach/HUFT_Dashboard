"""Supply flow, PO to GRN, for Zepto and Instamart.

The reference is the five SKU flow sheets in HUFT_SKUJurney_Dashboard_Final.xlsx.
For every SKU and platform the pipeline must give the same POs, units, fill rate,
units lost, average days and city per PO as the Excel.
"""
import unittest

import pandas as pd

from pipeline import supply
from tests import real_data as rd


def lines(*records):
    """po_number, stage, ordered, dispatched, received, days_to_grn"""
    df = pd.DataFrame(records, columns=["po_number", "stage", "ordered", "dispatched", "received", "days_to_grn"])
    df["closed"] = df["stage"].isin(supply.CLOSED_STAGES)
    df["lost"] = (df["ordered"] - df["received"]).where(df["closed"])
    return df


class TestSupplyMetrics(unittest.TestCase):
    def setUp(self):
        self.m = supply.supply_metrics(lines(
            ("P1", "Received", 100, 100, 90, 4),
            ("P1", "Received", 50, 50, 50, 0),            # same PO, second SKU
            ("P2", "Cancelled by platform", 20, None, 0, None),
            ("P3", "Dispatched, waiting for GRN", 30, 30, 0, None),  # open
            ("P4", "Expired", 10, 0, 0, None),
        ))

    def test_pos_raised_counts_each_po_once(self):
        self.assertEqual(self.m["pos_raised"], 4)
        self.assertEqual(self.m["po_lines"], 5)

    def test_units_add_up(self):
        self.assertEqual(self.m["units_ordered"], 210)
        self.assertEqual(self.m["units_dispatched"], 180)
        self.assertEqual(self.m["units_received"], 140)

    def test_fill_rate_is_received_over_ordered_on_closed_pos_only(self):
        # Closed: 100 + 50 + 20 + 10 ordered, 90 + 50 received. The open PO is left out.
        self.assertAlmostEqual(self.m["grn_fill_rate_pct"], 100 * 140 / 180)

    def test_units_lost_on_closed_pos_only(self):
        self.assertEqual(self.m["units_lost"], 10 + 0 + 20 + 10)

    def test_average_days_counts_only_lines_with_more_than_zero_days(self):
        # Excel: sum of days / count of lines with days > 0 -> (4 + 0) / 1
        self.assertAlmostEqual(self.m["avg_days_dispatch_to_grn"], 4.0)

    def test_empty_gives_none_not_an_error(self):
        empty = supply.supply_metrics(lines())
        self.assertEqual(empty["pos_raised"], 0)
        self.assertIsNone(empty["grn_fill_rate_pct"])
        self.assertIsNone(empty["avg_days_dispatch_to_grn"])


class TestStagesAndCities(unittest.TestCase):
    def test_closed_stages_match_the_excel(self):
        self.assertEqual(supply.CLOSED_STAGES, {"Received", "Cancelled by platform", "Expired"})

    def test_platform_statuses_map_to_excel_stages(self):
        self.assertEqual(supply.ZEPTO_STAGE["GRN_DONE"], "Received")
        self.assertEqual(supply.ZEPTO_STAGE["PENDING_GRN"], "Dispatched, waiting for GRN")
        self.assertEqual(supply.INSTAMART_STAGE["CONFIRMED"], "Open")
        self.assertEqual(supply.INSTAMART_STAGE["EXPIRED"], "Expired")

    def test_unmapped_zepto_warehouse_uses_last_part_of_its_name(self):
        fixes = pd.DataFrame(columns=["platform", "raw", "standard"])
        self.assertEqual(supply._city_for("Zepto", "KTPL-PAT-DRY-MH-RAJPURA_3", None, {}, fixes), "Rajpura")

    def test_instamart_city_uses_name_fixes(self):
        fixes = pd.DataFrame([["Instamart", "BANGALORE", "Bengaluru"]], columns=["platform", "raw", "standard"])
        self.assertEqual(supply._city_for("Instamart", "BLR IM9", "BANGALORE", {}, fixes), "Bengaluru")


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestSupplyMatchesExcelFlowSheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = supply.supply_lines(rd.DATA_DIR)
        cls.lists = pd.read_excel(rd.EXCEL_FILE, sheet_name="Lists", nrows=5, dtype=str)
        cls.flows = {k: pd.read_excel(rd.EXCEL_FILE, sheet_name=f"SKU {k} flow", header=2) for k in range(1, 6)}

    def excel_and_mine(self, k, platform):
        column = {"Zepto": "Zepto item ID", "Instamart": "Instamart item ID"}[platform]
        sku = str(self.lists.loc[k - 1, column]).split(".")[0].lower()
        flow = self.flows[k][self.flows[k]["Platform"] == platform]
        mine = self.lines[(self.lines["platform"] == platform) & (self.lines["sku"] == sku)]
        return flow, mine

    def test_every_sku_and_platform_matches_the_excel(self):
        for k in range(1, 6):
            for platform in ["Zepto", "Instamart"]:
                flow, mine = self.excel_and_mine(k, platform)
                closed = flow[flow["Closed PO"] == "Yes"]
                days = flow["Days dispatch to GRN"]
                excel = {
                    "pos_raised": flow["PO number"].nunique(),
                    "units_ordered": flow["Units ordered by platform"].sum(),
                    "units_dispatched": flow["Units dispatched"].fillna(0).sum(),
                    "units_received": flow["Units received (GRN)"].fillna(0).sum(),
                    "grn_fill_rate_pct": 100 * closed["Units received (GRN)"].fillna(0).sum()
                    / closed["Units ordered by platform"].sum(),
                    "units_lost": flow["Units not received on closed PO"].fillna(0).sum(),
                    "avg_days_dispatch_to_grn": days.fillna(0).sum() / (days > 0).sum(),
                }
                got = supply.supply_metrics(mine)
                for metric, want in excel.items():
                    with self.subTest(sku=k, platform=platform, metric=metric):
                        self.assertAlmostEqual(got[metric], float(want), places=6)

    def test_every_po_gets_the_same_city_as_the_excel(self):
        for k in range(1, 6):
            for platform in ["Zepto", "Instamart"]:
                flow, mine = self.excel_and_mine(k, platform)
                excel_city = flow.set_index("PO number")["City"]
                my_city = mine.set_index("po_number")["city"]
                with self.subTest(sku=k, platform=platform):
                    wrong = [p for p in excel_city.index if my_city.get(p) != excel_city[p]]
                    self.assertEqual(wrong, [])

    def test_no_po_line_is_left_without_a_city(self):
        self.assertFalse((self.lines["city"] == "Not mapped").any())


if __name__ == "__main__":
    unittest.main()
