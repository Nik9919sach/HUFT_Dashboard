"""Warehouses in the supply files that are not in HUFT_Warehouse_City_Map get listed (Nikhil, 26 Dec 2026),
so a new warehouse the client adds never goes without a city unnoticed."""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline import warehouse_check as wc
from tests import real_data as rd


def write_map(folder, rows, fixes=()):
    """A small map in the real file's shape: two title rows, then the header on row 3."""
    path = Path(folder) / "HUFT_Warehouse_City_Map.xlsx"
    wm = pd.DataFrame(rows, columns=["Platform", "Warehouse name in file", "Serving city (cleaned)"])
    nf = pd.DataFrame(list(fixes), columns=["Platform", "Name in the platform file", "Standard name used"])
    with pd.ExcelWriter(path) as xl:
        wm.to_excel(xl, sheet_name="Warehouse map", startrow=2, index=False)
        nf.to_excel(xl, sheet_name="Name fixes", startrow=2, index=False)
    return path


class TestUnmappedWarehouses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        write_map(self.data, [("Zepto", "BLR-DRY-MH-ONE", "Bengaluru"), ("Instamart", "HYD IM5", "Hyderabad")],
                  fixes=[("Instamart", "BANGALORE", "Bengaluru")])
        pd.DataFrame({"Del Location": ["BLR-DRY-MH-ONE", "KTPL-PAT-DRY-MH-RAJPURA_3", "KTPL-PAT-DRY-MH-RAJPURA_3"]}) \
            .to_csv(self.data / "Zepto PO Dump.csv", index=False)
        pd.DataFrame({"FacilityName": ["HYD IM5", "BLR IM9"], "City": ["HYDERABAD", "BANGALORE"]}) \
            .to_csv(self.data / "Instamart PO Dump.csv", index=False)
        pd.DataFrame({"FacilityName": ["hyd im5", "XYZ 1"]}).to_csv(self.data / "Instamart GRN Dump.csv", index=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_warehouses_missing_from_the_map_are_listed(self):
        rows = wc.unmapped_warehouses(self.data)
        self.assertEqual(sorted(zip(rows["platform"], rows["warehouse"])),
                         [("Instamart", "BLR IM9"), ("Instamart", "XYZ 1"), ("Zepto", "KTPL-PAT-DRY-MH-RAJPURA_3")])

    def test_each_shows_the_city_the_dashboard_uses_now(self):
        rows = wc.unmapped_warehouses(self.data).set_index("warehouse")
        self.assertEqual(rows.loc["KTPL-PAT-DRY-MH-RAJPURA_3", "city_used"], "Rajpura")      # from the name
        self.assertEqual(rows.loc["BLR IM9", "city_used"], "Bengaluru")                      # platform city + fix
        self.assertEqual(rows.loc["XYZ 1", "city_used"], "Not mapped")
        self.assertFalse(rows.loc["XYZ 1", "guessed"])
        self.assertEqual(rows.loc["KTPL-PAT-DRY-MH-RAJPURA_3", "lines"], 2)

    def test_a_file_that_is_not_there_is_skipped(self):
        (self.data / "Instamart GRN Dump.csv").unlink()
        self.assertEqual(len(wc.unmapped_warehouses(self.data)), 2)

    def test_rebuild_writes_the_list_for_settings(self):
        out = self.data / "out"
        wc.write_check(self.data, out)
        got = wc.read_check(out)
        self.assertEqual(len(got), 3)
        self.assertEqual(json.loads((out / wc.OUT_FILE).read_text())["warehouses"][0]["platform"], "Instamart")

    def test_no_list_before_the_first_rebuild(self):
        self.assertIsNone(wc.read_check(self.data / "nothing"))

    def test_script_exit_code(self):
        from scripts import check_warehouses
        self.assertEqual(check_warehouses.main(["--data-dir", str(self.data)]), 1)
        write_map(self.data, [("Zepto", "BLR-DRY-MH-ONE", "Bengaluru"), ("Zepto", "KTPL-PAT-DRY-MH-RAJPURA_3", "Rajpura"),
                              ("Instamart", "HYD IM5", "Hyderabad"), ("Instamart", "BLR IM9", "Bengaluru"),
                              ("Instamart", "XYZ 1", "Delhi")])
        self.assertEqual(check_warehouses.main(["--data-dir", str(self.data)]), 0)


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestOnRealFiles(unittest.TestCase):
    def test_listed_warehouses_are_exactly_the_ones_the_map_lacks(self):
        from pipeline import supply
        mapping, _ = supply.load_city_map(rd.DATA_DIR)
        rows = wc.unmapped_warehouses(rd.DATA_DIR)
        for r in rows.itertuples():
            self.assertNotIn((r.platform, r.warehouse.upper()), mapping)
        lines = supply.supply_lines(rd.DATA_DIR)
        listed = {(r.platform, r.warehouse.upper()) for r in rows.itertuples()}
        for p, w in set(zip(lines["platform"], lines["warehouse"].str.upper())):
            self.assertTrue((p, w) in mapping or (p, w) in listed, f"{p} {w} neither mapped nor listed")


if __name__ == "__main__":
    unittest.main()
