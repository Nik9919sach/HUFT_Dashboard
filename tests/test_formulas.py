"""One unit test per page 1 formula, on small hand-made tables.

Rules come from the HUFT Page 1 Dashboard Inputs doc and the final SKU Journey Excel.
Run from the project root:  python -m unittest discover -s tests -t .
"""
import math
import unittest

import pandas as pd

from pipeline import formulas as f


def rows(*records):
    """Build a small offtake-style table. Each record: platform, city, gmv, net_sales, units, wt_discount_pct."""
    return pd.DataFrame(
        records,
        columns=["platform", "city", "gmv", "net_sales", "units", "wt_discount_pct"],
    )


class TestDiscount(unittest.TestCase):
    def test_discount_is_one_minus_net_over_gmv(self):
        self.assertAlmostEqual(f.discount_pct(net_sales=80.0, gmv=100.0), 20.0)

    def test_discount_is_none_when_no_gmv(self):
        self.assertIsNone(f.discount_pct(net_sales=0.0, gmv=0.0))

    def test_combined_discount_comes_from_totals_not_an_average(self):
        # Platform A: 50% off on 100. Platform B: 0% off on 900.
        # From totals: 1 - 950/1000 = 5%. Averaging would wrongly give 25%.
        table = rows(
            ("A", "Delhi", 100.0, 50.0, 1, 50.0),
            ("B", "Delhi", 900.0, 900.0, 9, 0.0),
        )
        result = f.top_line(table)
        self.assertAlmostEqual(result["discount_pct"], 5.0)


class TestTotals(unittest.TestCase):
    def setUp(self):
        self.table = rows(
            ("Zepto", "Delhi", 100.0, 80.0, 2, 20.0),
            ("Zepto", "Pune", 300.0, 240.0, 3, 20.0),
            ("Instamart", "Delhi", 600.0, 480.0, 5, 20.0),
        )

    def test_gmv_is_sum_of_offtake_mrp(self):
        self.assertAlmostEqual(f.top_line(self.table)["gmv_mrp"], 1000.0)

    def test_net_sales_is_sum_of_offtake_sp(self):
        self.assertAlmostEqual(f.top_line(self.table)["net_sales"], 800.0)

    def test_units_sold_is_sum_of_offtake_qty(self):
        self.assertEqual(f.top_line(self.table)["units_sold"], 10)


class TestUnitsWithoutDiscount(unittest.TestCase):
    def test_each_row_units_times_one_minus_its_discount(self):
        table = rows(
            ("Zepto", "Delhi", 0.0, 0.0, 10, 20.0),   # 10 x 0.8 = 8
            ("Zepto", "Pune", 0.0, 0.0, 4, 50.0),     # 4 x 0.5 = 2
        )
        self.assertAlmostEqual(f.units_without_discount(table), 10.0)

    def test_blank_weighted_discount_falls_back_to_row_discount(self):
        # Gobble Cube leaves the weighted discount blank on some selling rows.
        # Then the row's own discount is used: 1 - SP/MRP. Counting them at full
        # price would overstate the estimate. This is the rule that reproduces the
        # approved 1 Oct check numbers.
        table = rows(
            ("Zepto", "Delhi", 100.0, 75.0, 8, None),   # row discount 25% -> 8 x 0.75 = 6
            ("Zepto", "Pune", 0.0, 0.0, 4, 50.0),       # 4 x 0.5 = 2
        )
        self.assertAlmostEqual(f.units_without_discount(table), 8.0)


