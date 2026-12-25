"""Product filter (brand > category > variant): the product list and the summaries behind it.

Plan: docs/product-filter-plan.md. A variant is one platform's listing of a product
(platform + product ID). Brand, title and pack size come from the product master,
the category from the offtake files.
"""
import unittest

import pandas as pd

from pipeline import formulas as f
from pipeline import products as p
from pipeline import summaries as s
from tests import real_data as rd


def offtake(*records):
    """platform, city, category, product_id, gmv, net_sales, units, wt_discount_pct, wt_osa_pct, ds_listing_pct"""
    df = pd.DataFrame(records, columns=["platform", "city", "category", "product_id", "gmv", "net_sales", "units",
                                        "wt_discount_pct", "wt_osa_pct", "ds_listing_pct"])
    df["date"] = "2026-10-01"
    return df


def master(*records):
    """platform, product_id, brand, title, size"""
    return pd.DataFrame(records, columns=["platform", "product_id", "brand", "title", "size"])


class TestVariantName(unittest.TestCase):
    def test_brand_name_is_taken_off_the_front(self):
        self.assertEqual(p.variant_name("KAGEN NATIT Product 94D8BL", "KAGEN NATIT"), "Product 94D8BL")

    def test_title_without_the_brand_is_kept(self):
        self.assertEqual(p.variant_name("Product 2GWZH6", "KAGEN NATIT"), "Product 2GWZH6")

    def test_brand_in_the_middle_is_left_alone(self):
        self.assertEqual(p.variant_name("Treat by KAGEN NATIT", "KAGEN NATIT"), "Treat by KAGEN NATIT")

    def test_missing_title_falls_back_to_the_product_id(self):
        self.assertEqual(p.variant_name(None, "KAGEN NATIT", "12345"), "Product 12345")


class TestProductList(unittest.TestCase):
    def setUp(self):
        self.huft = offtake(
            ("Zepto", "Delhi", "Dog Treats", "A", 100.0, 80.0, 2, 20.0, 90.0, 50.0),
            ("Zepto", "Pune", "Dog Treats", "A", 50.0, 50.0, 1, 0.0, 80.0, 40.0),
            ("Zepto", "Delhi", "Cat Litter", "B", 0.0, 0.0, 0, None, None, 30.0),   # listed, never sold
            ("Blinkit", "Delhi", "Dog Treats", "A", 10.0, 9.0, 1, 10.0, 100.0, 70.0),  # same ID, other platform
        )
        self.master = master(
            ("Zepto", "A", "KAGEN NATIT", "KAGEN NATIT Product A1", "300 g"),
            ("Zepto", "B", "KAGEN NATIT", "KAGEN NATIT Product B1", "5 kg"),
            ("Blinkit", "A", "Mumuz Kinefe", "Product Z9", "1 pc"),
        )
        self.products = p.build_products(self.huft, self.master)

    def test_one_row_per_platform_and_product_that_sold(self):
        keys = list(zip(self.products["platform"], self.products["product_id"]))
        self.assertEqual(sorted(keys), [("Blinkit", "A"), ("Zepto", "A")])

    def test_brand_category_name_and_size_are_attached(self):
        z = self.products.set_index(["platform", "product_id"]).loc[("Zepto", "A")]
        self.assertEqual(z["brand"], "KAGEN NATIT")
        self.assertEqual(z["category"], "Dog Treats")
        self.assertEqual(z["variant"], "Product A1")
        self.assertEqual(z["size"], "300 g")

    def test_products_are_numbered_from_zero_in_order(self):
        self.assertEqual(list(self.products["product"]), list(range(len(self.products))))

    def test_every_product_has_a_group_for_its_brand_and_category(self):
        self.assertTrue((self.products["group"] >= 0).all())
        self.assertNotEqual(*self.products["group"].tolist())   # different brands, so different groups


