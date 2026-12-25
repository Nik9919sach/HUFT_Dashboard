"""The client's final sales file (Dec 2026): one file for every platform and brand in place of the
four offtake files, the product master, the category size file and the city and state list.

Small made-up files here; tests/test_client_format_real.py checks the real 1 Oct file.
"""
import gzip
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import pandas as pd

from engine.loader import LoadError, install
from pipeline import client_format as cf
from pipeline import geo, load


def client_row(platform="Zepto", date="2026-10-01", city="Delhi", category="Dog Treats", pid="P1",
               item_id="I1", brand="KAGEN NATIT", qty="5", size="100", size_sp="80", state="delhi"):
    row = dict.fromkeys(cf.CLIENT_COLUMNS, "1")
    row.update({"Platform": platform, "Date": date, "City": city, "Category": category, "Product ID": pid,
                "Product Title": f"Product {pid}", "Grammage": "70 g", "Brand": brand, "Item ID": item_id,
                "Offtake (Qty)": qty, "Offtake (MRP)": "100", "Offtake (SP)": "80",
                "Est. Category Size": size, "Est. Category Size (SP)": size_sp, "State": state})
    return row


def write_client(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=cf.CLIENT_COLUMNS).to_csv(path, index=False)
    return path


def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return pd.read_csv(fh, dtype=str, keep_default_na=False)


DAY1 = [
    client_row(pid="P1", item_id="I1"),
    client_row(pid="P2", item_id="", brand="Other Brand", qty=""),                 # another brand
    client_row(pid="P1", item_id="I1", city="Agra", state="", size="50"),         # a city with no state
    client_row(platform="Blinkit", pid="B1", item_id="I9", category="Wet Cat Food", city="Agra", state=""),
]