class TestPercentMetrics(unittest.TestCase):
    """Mentor review, 1 Dec: units without discount and out of stock as percentages."""

    def test_units_without_discount_pct_is_share_of_units_sold(self):
        self.assertAlmostEqual(f.units_without_discount_pct(units_without_discount=75.0, units=100), 75.0)

    def test_units_without_discount_pct_is_none_when_no_units(self):
        self.assertIsNone(f.units_without_discount_pct(units_without_discount=0.0, units=0))

    def test_out_of_stock_pct_is_100_minus_weighted_osa(self):
        self.assertAlmostEqual(f.out_of_stock_pct(81.4), 18.6)

    def test_out_of_stock_pct_is_none_without_osa(self):
        self.assertIsNone(f.out_of_stock_pct(None))

    def test_top_line_carries_units_without_discount_pct(self):
        table = rows(("Zepto", "Delhi", 100.0, 80.0, 10, 20.0))   # 10 x 0.8 = 8 of 10
        self.assertAlmostEqual(f.top_line(table)["units_without_discount_pct"], 80.0)


class TestPerUnitAndPerCity(unittest.TestCase):
    def test_asp_is_net_sales_over_units(self):
        self.assertAlmostEqual(f.asp(net_sales=500.0, units=4), 125.0)

    def test_asp_is_none_when_no_units(self):
        self.assertIsNone(f.asp(net_sales=0.0, units=0))

    def test_atq_is_units_over_selling_cities(self):
        self.assertAlmostEqual(f.atq(units=30, cities=4), 7.5)

    def test_aov_is_net_sales_over_selling_cities(self):
        self.assertAlmostEqual(f.aov(net_sales=1000.0, cities=4), 250.0)

    def test_atq_and_aov_are_none_when_no_cities(self):
        self.assertIsNone(f.atq(units=0, cities=0))
        self.assertIsNone(f.aov(net_sales=0.0, cities=0))


class TestCitiesWhereSold(unittest.TestCase):
    def test_city_on_two_platforms_counts_once(self):
        table = rows(
            ("Zepto", "Delhi", 10.0, 10.0, 1, 0.0),
            ("Instamart", "Delhi", 10.0, 10.0, 1, 0.0),
            ("Instamart", "Pune", 10.0, 10.0, 1, 0.0),
        )
        self.assertEqual(f.cities_where_sold(table), 2)

    def test_city_with_zero_units_is_not_counted(self):
        table = rows(
            ("Zepto", "Delhi", 10.0, 10.0, 1, 0.0),
            ("Zepto", "Pune", 0.0, 0.0, 0, 0.0),
        )
        self.assertEqual(f.cities_where_sold(table), 1)


class TestShareAndContribution(unittest.TestCase):
    def test_share_is_part_over_total(self):
        self.assertAlmostEqual(f.share_pct(part=25, total=200), 12.5)

    def test_share_is_none_when_no_total(self):
        self.assertIsNone(f.share_pct(part=0, total=0))

    def test_contribution_is_net_sales_over_category_size(self):
        self.assertAlmostEqual(f.contribution_pct(net_sales=50.0, category_size=1000.0), 5.0)

    def test_contribution_is_none_when_no_category_size(self):
        self.assertIsNone(f.contribution_pct(net_sales=50.0, category_size=0.0))


class TestWeightedOsa(unittest.TestCase):
    def test_osa_weighted_by_units_sold(self):
        table = pd.DataFrame(
            {"units": [3, 1, 0], "wt_osa_pct": [100.0, 60.0, 0.0]}
        )
        # (3 x 100 + 1 x 60) / 4 = 90. The zero-unit row has no weight.
        self.assertAlmostEqual(f.weighted_osa(table), 90.0)

    def test_osa_is_none_when_no_units(self):
        table = pd.DataFrame({"units": [0], "wt_osa_pct": [80.0]})
        self.assertIsNone(f.weighted_osa(table))


class TestTopLineKeys(unittest.TestCase):
    def test_top_line_returns_every_check_metric(self):
        table = rows(("Zepto", "Delhi", 100.0, 80.0, 2, 20.0))
        result = f.top_line(table)
        for key in [
            "gmv_mrp", "net_sales", "discount_pct", "units_sold",
            "units_without_discount", "asp", "cities_where_sold", "atq", "aov",
        ]:
            self.assertIn(key, result)
            self.assertFalse(
                isinstance(result[key], float) and math.isnan(result[key]),
                f"{key} is NaN",
            )


if __name__ == "__main__":
    unittest.main()