class TestProductSummaries(unittest.TestCase):
    def setUp(self):
        self.huft = offtake(
            ("Zepto", "Delhi", "Dog Treats", "A", 100.0, 80.0, 2, 20.0, 90.0, 50.0),
            ("Zepto", "Delhi", "Dog Treats", "C", 40.0, 40.0, 1, 0.0, 60.0, 30.0),
            ("Zepto", "Pune", "Dog Treats", "A", 50.0, 50.0, 1, 0.0, None, 40.0),
            ("Zepto", "Delhi", "Cat Litter", "B", 0.0, 0.0, 0, None, None, 10.0),
            ("Zepto", "Pune", "Cat Litter", "B", 0.0, 0.0, 0, None, None, None),
        )
        self.master = master(
            ("Zepto", "A", "KAGEN NATIT", "KAGEN NATIT Product A1", "300 g"),
            ("Zepto", "B", "KAGEN NATIT", "KAGEN NATIT Product B1", "5 kg"),
            ("Zepto", "C", "KAGEN NATIT", "Product C1", "1 kg"),
        )
        self.products = p.build_products(self.huft, self.master)
        self.sales = s.build_product_sales_summary(self.huft, self.products)
        self.listing = s.build_listing_summary(self.huft, self.master)

    def test_sales_keep_only_sold_rows_one_per_date_platform_city_product(self):
        self.assertEqual(len(self.sales), 3)
        self.assertFalse(self.sales.duplicated(["date", "platform", "city", "product"]).any())

    def test_listed_keeps_cities_where_a_variant_is_listed_but_sold_nothing(self):
        # Excel: a SKU's listing and category size count every city where it is listed, sold or not.
        huft = pd.concat([self.huft, offtake(("Zepto", "Mumbai", "Dog Treats", "A", 0.0, 0.0, 0, None, 70.0, 20.0),
                                             ("Zepto", "Kochi", "Dog Treats", "A", 0.0, 0.0, 0, None, None, None))])
        products = p.build_products(huft, self.master)
        listed = s.build_listed_summary(huft, products)
        self.assertEqual(list(listed.columns), s.LISTED_COLUMNS)
        # B never sold anywhere, so it is no variant; A is listed in Mumbai and Kochi without a sale.
        self.assertEqual(sorted(listed["city"]), ["Kochi", "Mumbai"])
        by_city = listed.set_index("city")
        self.assertEqual((by_city.loc["Mumbai", "listing_sum"], by_city.loc["Mumbai", "listing_count"]), (20.0, 1))
        self.assertEqual((by_city.loc["Kochi", "listing_sum"], by_city.loc["Kochi", "listing_count"]), (0.0, 0))
        # Availability is kept too: listed, on the shelf 70% of the time, and still nothing sold.
        self.assertEqual((by_city.loc["Mumbai", "osa_sum"], by_city.loc["Mumbai", "osa_count"]), (70.0, 1))
        self.assertEqual((by_city.loc["Kochi", "osa_sum"], by_city.loc["Kochi", "osa_count"]), (0.0, 0))

    def test_sales_columns_are_additive(self):
        self.assertAlmostEqual(self.sales["gmv"].sum(), 190.0)
        self.assertAlmostEqual(self.sales["net_sales"].sum(), 170.0)
        self.assertEqual(self.sales["units"].sum(), 4)
        self.assertAlmostEqual(self.sales["units_without_discount"].sum(), 2 * 0.8 + 1 + 1)
        self.assertAlmostEqual(self.sales["osa_x_units"].sum(), 2 * 90 + 1 * 60)
        self.assertAlmostEqual(self.sales["osa_units"].sum(), 3)

    def test_sales_carry_listing_of_the_selling_rows_for_variant_picks(self):
        self.assertAlmostEqual(self.sales["listing_sum"].sum(), 50 + 30 + 40)
        self.assertEqual(self.sales["listing_count"].sum(), 3)

    def test_listing_counts_every_row_with_a_value_including_unsold(self):
        self.assertAlmostEqual(self.listing["listing_sum"].sum(), 50 + 30 + 40 + 10)
        self.assertEqual(self.listing["listing_count"].sum(), 4)
        self.assertFalse(self.listing.duplicated(["date", "platform", "city", "brand", "category"]).any())

    def test_listing_keeps_brands_and_categories_that_never_sold(self):
        # Cat Litter never sold, but the Excel averages listing over it too.
        self.assertIn("Cat Litter", set(self.listing["category"]))

    def test_category_size_keeps_every_combination_where_huft_is_listed(self):
        sizes = pd.DataFrame({
            "Platform": ["Zepto", "Zepto", "Zepto"], "City": ["Delhi", "Delhi", "Pune"],
            "Category": ["Dog Treats", "Cat Litter", "Dog Treats"], "Date": "2026-10-01",
            "Est. Category Size (SP)": [1000.0, 5000.0, 90.0], "Est. Category Size": 0.0,
        })
        out = s.build_category_size_summary(self.huft, sizes)
        # Cat Litter is listed (product B) but sold nothing: the Excel still adds its size.
        # Pune Cat Litter has no size row, so it counts as 0.
        self.assertEqual(sorted(zip(out["city"], out["category"])),
                         [("Delhi", "Cat Litter"), ("Delhi", "Dog Treats"), ("Pune", "Cat Litter"), ("Pune", "Dog Treats")])
        self.assertAlmostEqual(out["category_size_sp"].sum(), 6090.0)


