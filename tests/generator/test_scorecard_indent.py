"""Blinkit weekly fill rate scorecard and HUFT's B2B indent file.

Rules from the real files (docs/generator-profile.md):
- Blinkit PO lines are all or nothing: about 79% of closed lines arrive in full, 20% get
  nothing, under 1% arrive short.
- The scorecard is written on Mondays and lists POs issued 31 to 6 days before.
- The indent file is HUFT's side of every platform PO line. HUFT always sends at least
  what the platform later receives.
"""
import datetime as dt
import unittest

import pandas as pd

from tests.generator import gen_fixture as g

MONDAY = 5        # 5 Oct 2026 is a Monday
LAST = 7


def num(s):
    return pd.to_numeric(s, errors="coerce").fillna(0)


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestBlinkitLines(unittest.TestCase):
    def test_closed_blinkit_lines_are_all_or_nothing(self):
        df = g.read(LAST, "Blinkit PO Dump.csv")
        closed = df[df["po_state"].isin(["Fulfilled", "Expired"])]
        grn, qty = closed["total_grn_quantity"], closed["units_ordered"]
        partial = ((grn > 0) & (grn < qty)).mean()
        zero = (grn == 0).mean()
        self.assertLess(partial, 0.03, f"partial share {partial:.3f}")
        self.assertGreater(zero, 0.10, f"zero share {zero:.3f}")
        self.assertLess(zero, 0.30, f"zero share {zero:.3f}")

    def test_a_po_and_item_appears_once(self):
        df = g.read(LAST, "Blinkit PO Dump.csv", dtype={"po_number": str, "item_id": str})
        self.assertFalse(df.duplicated(["po_number", "item_id"]).any())


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestScorecard(unittest.TestCase):
    def card(self):
        return pd.read_csv(g.day_dir(MONDAY) / g.scorecard_name(g.day_dir(MONDAY)), dtype=str, keep_default_na=False)

    def test_written_on_mondays_only(self):
        for n in range(1, LAST + 1):
            folder = g.day_dir(n)
            has = (folder / g.scorecard_name(folder)).exists()
            self.assertEqual(has, dt.date.fromisoformat(folder.name).weekday() == 0, folder.name)

    def test_columns_match_the_real_scorecard(self):
        self.assertEqual(list(self.card().columns), g.real_columns(g.REAL_SCORECARD))

    def test_issue_dates_fall_in_the_scorecard_window(self):
        issued = pd.to_datetime(self.card()["po_issue_date"]).dt.normalize()
        day = pd.Timestamp(g.day_dir(MONDAY).name)
        self.assertTrue((issued >= day - pd.Timedelta(days=31)).all())
        self.assertTrue((issued <= day - pd.Timedelta(days=6)).all())

    def test_status_values_are_the_real_ones(self):
        real = pd.read_csv(g.rd.DATA_DIR / g.REAL_SCORECARD, dtype=str, keep_default_na=False)
        card = self.card()
        for col in ["po_type", "po_status", "item_status", "new_po_status"]:
            self.assertTrue(set(card[col]) <= set(real[col]), col)

    def test_grn_never_above_po_quantity(self):
        card = self.card()
        self.assertTrue((num(card["grn_qty"]) <= num(card["po_qty"])).all())

    def test_line_statuses_follow_the_grn(self):
        card = self.card()
        grn, qty = num(card["grn_qty"]), num(card["po_qty"])
        self.assertTrue(((card["po_status"] == "Serviced") == (grn > 0)).all())
        self.assertTrue((card.loc[grn == qty, "item_status"] == "Item Fully Serviced").all())
        part = (grn > 0) & (grn < qty)
        self.assertTrue((card.loc[part, "item_status"] == "Item Partially Serviced").all())
        self.assertTrue(card.loc[grn == 0, "item_status"].isin(
            ["Item Zero Fill but PO Delivered", "Item Zero Fill - PO Not Delivered"]).all())
        self.assertTrue((card.loc[grn == 0, "grn_date"] == "").all())

    def test_po_status_follows_the_po_totals(self):
        card = self.card()
        card["grn"], card["qty"] = num(card["grn_qty"]), num(card["po_qty"])
        for _, po in card.groupby("po_number"):
            got, want = po["grn"].sum(), po["qty"].sum()
            expect = "Zero Fill PO" if got == 0 else ("PO Fully Serviced" if got == want else "PO Partially Serviced")
            self.assertTrue((po["new_po_status"] == expect).all(), po["po_number"].iloc[0])

    def test_scorecard_agrees_with_the_po_dump(self):
        card = self.card()
        dump = g.read(MONDAY, "Blinkit PO Dump.csv", dtype=str, keep_default_na=False)
        dump["po_full"] = dump["po_number"].map(g.blinkit_full_number)
        both = card.merge(dump, left_on=["po_number", "item_id"], right_on=["po_full", "item_id"])
        self.assertGreater(len(both), 0, "no scorecard line found in the PO dump")
        self.assertTrue((num(both["po_qty"]) == num(both["units_ordered"])).all())
        self.assertTrue((num(both["grn_qty"]) == num(both["total_grn_quantity"])).all())


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestIndent(unittest.TestCase):
    def test_written_every_day_with_the_real_sheet_and_columns(self):
        real = pd.read_excel(g.rd.DATA_DIR / g.INDENT, sheet_name=g.INDENT_SHEET, nrows=0)
        for n in range(1, LAST + 1):
            self.assertEqual(list(g.read_indent(n).columns), list(real.columns), f"day {n}")

    def test_quantities_shrink_in_order(self):
        ind = g.read_indent(LAST)
        orig, dem, res, dlv = (num(ind[c]) for c in
                               ["Original Demand Qty.", "Demand Qty.", "Reserved Qty.", "Delivered Qty."])
        self.assertTrue((dem <= orig).all() and (res <= dem).all() and (dlv <= dem).all())

    def test_status_values_are_the_real_ones(self):
        real = pd.read_excel(g.rd.DATA_DIR / g.INDENT, sheet_name=g.INDENT_SHEET, dtype=str)
        ind = g.read_indent(LAST)
        for col in ["Indent Source", "Type (UCR / Manual)", "Sale Status", "Indent Status", "From Warehouse"]:
            self.assertTrue(set(ind[col]) <= set(real[col]), col)

    def test_dispatch_date_only_when_something_was_sent(self):
        ind = g.read_indent(LAST)
        sent = num(ind["Delivered Qty."]) > 0
        self.assertTrue((ind.loc[~sent, "Invoice/Dispatch Date"] == "-").all())
        disp = pd.to_datetime(ind.loc[sent, "Invoice/Dispatch Date"], format="%d-%m-%Y")
        made = pd.to_datetime(ind.loc[sent, "Indent Date"], format="%d-%m-%Y")
        self.assertTrue((disp >= made).all())

    def test_sale_status_follows_the_sale_order(self):
        ind = g.read_indent(LAST)
        ind["dlv"], ind["dem"] = num(ind["Delivered Qty."]), num(ind["Demand Qty."])
        ok = ind[ind["Sale Status"] != "-"]
        for _, so in ok.groupby("Sale Order"):
            status = so["Sale Status"].iloc[0]
            self.assertTrue((so["Sale Status"] == status).all())
            if status == "Fully Delivered":
                self.assertEqual(so["dlv"].sum(), so["dem"].sum())
            if status in ("Cancelled", "Order Confirmed"):
                self.assertEqual(so["dlv"].sum(), 0)
            if status == "Partially Delivered":
                self.assertTrue(0 < so["dlv"].sum() < so["dem"].sum())

    def test_every_indent_points_at_a_platform_po(self):
        ind = g.read_indent(LAST)
        zepto = set(g.read(LAST, "Zepto PO Dump.csv")["PO No."])
        insta = set(g.read(LAST, "Instamart PO Dump.csv")["PoNumber"])
        blink = set(g.read(LAST, "Blinkit PO Dump.csv", dtype=str)["po_number"].map(g.blinkit_full_number))
        self.assertTrue(set(ind["Source"]) <= zepto | insta | blink)
        for name in (zepto, insta, blink):
            self.assertTrue(set(ind["Source"]) & name, "every platform has indent lines")

    def test_huft_sends_at_least_what_zepto_receives(self):
        ind = g.read_indent(LAST)
        ind["key"] = ind["Source"] + "|" + ind["External Product ID"].str.upper()
        sent = num(ind["Delivered Qty."]).groupby(ind["key"]).sum()
        po = g.read(LAST, "Zepto PO Dump.csv")
        po["key"] = po["PO No."] + "|" + po["SKU"].str.upper()
        got = po.groupby("key")["GRN Quantity"].sum()
        common = got.index.intersection(sent.index)
        self.assertGreater(len(common), 0)
        self.assertTrue((got[common] <= sent[common]).all())

    def test_huft_sends_at_least_what_blinkit_receives(self):
        ind = g.read_indent(LAST)
        ind["key"] = ind["Source"] + "|" + ind["External Product ID"]
        sent = num(ind["Delivered Qty."]).groupby(ind["key"]).sum()
        po = g.read(LAST, "Blinkit PO Dump.csv", dtype=str)
        po["key"] = po["po_number"].map(g.blinkit_full_number) + "|" + po["item_id"]
        got = num(po["total_grn_quantity"]).groupby(po["key"]).sum()
        common = got.index.intersection(sent.index)
        self.assertGreater(len(common), 0)
        self.assertTrue((got[common] <= sent[common]).all())

    def test_same_seed_gives_the_same_indent(self):
        import tempfile
        out = g.run_generator(tempfile.mkdtemp(prefix="huft_gen_indent_"), days=2, seed=g.SEED)
        a = g.read_indent(2)
        b = pd.read_excel(out / g.day_dir(2).name / g.INDENT, sheet_name=g.INDENT_SHEET, dtype=str)
        pd.testing.assert_frame_equal(a, b)


if __name__ == "__main__":
    unittest.main()
