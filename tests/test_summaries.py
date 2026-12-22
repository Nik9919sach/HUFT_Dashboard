"""Tests for the small summary file the page loads instead of the raw data.

Grain: one row per date x platform x city. Only additive columns are stored, so the
page can add rows up under any filter and work every ratio out from the totals.
"""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline import formulas as f
from pipeline import summaries as s
from tests import real_data as rd


def huft_rows(*records):
    """platform, city, category, gmv, net_sales, units, wt_discount_pct"""
    df = pd.DataFrame(
        records,
        columns=["platform", "city", "category", "gmv", "net_sales", "units", "wt_discount_pct"],
    )
    df["date"] = "2026-10-01"
    df["product_id"] = range(len(df))
    df["wt_osa_pct"] = None
    df["ds_listing_pct"] = None
    return df


def category_rows(*records):
    """platform, city, category, size_sp"""
    df = pd.DataFrame(records, columns=["Platform", "City", "Category", "Est. Category Size (SP)"])
    df["Date"] = "2026-10-01"
    df["Est. Category Size"] = 0.0
    return df


class TestSalesSummaryOnSmallTables(unittest.TestCase):
    def setUp(self):
        self.huft = huft_rows(
            ("Zepto", "Delhi", "Dog Treats", 100.0, 80.0, 2, 20.0),
            ("Zepto", "Delhi", "Dog Treats", 50.0, 50.0, 1, 0.0),
            ("Zepto", "Delhi", "Cat Litter", 0.0, 0.0, 0, None),   # listed, not sold
            ("Zepto", "Pune", "Dog Treats", 10.0, 9.0, 1, 10.0),
        )
        self.categories = category_rows(
            ("Zepto", "Delhi", "Dog Treats", 1000.0),
            ("Zepto", "Delhi", "Cat Litter", 5000.0),   # HUFT sold nothing here
            ("Zepto", "Delhi", "Dry Dog Food", 9000.0), # HUFT not present
            ("Zepto", "Pune", "Dog Treats", 90.0),
        )
        self.summary = s.build_sales_summary(self.huft, self.categories)

    def test_one_row_per_date_platform_city(self):
        self.assertEqual(len(self.summary), 2)
        self.assertFalse(self.summary.duplicated(["date", "platform", "city"]).any())

    def test_money_and_units_add_up(self):
        delhi = self.summary.set_index("city").loc["Delhi"]
        self.assertAlmostEqual(delhi["gmv"], 150.0)
        self.assertAlmostEqual(delhi["net_sales"], 130.0)
        self.assertEqual(delhi["units"], 3)

    def test_units_without_discount_is_stored_ready_to_add(self):
        delhi = self.summary.set_index("city").loc["Delhi"]
        self.assertAlmostEqual(delhi["units_without_discount"], 2 * 0.8 + 1 * 1.0)

    def test_category_size_counts_only_categories_where_huft_sold(self):
        sizes = self.summary.set_index("city")["category_size_sp"]
        self.assertAlmostEqual(sizes["Delhi"], 1000.0)
        self.assertAlmostEqual(sizes["Pune"], 90.0)

    def test_no_product_level_columns(self):
        self.assertNotIn("product_id", self.summary.columns)

    def test_availability_is_stored_as_sums_and_counts(self):
        huft = huft_rows(
            ("Zepto", "Delhi", "Dog Treats", 10.0, 10.0, 3, 0.0),
            ("Zepto", "Delhi", "Dog Treats", 10.0, 10.0, 1, 0.0),
            ("Zepto", "Delhi", "Cat Litter", 0.0, 0.0, 0, None),
        )
        huft["wt_osa_pct"] = [100.0, 60.0, 20.0]
        huft["ds_listing_pct"] = [100.0, 50.0, None]
        delhi = s.build_sales_summary(huft, self.categories).set_index("city").loc["Delhi"]
        # OSA weighted by units: only selling rows with a value.
        self.assertAlmostEqual(delhi["osa_x_units"], 3 * 100 + 1 * 60)
        self.assertAlmostEqual(delhi["osa_units"], 4)
        # Listing: plain sum and count of rows with a value.
        self.assertAlmostEqual(delhi["listing_sum"], 150.0)
        self.assertEqual(delhi["listing_count"], 2)


class TestSupplySummary(unittest.TestCase):
    def test_one_row_per_po_date_platform_city_with_additive_columns(self):
        lines = pd.DataFrame({
            "platform": ["Zepto", "Zepto", "Zepto"],
            "po_number": ["P1", "P1", "P2"],
            "po_date": ["2026-10-01", "2026-10-01", "2026-10-01"],
            "city": ["Delhi", "Delhi", "Delhi"],
            "stage": ["Received", "Received", "Open"],
            "closed": [True, True, False],
            "ordered": [10.0, 5.0, 8.0],
            "dispatched": [10.0, 5.0, None],
            "received": [9.0, 5.0, 0.0],
            "lost": [1.0, 0.0, None],
            "days_to_grn": [3, 0, None],
        })
        out = s.build_supply_summary(lines)
        self.assertEqual(len(out), 1)
        row = out.iloc[0]
        self.assertEqual(row["pos_raised"], 2)
        self.assertEqual(row["units_ordered"], 23)
        self.assertEqual(row["units_dispatched"], 15)
        self.assertEqual(row["units_received"], 14)
        self.assertEqual(row["closed_ordered"], 15)
        self.assertEqual(row["closed_received"], 14)
        self.assertEqual(row["units_lost"], 1)
        self.assertEqual(row["days_sum"], 3)
        self.assertEqual(row["days_lines"], 2)  # 3 days and 0 days both count, as in the Excel


