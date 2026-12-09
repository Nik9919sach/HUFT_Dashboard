"""Rules 14 to 16: the numbers move like a real business, and the run is repeatable.

Regional seasons (monsoon shampoos in the west, summer products in the north) need
30 days and are tested in stage 3, not on the 7 day run.
"""
import hashlib
import tempfile
import unittest
from pathlib import Path

from pipeline import load
from tests import real_data as rd
from tests.generator import gen_fixture as g

LAST = 7


def daily_units():
    rows = {}
    for n in range(1, LAST + 1):
        huft = load.load_huft_offtake(g.day_dir(n))
        rows[n] = huft.groupby("platform")["units"].sum().to_dict()
    return rows


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestRealism(unittest.TestCase):
    def test_daily_units_stay_in_a_band_around_the_real_day(self):
        base = daily_units()[1]
        for n, per in daily_units().items():
            for platform, units in per.items():
                self.assertGreater(units, 0.5 * base[platform], f"day {n} {platform} too low")
                self.assertLess(units, 2.0 * base[platform], f"day {n} {platform} too high")

    def test_sales_do_not_drift_away_from_the_real_level(self):
        # The week should average close to the real day, not slide away from it.
        days = daily_units()
        for platform in ["Blinkit", "Zepto", "Instamart"]:
            later = [days[n][platform] for n in range(2, LAST + 1)]
            mean = sum(later) / len(later)
            self.assertLess(abs(mean / days[1][platform] - 1), 0.12,
                            f"{platform}: days 2 to 7 average {mean:.0f} vs real {days[1][platform]:.0f}")
            self.assertGreater(days[LAST][platform], 0.85 * days[1][platform],
                               f"{platform}: last day {days[LAST][platform]:.0f} has slid too far")

    def test_asp_stays_close_to_the_real_day(self):
        # Price per unit should not jump because the product mix shifts to dear products.
        def asp(n):
            h = load.load_huft_offtake(g.day_dir(n))
            t = h.groupby("platform")[["net_sales", "units"]].sum()
            return (t["net_sales"] / t["units"]).to_dict()
        base = asp(1)
        for n in range(2, LAST + 1):
            for platform, value in asp(n).items():
                self.assertLess(abs(value / base[platform] - 1), 0.08,
                                f"day {n} {platform}: ASP {value:.0f} vs real {base[platform]:.0f}")

    def test_category_size_moves_with_the_day(self):
        import pandas as pd
        real = pd.read_csv(rd.DATA_DIR / g.CATEGORY_SIZE)["Est. Category Size"].sum()
        for n in range(2, LAST + 1):
            got = g.read(n, g.CATEGORY_SIZE)["Est. Category Size"].sum()
            self.assertLess(abs(got / real - 1), 0.25, f"day {n}: category size {got:.0f} vs real {real:.0f}")
        self.assertNotEqual(g.read(2, g.CATEGORY_SIZE)["Est. Category Size"].sum(), real)

    def test_days_are_not_copies_of_each_other(self):
        for platform in ["Blinkit", "Zepto", "Instamart"]:
            series = [per[platform] for per in daily_units().values()]
            self.assertGreater(len(set(series)), 3, f"{platform}: daily units barely change")

    def test_weekend_differs_from_weekdays(self):
        # 1 Oct 2026 is a Thursday, so days 3 and 4 are Saturday and Sunday.
        blinkit = {n: per["Blinkit"] for n, per in daily_units().items()}
        weekday = sum(blinkit[n] for n in (2, 5, 6, 7)) / 4
        weekend = sum(blinkit[n] for n in (3, 4)) / 2
        self.assertGreater(abs(weekend - weekday) / weekday, 0.02)

    def test_out_of_stock_share_changes_from_day_to_day(self):
        shares = []
        for n in range(1, LAST + 1):
            huft = load.load_huft_offtake(g.day_dir(n))
            blinkit = huft[huft["platform"] == "Blinkit"]
            shares.append(float((blinkit["wt_osa_pct"] == 0).mean()))
        self.assertGreater(max(shares) - min(shares), 0.005)

    def test_same_seed_gives_identical_files(self):
        out = g.run_generator(tempfile.mkdtemp(prefix="huft_gen_again_"), days=3, seed=g.SEED)
        for n in (2, 3):
            for name in g.ALL_FILES:
                a = (g.day_dir(n) / name).read_bytes()
                b = (out / g.day_dir(n).name / name).read_bytes()
                self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest(), f"day {n} {name}")

    def test_different_seed_gives_different_sales(self):
        out = g.run_generator(tempfile.mkdtemp(prefix="huft_gen_other_"), days=2, seed=g.SEED + 1)
        name = "QC_Offtake_Fact_Zepto.csv"
        self.assertNotEqual((g.day_dir(2) / name).read_bytes(), (out / g.day_dir(2).name / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