class TestSplit(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame(DAY1, columns=cf.CLIENT_COLUMNS)

    def test_huft_rows_are_the_rows_with_an_item_id(self):
        self.assertEqual(cf.is_huft(self.frame).tolist(), [True, False, True, True])

    def test_product_master_marks_own_brand_from_the_item_id(self):
        master = cf.product_master(self.frame).set_index(["Platform", "Product ID"])
        self.assertEqual(master.loc[("Zepto", "P1"), cf.OWN_BRAND], "Yes")
        self.assertEqual(master.loc[("Zepto", "P2"), cf.OWN_BRAND], "No")
        self.assertEqual(len(master), 3)
        self.assertEqual(list(master.reset_index().columns), cf.MASTER_COLUMNS)

    def test_category_sizes_one_row_per_platform_date_city_category(self):
        sizes = cf.category_sizes(self.frame)
        self.assertEqual(len(sizes), 3)
        agra = sizes[(sizes["Platform"] == "Zepto") & (sizes["City"] == "Agra")]
        self.assertEqual(agra["Est. Category Size"].tolist(), ["50"])

    def test_city_keeps_a_state_when_any_row_has_one(self):
        rows = [client_row(city="Agra", state=""), client_row(city="Agra", state="uttar_pradesh")]
        cities = cf.city_states(pd.DataFrame(rows, columns=cf.CLIENT_COLUMNS))
        self.assertEqual(cities.to_dict("records"), [{"City": "Agra", "State": "uttar_pradesh"}])

    def test_merge_master_keeps_old_products_and_takes_new_details(self):
        old = cf.product_master(self.frame)
        new = cf.product_master(pd.DataFrame([client_row(pid="P1", brand="Renamed"), client_row(pid="P7", item_id="I7")],
                                             columns=cf.CLIENT_COLUMNS))
        merged = cf.merge_master(old, new).set_index(["Platform", "Product ID"])
        self.assertEqual(len(merged), 4)
        self.assertEqual(merged.loc[("Zepto", "P1"), "Brand"], "Renamed")
        self.assertIn(("Zepto", "P2"), merged.index)

    def test_merge_cities_fills_a_blank_state_later(self):
        old = pd.DataFrame([{"City": "Agra", "State": ""}, {"City": "Delhi", "State": "delhi"}])
        new = pd.DataFrame([{"City": "Agra", "State": "uttar_pradesh"}])
        merged = cf.merge_cities(old, new).set_index("City")["State"].to_dict()
        self.assertEqual(merged, {"Agra": "uttar_pradesh", "Delhi": "delhi"})

    def test_merge_cities_does_not_blank_a_known_state(self):
        old = pd.DataFrame([{"City": "Agra", "State": "uttar_pradesh"}])
        new = pd.DataFrame([{"City": "Agra", "State": ""}])
        self.assertEqual(cf.merge_cities(old, new)["State"].tolist(), ["uttar_pradesh"])

    def test_to_client_rebuilds_the_file_from_the_old_pieces(self):
        pieces = cf.split_old(self.frame)
        offtake = pd.concat(list(pieces.values()), ignore_index=True)
        self.assertEqual(list(offtake.columns), cf.OLD_OFFTAKE_COLUMNS)
        back = cf.to_client(offtake, cf.product_master(self.frame), cf.category_sizes(self.frame),
                            cf.city_states(self.frame))
        self.assertEqual(list(back.columns), cf.CLIENT_COLUMNS)
        key = ["Platform", "City", "Product ID"]
        a = back.sort_values(key).reset_index(drop=True)
        b = self.frame.sort_values(key).reset_index(drop=True)
        for c in ["Brand", "Item ID", "Est. Category Size", "Offtake (Qty)"]:
            self.assertEqual(a[c].tolist(), b[c].tolist(), c)

    def test_to_client_huft_only_drops_other_brands(self):
        offtake = pd.concat(list(cf.split_old(self.frame).values()), ignore_index=True)
        back = cf.to_client(offtake, cf.product_master(self.frame), cf.category_sizes(self.frame),
                            cf.city_states(self.frame), huft_only=True)
        self.assertEqual(sorted(back["Product ID"]), ["B1", "P1", "P1"])

    def test_split_old_puts_blinkit_dog_categories_in_the_dog_file(self):
        rows = [client_row(platform="Blinkit", category="Dry Dog Food", pid="D"),
                client_row(platform="Blinkit", category="Cat Litter", pid="C")]
        parts = cf.split_old(pd.DataFrame(rows, columns=cf.CLIENT_COLUMNS))
        self.assertEqual(parts["QC_Offtake_Fact_Blinkit_Dog.csv"]["Product ID"].tolist(), ["D"])
        self.assertEqual(parts["QC_Offtake_Fact_Blinkit_Cat_and_Other.csv"]["Product ID"].tolist(), ["C"])


class TestFolderWithOnlyTheClientFile(unittest.TestCase):
    """A data folder holding the client's files (no product master, no category size file)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        write_client(self.data / cf.CLIENT_SALES_FILE, DAY1)

    def tearDown(self):
        self.tmp.cleanup()

    def test_huft_rows_found_without_a_product_master(self):
        huft = load.load_huft_offtake(self.data)
        self.assertEqual(sorted(huft["product_id"]), ["B1", "P1", "P1"])
        self.assertEqual(huft["units"].sum(), 15.0)

    def test_product_details_come_from_the_rows(self):
        master = load.load_huft_master(self.data)
        self.assertEqual(sorted(master["product_id"]), ["B1", "P1"])
        self.assertEqual(set(master["brand"]), {"KAGEN NATIT"})

    def test_category_size_comes_from_the_rows(self):
        sizes = load.load_category_size(self.data)
        self.assertEqual(len(sizes), 3)

    def test_state_comes_from_the_rows_and_blanks_get_the_usual_fix(self):
        g = geo.load_geo(self.data).set_index("city")
        self.assertEqual(g.loc["Delhi", "state"], "Delhi")
        self.assertEqual(g.loc["Agra", "state"], "Other")    # Agra is not in the fix list

    def test_old_files_next_to_the_client_file_are_both_read(self):
        old = pd.DataFrame([dict(client_row(pid="OLD"), **{"Offtake (Qty)": "2"})])[cf.OLD_OFFTAKE_COLUMNS]
        old.to_csv(self.data / "QC_Offtake_Fact_Zepto.csv", index=False)
        pd.DataFrame([{"Platform": "Zepto", "Product ID": "OLD", "Brand": "KAGEN NATIT", "Product Title": "x",
                       "Grammage": "1", "Item ID": "I0", cf.OWN_BRAND: "Yes"}]).to_csv(self.data / load.PRODUCT_MASTER, index=False)
        huft = load.load_huft_offtake(self.data)
        self.assertEqual(sorted(set(huft["product_id"])), ["B1", "OLD", "P1"])


class TestEngineSplitsTheClientFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.data.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def drop(self, name, rows, when):
        src = write_client(self.root / "drive" / name, rows)
        return install(src, "category_offtake_share", cf.CLIENT_SALES_FILE, self.data, when)

    def test_one_file_becomes_the_pieces_the_pipeline_reads(self):
        target = self.drop("day1.csv", DAY1, datetime(2026, 10, 2, 6, 0))
        self.assertEqual(target.parent, self.data / "inbox" / "sales")
        sales = read_gz(target)
        self.assertEqual(list(sales.columns), list(load.KEEP_COLUMNS))
        self.assertEqual(sorted(sales["Product ID"]), ["B1", "P1", "P1"])    # HUFT rows only
        sizes = list((self.data / "inbox" / "category_size").glob("*.csv.gz"))
        self.assertEqual(len(sizes), 1)
        self.assertEqual(len(read_gz(sizes[0])), 3)
        master = pd.read_csv(self.data / load.PRODUCT_MASTER, dtype=str, keep_default_na=False)
        self.assertEqual(len(master), 3)
        cities = pd.read_csv(self.data / geo.CITY_STATE_MASTER, dtype=str, keep_default_na=False)
        self.assertEqual(sorted(cities["City"]), ["Agra", "Delhi"])
        self.assertFalse((self.data / "inbox" / "category_offtake_share").exists(), "the full file is not kept")

    def test_two_days_add_up_and_a_new_product_joins_the_master(self):
        self.drop("day1.csv", DAY1, datetime(2026, 10, 2, 6, 0))
        day2 = [client_row(date="2026-10-02", pid="P1"), client_row(date="2026-10-02", pid="P8", item_id="I8")]
        self.drop("day2.csv", day2, datetime(2026, 10, 3, 6, 0))
        huft = load.load_huft_offtake(self.data)
        self.assertEqual(sorted(huft["date"].unique()), ["2026-10-01", "2026-10-02"])
        self.assertIn("P8", set(huft["product_id"]))
        master = load.read_master(self.data)
        self.assertEqual(len(master), 4)          # P1, P2, B1 from day 1 and P8 from day 2

    def test_a_file_with_no_huft_rows_is_set_aside(self):
        with self.assertRaises(LoadError):
            self.drop("day1.csv", [client_row(item_id="")], datetime(2026, 10, 2, 6, 0))

    def test_a_sales_number_that_is_not_a_number_is_set_aside(self):
        with self.assertRaises(LoadError):
            self.drop("day1.csv", [client_row(qty="five")], datetime(2026, 10, 2, 6, 0))


class TestRecognition(unittest.TestCase):
    def test_the_client_file_is_recognised_as_daily_sales(self):
        from engine.signatures import CLIENT_SET, LABELS, recognise
        found = recognise(cf.CLIENT_COLUMNS)
        self.assertEqual(found.report_type, "category_offtake_share")
        self.assertEqual(LABELS["category_offtake_share"], "Daily sales, all platforms")
        self.assertEqual(len(CLIENT_SET), 10)


if __name__ == "__main__":
    unittest.main()