class TestJsonFile(unittest.TestCase):
    def test_written_file_has_columns_rows_and_filter_lists(self):
        summary = pd.DataFrame(
            {
                "date": ["2026-10-01"], "platform": ["Zepto"], "city": ["Delhi"],
                "gmv": [1.0], "net_sales": [1.0], "units": [1.0],
                "units_without_discount": [1.0], "category_size_sp": [10.0],
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sales.json"
            s.write_summary_json(summary, path)
            data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["columns"], list(summary.columns))
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["dates"], ["2026-10-01"])
        self.assertEqual(data["platforms"], ["Zepto"])
        self.assertEqual(data["cities"], ["Delhi"])


class TestLatestDayFiles(unittest.TestCase):
    """summaries/latest/: the same files cut to the latest sales day, so Home can draw
    its first screen before the full files arrive."""

    def setUp(self):
        self.sales = pd.DataFrame({
            "date": ["2026-10-01", "2026-10-02", "2026-10-02"], "platform": ["Zepto", "Zepto", "Blinkit"],
            "city": ["Delhi", "Pune", "Delhi"], "product": [7, 7, 9],
            "gmv": [10.0, 20.0, 30.0], "net_sales": [8.0, 16.0, 24.5], "units": [1.0, 2.0, 3.0],
        })
        self.listing = pd.DataFrame({
            "date": ["2026-10-01", "2026-10-02"], "platform": ["Zepto", "Zepto"], "city": ["Agra", "Pune"],
            "brand": ["HUFT", "HUFT"], "category": ["Dog", "Dog"], "listing_sum": [50.0, 60.0], "listing_count": [1, 1],
        })
        self.sizes = pd.DataFrame({
            "date": ["2026-10-01", "2026-10-02"], "platform": ["Zepto", "Zepto"], "city": ["Delhi", "Pune"],
            "category": ["Dog", "Dog"], "category_size_sp": [100.0, 200.0],
        })

    def _write(self, tmp):
        out = Path(tmp)
        s.write_latest_files(out, self.sales, self.listing, self.sizes)
        return {n: json.loads((out / "latest" / (n + ".json")).read_text(encoding="utf-8"))
                for n in ("sales", "listing", "sizes")}

    def test_rows_are_only_the_latest_sales_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = self._write(tmp)
        for name, data in files.items():
            dates = {data["lists"]["date"][r[0]] for r in data["rows"]}
            self.assertEqual(dates, {"2026-10-02"}, name)
        self.assertEqual(len(files["sales"]["rows"]), 2)

    def test_lists_and_filter_values_match_the_full_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = self._write(tmp)
            full = Path(tmp) / "sales.json"
            s.write_summary_json(self.sales, full, coded=["date", "platform", "city"])
            whole = json.loads(full.read_text(encoding="utf-8"))
        latest = files["sales"]
        for key in ("columns", "dates", "platforms", "cities", "lists"):
            self.assertEqual(latest[key], whole[key], key)
        self.assertEqual(files["listing"]["cities"], ["Agra", "Pune"])

    def test_sales_carries_net_sales_per_product_over_all_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = self._write(tmp)
        self.assertEqual(files["sales"]["product_net_sales"], {"7": 24, "9": 24.5})


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestSalesSummaryOnRealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        categories = pd.read_csv(rd.DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
        cls.summary = s.build_sales_summary(rd.huft_offtake(), categories)

    def test_summary_totals_match_the_formulas_per_platform(self):
        for platform in ["Blinkit", "Zepto", "Instamart"]:
            expected = f.top_line(rd.huft_offtake(), platforms=[platform])
            rows = self.summary[self.summary["platform"] == platform]
            with self.subTest(platform=platform):
                self.assertAlmostEqual(rows["gmv"].sum(), expected["gmv_mrp"], places=2)
                self.assertAlmostEqual(rows["net_sales"].sum(), expected["net_sales"], places=2)
                self.assertAlmostEqual(rows["units"].sum(), expected["units_sold"], places=6)
                self.assertAlmostEqual(
                    rows["units_without_discount"].sum(), expected["units_without_discount"], places=6
                )
                self.assertEqual(
                    rows.loc[rows["units"] > 0, "city"].nunique(), expected["cities_where_sold"]
                )

    def test_all_platform_city_count_stays_270(self):
        self.assertEqual(self.summary.loc[self.summary["units"] > 0, "city"].nunique(), 270)

    def test_summary_is_small(self):
        self.assertLess(len(self.summary), 2000)


if __name__ == "__main__":
    unittest.main()