@unittest.skipUnless(rd.HAS_DATA, rd.NO_DATA_REASON)
class TestProductsOnRealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pipeline import load
        cls.huft = rd.huft_offtake()
        cls.master = load.load_huft_master(rd.DATA_DIR)
        cls.products = p.build_products(cls.huft, cls.master)
        cls.sales = s.build_product_sales_summary(cls.huft, cls.products)
        categories = pd.read_csv(rd.DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
        cls.old = s.build_sales_summary(cls.huft, categories)
        cls.listing = s.build_listing_summary(cls.huft, cls.master)
        cls.sizes = s.build_category_size_summary(cls.huft, categories)

    def test_every_sold_huft_row_has_a_product(self):
        sold = self.huft[self.huft["units"] > 0]
        keys = set(zip(self.products["platform"], self.products["product_id"]))
        missing = [k for k in zip(sold["platform"], sold["product_id"]) if k not in keys]
        self.assertEqual(missing, [])

    def test_250_variants_in_5_brands_on_1_oct(self):
        self.assertEqual(len(self.products), 250)
        self.assertEqual(self.products["brand"].nunique(), 5)

    def test_product_sales_add_up_to_the_check_numbers(self):
        g = rd.golden()["all_platforms"]
        self.assertEqual(rd.rounded(self.sales["gmv"].sum(), 0), g["gmv_mrp"])
        self.assertEqual(rd.rounded(self.sales["net_sales"].sum(), 0), g["net_sales"])
        self.assertEqual(rd.rounded(self.sales["units"].sum(), 0), g["units_sold"])
        self.assertEqual(rd.rounded(self.sales["units_without_discount"].sum(), 0), g["units_without_discount"])
        self.assertEqual(self.sales["city"].nunique(), g["cities_where_sold"])

    def test_each_platform_adds_up_to_its_check_numbers(self):
        for platform, g in rd.golden()["platforms"].items():
            rows = self.sales[self.sales["platform"] == platform]
            with self.subTest(platform=platform):
                self.assertEqual(rd.rounded(rows["net_sales"].sum(), 0), g["net_sales"])
                self.assertEqual(rd.rounded(rows["units"].sum(), 0), g["units_sold"])
                self.assertEqual(rows["city"].nunique(), g["cities_where_sold"])

    def test_osa_listing_and_category_size_match_the_city_summary(self):
        self.assertAlmostEqual(self.sales["osa_x_units"].sum(), self.old["osa_x_units"].sum(), places=4)
        self.assertAlmostEqual(self.sales["osa_units"].sum(), self.old["osa_units"].sum(), places=6)
        self.assertAlmostEqual(self.listing["listing_sum"].sum(), self.old["listing_sum"].sum(), places=4)
        self.assertEqual(self.listing["listing_count"].sum(), self.old["listing_count"].sum())
        # Category size now covers every listed city and category (the Excel rule), so it is at least
        # the old sold-only total and equals the raw sizes of every listed combination.
        self.assertGreaterEqual(self.sizes["category_size_sp"].sum(), self.old["category_size_sp"].sum() - 0.01)
        cats = pd.read_csv(rd.DATA_DIR / "QC_Category_Size.csv", dtype={"Date": str})
        cats = cats.rename(columns={"Date": "date", "Platform": "platform", "City": "city", "Category": "category"})
        cats["date"] = cats["date"].str.slice(0, 10)
        listed = self.huft[["date", "platform", "city", "category"]].drop_duplicates()
        want = listed.merge(cats, on=["date", "platform", "city", "category"])["Est. Category Size (SP)"].astype(float).sum()
        self.assertAlmostEqual(self.sizes["category_size_sp"].sum(), want, places=2)

    def test_brand_totals_equal_the_raw_rows(self):
        joined = self.huft.merge(self.master[["platform", "product_id", "brand"]], on=["platform", "product_id"])
        by_product = self.sales.merge(self.products[["product", "brand", "category"]], on="product")
        for brand, raw in joined.groupby("brand"):
            got = by_product[by_product["brand"] == brand]
            want = f.top_line(raw)
            with self.subTest(brand=brand):
                self.assertAlmostEqual(got["net_sales"].sum(), want["net_sales"], places=2)
                self.assertAlmostEqual(got["units"].sum(), want["units_sold"], places=6)
                self.assertEqual(got["city"].nunique(), want["cities_where_sold"])

    def test_category_totals_equal_the_raw_rows(self):
        by_product = self.sales.merge(self.products[["product", "category"]], on="product")
        for category, raw in self.huft.groupby("category"):
            want = f.top_line(raw)
            if not want["units_sold"]:
                continue
            got = by_product[by_product["category"] == category]
            with self.subTest(category=category):
                self.assertAlmostEqual(got["net_sales"].sum(), want["net_sales"], places=2)
                self.assertEqual(got["city"].nunique(), want["cities_where_sold"])

    def test_brand_listing_equals_the_excel_rule_on_raw_rows(self):
        joined = self.huft.merge(self.master[["platform", "product_id", "brand"]], on=["platform", "product_id"])
        for brand, raw in joined.groupby("brand"):
            rows = self.listing[self.listing["brand"] == brand]
            want = f.dark_store_listing(raw)
            got = rows["listing_sum"].sum() / rows["listing_count"].sum() if rows["listing_count"].sum() else None
            with self.subTest(brand=brand):
                if want is None:
                    self.assertIsNone(got)
                else:
                    self.assertAlmostEqual(got, want, places=6)


if __name__ == "__main__":
    unittest.main()
