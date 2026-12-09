"""Rules 7 to 12: the supply files and the sales files tell one story."""
import unittest

import pandas as pd

from tests.generator import gen_fixture as g

LAST = 7


def sold_per_day(platform_file):
    """HUFT units sold per day for one platform, from the generated offtake files."""
    from pipeline import load
    out = {}
    for n in range(1, LAST + 1):
        huft = load.load_huft_offtake(g.day_dir(n))
        out[n] = float(huft.loc[huft["platform"] == platform_file, "units"].sum())
    return out


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestPoAndGrn(unittest.TestCase):
    def test_blinkit_grn_never_above_ordered_and_remaining_adds_up(self):
        df = g.read(LAST, "Blinkit PO Dump.csv")
        self.assertTrue((df["total_grn_quantity"] <= df["units_ordered"]).all())
        self.assertTrue(((df["units_ordered"] - df["total_grn_quantity"]) == df["remaining_quantity"]).all())

    def test_blinkit_dates_are_in_order(self):
        df = g.read(LAST, "Blinkit PO Dump.csv")
        # Unscheduled lines have no appointment yet (blank), as in the real file.
        df = df[df["appointment_date"].notna()]
        order = pd.to_datetime(df["order_date"].str.slice(0, 19))
        appt = pd.to_datetime(df["appointment_date"].str.slice(0, 19))
        expiry = pd.to_datetime(df["expiry_date"].str.slice(0, 19))
        self.assertTrue((appt >= order).all())
        self.assertTrue((expiry >= appt).all())

    def test_blinkit_status_values_are_the_real_ones(self):
        real_states = set(g.real("Blinkit PO Dump.csv")["po_state"].unique())
        self.assertTrue(set(g.read(LAST, "Blinkit PO Dump.csv")["po_state"].unique()) <= real_states)

    def test_zepto_grn_never_above_po_quantity(self):
        df = g.read(LAST, "Zepto PO Dump.csv")
        self.assertTrue((df["GRN Quantity"].fillna(0) <= df["Qty"]).all())

    def test_zepto_status_values_are_the_real_ones(self):
        real_states = set(g.real("Zepto PO Dump.csv")["Status"].unique())
        self.assertTrue(set(g.read(LAST, "Zepto PO Dump.csv")["Status"].unique()) <= real_states)

    def test_zepto_grn_date_is_not_before_po_date(self):
        grn = g.read(LAST, "Zepto GRN Dump.csv")
        got = pd.to_datetime(grn["GRN Date"], utc=True).dt.tz_localize(None).dt.normalize()
        created = pd.to_datetime(grn["PO Created Date"], utc=True).dt.tz_localize(None).dt.normalize()
        self.assertTrue((got >= created).all())

    def test_instamart_received_never_above_ordered(self):
        df = g.read(LAST, "Instamart PO Dump.csv")
        self.assertTrue((df["ReceivedQty"] <= df["OrderedQty"]).all())

    def test_instamart_balance_rules_match_the_real_file(self):
        # Real file: EXPIRED and COMPLETED lines show balance 0 (COMPLETED even when delivered
        # short). Open CONFIRMED lines show balance = ordered - received.
        df = g.read(LAST, "Instamart PO Dump.csv")
        closed = df["Status"].isin(["EXPIRED", "COMPLETED"])
        self.assertTrue((df.loc[closed, "BalancedQty"] == 0).all(), "closed lines show balance 0")
        live = df[~closed]
        self.assertTrue(((live["OrderedQty"] - live["ReceivedQty"]) == live["BalancedQty"]).all())

    def test_instamart_status_values_are_the_real_ones(self):
        real_states = set(g.real("Instamart PO Dump.csv")["Status"].unique())
        self.assertTrue(set(g.read(LAST, "Instamart PO Dump.csv")["Status"].unique()) <= real_states)

    def test_instamart_expiry_not_before_creation(self):
        df = g.read(LAST, "Instamart PO Dump.csv")
        created = pd.to_datetime(df["PoCreatedAt"]).dt.normalize()
        self.assertTrue((pd.to_datetime(df["PoExpiryDate"]) >= created).all())

    def test_instamart_grn_lines_point_at_real_pos(self):
        grn = g.read(LAST, "Instamart GRN Dump.csv")
        po = g.read(LAST, "Instamart PO Dump.csv")
        self.assertTrue(set(grn["PurchaseOrderNumber"]) <= set(po["PoNumber"]))

    def test_instamart_grn_received_matches_po_received(self):
        grn = g.read(LAST, "Instamart GRN Dump.csv").groupby("PurchaseOrderNumber")["ReceivedQty"].sum()
        po = g.read(LAST, "Instamart PO Dump.csv").groupby("PoNumber")["ReceivedQty"].sum()
        both = grn.index.intersection(po.index)
        self.assertTrue((grn[both] <= po[both]).all(), "GRN units never exceed what the PO shows received")


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestInventory(unittest.TestCase):
    def test_stock_is_never_negative(self):
        for n in range(1, LAST + 1):
            self.assertTrue((g.read(n, "Zepto Inventory Dump.csv")["Units"] >= 0).all(), f"zepto day {n}")
            self.assertTrue((g.read(n, "Instamart Inventory Dump.csv")["WarehouseQtyAvailable"] >= 0).all(),
                            f"instamart day {n}")

    def test_zepto_stock_moves_by_grn_minus_sales_each_day(self):
        sold = sold_per_day("Zepto")
        grn = g.read(LAST, "Zepto GRN Dump.csv")
        grn_day = pd.to_datetime(grn["GRN Date"], utc=True).dt.strftime("%Y-%m-%d")
        for n in range(2, LAST + 1):
            today = f"2026-10-0{n}"
            received = float(grn.loc[grn_day == today, "GRN Quantity"].sum())
            before = float(g.read(n - 1, "Zepto Inventory Dump.csv")["Units"].sum())
            after = float(g.read(n, "Zepto Inventory Dump.csv")["Units"].sum())
            self.assertEqual(after, before + received - sold[n], f"zepto day {n}")

    def test_units_sold_never_above_stock_available(self):
        sold = sold_per_day("Zepto")
        grn = g.read(LAST, "Zepto GRN Dump.csv")
        grn_day = pd.to_datetime(grn["GRN Date"], utc=True).dt.strftime("%Y-%m-%d")
        for n in range(2, LAST + 1):
            received = float(grn.loc[grn_day == f"2026-10-0{n}", "GRN Quantity"].sum())
            before = float(g.read(n - 1, "Zepto Inventory Dump.csv")["Units"].sum())
            self.assertLessEqual(sold[n], before + received, f"zepto day {n}")


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestSalesRules(unittest.TestCase):
    def test_sales_rows_are_sane_every_day(self):
        for n in range(1, LAST + 1):
            for name in g.OFFTAKE:
                df = g.read(n, name)
                sold = df[df["Offtake (Qty)"].notna()]
                self.assertTrue((sold["Offtake (Qty)"] % 1 == 0).all(), f"day {n} {name}: whole units")
                self.assertTrue((sold["Offtake (Qty)"] >= 0).all())
                self.assertTrue((sold["Offtake (SP)"] <= sold["Offtake (MRP)"] + 1e-6).all(), f"day {n} {name}")
                disc = df["Wt. Discount %"].dropna()
                self.assertTrue(((disc >= 0) & (disc <= 100)).all(), f"day {n} {name}: discount range")


if __name__ == "__main__":
    unittest.main()
