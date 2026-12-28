"""Region -> state -> city filters.

Checks that every city on the page has a state and a region, and that region and
state totals add up to the Excel HUFT totals sheet (HUFT_SKUJurney_Dashboard_Final.xlsx).
"""
import unittest

import pandas as pd

from pipeline import formulas as f
from pipeline import geo
from tests import real_data as rd


class TestNames(unittest.TestCase):
    def test_state_codes_become_readable_names(self):
        self.assertEqual(geo.state_name("andhra_pradesh"), "Andhra Pradesh")
        self.assertEqual(geo.state_name("jammu_and_kashmir"), "Jammu and Kashmir")
        self.assertEqual(geo.state_name(None), "Other")

    def test_every_state_has_one_of_four_regions(self):
        self.assertEqual(set(geo.REGION_OF_STATE.values()), {"North", "South", "East", "West"})

    def test_state_fixes_point_at_known_states(self):
        for city, code in geo.STATE_FIXES.items():
            with self.subTest(city=city):
                self.assertIn(code, geo.REGION_OF_STATE)


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestGeoOnRealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geo = geo.load_geo(rd.DATA_DIR).set_index("city")
        cls.huft = rd.huft_offtake()
        from pipeline import supply
        cls.supply_cities = set(supply.supply_lines(rd.DATA_DIR)["city"])
        totals = pd.read_excel(rd.EXCEL_FILE, sheet_name="HUFT totals", header=2)
        totals = totals.dropna(subset=["Platform", "City"])
        cls.excel = totals.rename(columns={"HUFT units sold": "units", "HUFT net sales": "net"})

    def test_every_sales_and_supply_city_has_a_state_and_region(self):
        cities = set(self.huft["city"]) | self.supply_cities
        missing = sorted(c for c in cities if c not in self.geo.index)
        self.assertEqual(missing, [])
        other = sorted(c for c in cities if self.geo.loc[c, "region"] == "Other" and c != "Others")
        self.assertEqual(other, [])

    def cities_where(self, column, value):
        return sorted(self.geo.index[self.geo[column] == value])

    def test_each_region_matches_the_excel_totals_sheet(self):
        excel = self.excel.copy()
        excel["region"] = excel["City"].map(self.geo["region"])
        for region in geo.REGIONS:
            want = excel[excel["region"] == region]
            got = f.top_line(self.huft, cities=self.cities_where("region", region))
            with self.subTest(region=region):
                self.assertEqual(got["units_sold"], want["units"].sum())
                self.assertAlmostEqual(got["net_sales"], want["net"].sum(), delta=0.5)     # the Excel rows are rounded, the client file is not

    def test_states_match_the_excel_totals_sheet(self):
        excel = self.excel.copy()
        excel["state"] = excel["City"].map(self.geo["state"])
        for state in ["Gujarat", "Karnataka", "Maharashtra", "Delhi", "West Bengal"]:
            want = excel[excel["state"] == state]
            got = f.top_line(self.huft, cities=self.cities_where("state", state))
            with self.subTest(state=state):
                self.assertEqual(got["units_sold"], want["units"].sum())
                self.assertAlmostEqual(got["net_sales"], want["net"].sum(), delta=0.5)     # the Excel rows are rounded, the client file is not

    def test_four_regions_add_up_to_the_whole(self):
        total = f.top_line(self.huft)
        parts = [f.top_line(self.huft, cities=self.cities_where("region", r)) for r in geo.REGIONS + ["Other"]]
        self.assertEqual(sum(p["units_sold"] for p in parts), total["units_sold"])
        self.assertAlmostEqual(sum(p["net_sales"] for p in parts), total["net_sales"], places=2)


if __name__ == "__main__":
    unittest.main()
