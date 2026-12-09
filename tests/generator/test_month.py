"""The 30 day run: regional seasons, and the linked rules holding for a whole month.

Seasons (from Kshitij, 6 Dec): shampoos sell more in the west in the monsoon, tapering
through October; north India buys more warm products (broth, apparel, beds) as winter comes.
Day 1 stays the real day, so every season is measured against 1 Oct.
"""
import functools
import tempfile
import unittest

import pandas as pd

from pipeline import geo, load
from tests import real_data as rd
from tests.generator import gen_fixture as g

DAYS = 30


@functools.lru_cache(maxsize=1)
def month_dir():
    return g.run_generator(tempfile.mkdtemp(prefix="huft_gen_month_"), days=DAYS)


def day(n):
    return sorted(p for p in month_dir().iterdir() if p.is_dir())[n - 1]


@functools.lru_cache(maxsize=1)
def blinkit_sales():
    """Blinkit HUFT units by day, region and category for the 30 days."""
    regions = geo.load_geo(rd.DATA_DIR).set_index("city")["region"]
    frames = []
    for n in range(1, DAYS + 1):
        h = load.load_huft_offtake(day(n))
        h = h[h["platform"] == "Blinkit"]
        h = h.assign(day=n, region=h["city"].map(regions).fillna("Other"))
        frames.append(h.groupby(["day", "region", "category"], as_index=False)["units"].sum())
    return pd.concat(frames, ignore_index=True)


def window_ratio(categories, region):
    """(region units in days 21-30 / days 1-10) over (other regions, same categories)."""
    s = blinkit_sales()
    s = s[s["category"].isin(categories)]
    early, late = s[s["day"] <= 10], s[s["day"] >= 21]
    inside = late.loc[late["region"] == region, "units"].sum() / early.loc[early["region"] == region, "units"].sum()
    outside = late.loc[late["region"] != region, "units"].sum() / early.loc[early["region"] != region, "units"].sum()
    return inside / outside


class TestSeasonFactor(unittest.TestCase):
    def test_no_season_means_factor_one(self):
        from pipeline.generator.sales import season_factor
        self.assertEqual(season_factor("South", "Dog Treats", pd.Timestamp("2026-10-20"), pd.Timestamp("2026-10-01")), 1.0)

    def test_west_shampoo_season_tapers_in_october(self):
        from pipeline.generator.sales import season_factor
        start = pd.Timestamp("2026-10-01")
        self.assertEqual(season_factor("West", "Dog Shampoos", start, start), 1.0)
        self.assertLess(season_factor("West", "Dog Shampoos", pd.Timestamp("2026-10-30"), start), 0.95)

    def test_north_warm_products_rise_into_winter(self):
        from pipeline.generator.sales import season_factor
        start = pd.Timestamp("2026-10-01")
        self.assertGreater(season_factor("North", "Dog Broth", pd.Timestamp("2026-10-30"), start), 1.1)
        self.assertEqual(season_factor("South", "Dog Broth", pd.Timestamp("2026-10-30"), start), 1.0)


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestMonth(unittest.TestCase):
    def test_thirty_day_folders(self):
        names = [p.name for p in month_dir().iterdir() if p.is_dir()]
        self.assertEqual(len(names), DAYS)
        self.assertEqual(min(names), "2026-10-01")
        self.assertEqual(max(names), "2026-10-30")

    def test_west_shampoos_fall_back_as_the_monsoon_ends(self):
        ratio = window_ratio(["Dog Shampoos", "Cat Shampoos"], "West")
        self.assertLess(ratio, 0.95, f"west shampoo late/early against the rest: {ratio:.3f}")

    def test_north_warm_products_pick_up(self):
        ratio = window_ratio(["Dog Broth", "Pet Apparel", "Pet Beds"], "North")
        self.assertGreater(ratio, 1.05, f"north warm products late/early against the rest: {ratio:.3f}")

    def test_month_stays_in_a_band_around_the_real_day(self):
        s = blinkit_sales().groupby("day")["units"].sum()
        self.assertTrue(((s > 0.6 * s[1]) & (s < 1.6 * s[1])).all(), s.round().to_dict())

    def test_zepto_stock_moves_by_grn_minus_sales_all_month(self):
        grn = pd.read_csv(day(DAYS) / "Zepto GRN Dump.csv")
        grn_day = pd.to_datetime(grn["GRN Date"], utc=True).dt.strftime("%Y-%m-%d")
        before = float(pd.read_csv(day(1) / "Zepto Inventory Dump.csv")["Units"].sum())
        for n in range(2, DAYS + 1):
            folder = day(n)
            h = load.load_huft_offtake(folder)
            sold = float(h.loc[h["platform"] == "Zepto", "units"].sum())
            received = float(grn.loc[grn_day == folder.name, "GRN Quantity"].sum())
            after = float(pd.read_csv(folder / "Zepto Inventory Dump.csv")["Units"].sum())
            self.assertEqual(after, before + received - sold, folder.name)
            self.assertGreaterEqual(after, 0)
            before = after

    def test_four_scorecards_in_october(self):
        cards = [p for p in month_dir().rglob("Blinkit PO Fill Rate Scorecard - *.csv")]
        self.assertEqual(sorted(p.parent.name for p in cards), ["2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"])


if __name__ == "__main__":
    unittest.main()
