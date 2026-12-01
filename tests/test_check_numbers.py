"""Check test: every top line card for 1 Oct 2026 must match the frozen check numbers
in tests/golden/check_numbers_1oct2026.json, to the rupee and to the unit.
"""
import unittest

from pipeline import formulas as f
from tests import real_data as rd


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestCheckNumbers1Oct(unittest.TestCase):
    def assert_matches(self, actual, expected, label):
        places = rd.golden()["rounding"]
        for metric, want in expected.items():
            with self.subTest(view=label, metric=metric):
                got = rd.rounded(actual[metric], places[metric])
                self.assertEqual(got, want, f"{label} {metric}: got {actual[metric]!r}")

    def test_each_platform(self):
        for platform, expected in rd.golden()["platforms"].items():
            actual = f.top_line(rd.huft_offtake(), platforms=[platform])
            self.assert_matches(actual, expected, platform)

    def test_all_platforms(self):
        actual = f.top_line(rd.huft_offtake())
        self.assert_matches(actual, rd.golden()["all_platforms"], "All platforms")

    def test_units_without_discount_pct_matches_the_check_numbers(self):
        # Derived from the frozen table: units without discount over units sold.
        views = dict(rd.golden()["platforms"])
        views["All platforms"] = rd.golden()["all_platforms"]
        for label, g in views.items():
            platforms = None if label == "All platforms" else [label]
            got = f.top_line(rd.huft_offtake(), platforms=platforms)["units_without_discount_pct"]
            want = rd.rounded(100 * g["units_without_discount"] / g["units_sold"], 1)
            with self.subTest(view=label):
                self.assertEqual(rd.rounded(got, 1), want)

    def test_all_three_picked_is_the_same_as_no_platform_filter(self):
        everything = f.top_line(rd.huft_offtake())
        all_three = f.top_line(rd.huft_offtake(), platforms=["Blinkit", "Zepto", "Instamart"])
        self.assertEqual(everything, all_three)


if __name__ == "__main__":
    unittest.main()
