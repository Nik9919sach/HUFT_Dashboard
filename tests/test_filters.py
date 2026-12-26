"""Filter tests on the real 1 Oct data.

City level reference numbers come from the HUFT totals sheet in
HUFT_SKUJurney_Dashboard_Final.xlsx (Instamart rows).
"""
import unittest

from pipeline import formulas as f
from tests import real_data as rd


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestPlatformFilter(unittest.TestCase):
    def test_two_platforms_add_up(self):
        df = rd.huft_offtake()
        zepto = f.top_line(df, platforms=["Zepto"])
        instamart = f.top_line(df, platforms=["Instamart"])
        both = f.top_line(df, platforms=["Zepto", "Instamart"])
        self.assertAlmostEqual(both["gmv_mrp"], zepto["gmv_mrp"] + instamart["gmv_mrp"], places=2)
        self.assertAlmostEqual(both["net_sales"], zepto["net_sales"] + instamart["net_sales"], places=2)
        self.assertEqual(both["units_sold"], zepto["units_sold"] + instamart["units_sold"])

    def test_two_platforms_discount_comes_from_totals(self):
        df = rd.huft_offtake()
        both = f.top_line(df, platforms=["Zepto", "Instamart"])
        expected = 100.0 * (1 - both["net_sales"] / both["gmv_mrp"])
        self.assertAlmostEqual(both["discount_pct"], expected, places=9)

    def test_all_platforms_discount_is_not_the_average_of_platforms(self):
        g = rd.golden()["platforms"]
        average = sum(p["discount_pct"] for p in g.values()) / len(g)
        actual = f.top_line(rd.huft_offtake())["discount_pct"]
        self.assertNotAlmostEqual(actual, average, places=1)

    def test_two_platforms_count_shared_cities_once(self):
        df = rd.huft_offtake()
        both = f.top_line(df, platforms=["Zepto", "Instamart"])
        self.assertLessEqual(both["cities_where_sold"], 39 + 48)
        self.assertGreaterEqual(both["cities_where_sold"], 48)


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestCityFilter(unittest.TestCase):
    def test_one_city_matches_excel_totals_sheet(self):
        result = f.top_line(rd.huft_offtake(), platforms=["Instamart"], cities=["Bengaluru"])
        self.assertEqual(result["units_sold"], 536)
        # The Excel was made from the old files, rounded to 2 decimals; the client's file keeps them all.
        self.assertAlmostEqual(result["net_sales"], 133358.29, delta=0.05)
        self.assertEqual(result["cities_where_sold"], 1)

    def test_many_cities_match_excel_totals_sheet(self):
        result = f.top_line(
            rd.huft_offtake(), platforms=["Instamart"], cities=["Bengaluru", "Hyderabad", "Mumbai"]
        )
        self.assertEqual(result["units_sold"], 536 + 167 + 114)
        self.assertAlmostEqual(result["net_sales"], 206537.72, delta=0.05)
        self.assertEqual(result["cities_where_sold"], 3)

    def test_no_city_filter_means_all_cities(self):
        df = rd.huft_offtake()
        all_cities = sorted(df["city"].unique())
        self.assertEqual(f.top_line(df), f.top_line(df, cities=all_cities))

    def test_unknown_city_gives_empty_result_not_an_error(self):
        result = f.top_line(rd.huft_offtake(), cities=["Nowhere"])
        self.assertEqual(result["units_sold"], 0)
        self.assertEqual(result["cities_where_sold"], 0)
        self.assertIsNone(result["discount_pct"])
        self.assertIsNone(result["asp"])


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestDateFilter(unittest.TestCase):
    def test_range_covering_1_oct_is_the_same_as_no_date_filter(self):
        df = rd.huft_offtake()
        self.assertEqual(
            f.top_line(df),
            f.top_line(df, date_from="2026-10-01", date_to="2026-10-01"),
        )

    def test_range_without_data_gives_empty_result(self):
        result = f.top_line(rd.huft_offtake(), date_from="2026-10-02", date_to="2026-10-05")
        self.assertEqual(result["units_sold"], 0)
        self.assertIsNone(result["discount_pct"])


if __name__ == "__main__":
    unittest.main()
