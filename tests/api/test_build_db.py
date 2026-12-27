"""huft.db is built from the summary files the page reads today, so the grains and values are
already known to be right (design section 3). Row counts must match and a rebuild never doubles."""
import json
import sqlite3

import pandas as pd
import pytest

from api import build_db
from pipeline import summaries


def write_summaries(d):
    sales = pd.DataFrame([
        ["2026-10-01", "Blinkit", "Delhi", 0, 100.0, 80.0, 2, 1.5, 180.0, 2, 90.0, 1],
        ["2026-10-01", "Zepto", "Pune", 1, 50.0, 50.0, 1, 1.0, 100.0, 1, 50.0, 1],
        ["2026-10-02", "Blinkit", "Delhi", 0, 10.0, 9.0, 1, 0.5, 70.0, 1, 80.0, 1],
    ], columns=summaries.PRODUCT_SALES_COLUMNS)
    listing = pd.DataFrame([
        ["2026-10-01", "Blinkit", "Delhi", "B1", "Dog Food", 170.0, 2],
        ["2026-10-02", "Blinkit", "Delhi", "B1", "Dog Food", 80.0, 1],
    ], columns=summaries.LISTING_GRAIN + ["listing_sum", "listing_count"])
    sizes = pd.DataFrame([["2026-10-01", "Blinkit", "Delhi", "Dog Food", 1000.0]],
                         columns=summaries.SIZE_GRAIN + ["category_size_sp"])
    supply = pd.DataFrame([["2026-09-20", "Zepto", "Pune", 1, 2, 10, 8, 7, 10, 7, 3, 4.0, 2]],
                          columns=summaries.SUPPLY_COLUMNS)
    products = pd.DataFrame([[0, "Blinkit", "id0", "it0", "B1", "Dog Food", "Chicken", "1 kg", 0],
                             [1, "Zepto", "id1", "it1", "B2", "Cat Food", "Fish", "400 g", 1]],
                            columns=["product", "platform", "product_id", "item_id", "brand", "category", "variant", "size", "group"])
    summaries.write_summary_json(sales, d / "sales.json", coded=summaries.SALES_CODED)
    summaries.write_summary_json(listing, d / "listing.json", coded=summaries.LISTING_CODED)
    summaries.write_summary_json(sizes, d / "sizes.json", coded=summaries.SIZES_CODED)
    summaries.write_summary_json(supply, d / "supply.json", date_column="po_date")
    summaries.write_products_json(products, d / "products.json")
    (d / "geo.json").write_text(json.dumps({"regions": ["North", "West"], "states": [],
                                            "cities": {"Delhi": ["Delhi", "North"], "Pune": ["Maharashtra", "West"]}}))


@pytest.fixture
def built(tmp_path):
    src = tmp_path / "summaries"
    src.mkdir()
    write_summaries(src)
    db = tmp_path / "huft.db"
    build_db.build(src, db)
    return src, db


def counts(db):
    c = sqlite3.connect(db)
    out = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
           for t in ("fact_sales", "fact_listing", "fact_size", "fact_supply", "dim_product", "dim_city")}
    c.close()
    return out


def test_row_counts_match_the_summary_files(built):
    _, db = built
    assert counts(db) == {"fact_sales": 3, "fact_listing": 2, "fact_size": 1, "fact_supply": 1,
                          "dim_product": 2, "dim_city": 2}


def test_coded_columns_are_turned_back_into_text(built):
    _, db = built
    c = sqlite3.connect(db)
    assert c.execute("SELECT date, platform, city, product, gmv, units FROM fact_sales ORDER BY date, platform").fetchall() == [
        ("2026-10-01", "Blinkit", "Delhi", "0", 100.0, 2), ("2026-10-01", "Zepto", "Pune", "1", 50.0, 1),
        ("2026-10-02", "Blinkit", "Delhi", "0", 10.0, 1)]
    assert c.execute("SELECT platform, variant, brand, category, variant_name, size, grp FROM dim_product ORDER BY variant").fetchall() == [
        ("Blinkit", "0", "B1", "Dog Food", "Chicken", "1 kg", "0"), ("Zepto", "1", "B2", "Cat Food", "Fish", "400 g", "1")]
    assert c.execute("SELECT city, state, region FROM dim_city ORDER BY city").fetchall() == [
        ("Delhi", "Delhi", "North"), ("Pune", "Maharashtra", "West")]


def test_products_carry_the_ids_that_join_them_to_supply(built):
    _, db = built
    c = sqlite3.connect(db)
    assert c.execute("SELECT variant, product_id, item_id FROM dim_product ORDER BY variant").fetchall() == [
        ("0", "id0", "it0"), ("1", "id1", "it1")]


def test_products_built_before_the_ids_still_load(built, tmp_path):
    src, db = built
    old = json.loads((src / "products.json").read_text())
    keep = [i for i, c in enumerate(old["columns"]) if c not in ("product_id", "item_id")]
    (src / "products.json").write_text(json.dumps({"columns": [old["columns"][i] for i in keep],
                                                   "rows": [[r[i] for i in keep] for r in old["rows"]]}))
    build_db.build(src, db)
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM dim_product WHERE item_id IS NULL").fetchone() == (2,)


def test_meta_has_dates_and_a_version(built):
    _, db = built
    m = dict(sqlite3.connect(db).execute("SELECT key, value FROM meta"))
    assert m["min_date"] == "2026-10-01" and m["max_date"] == "2026-10-02"
    assert int(m["data_version"]) > 0 and m["last_run_at"]


def test_building_twice_never_doubles(built):
    src, db = built
    before = counts(db)
    v1 = int(dict(sqlite3.connect(db).execute("SELECT key, value FROM meta"))["data_version"])
    build_db.build(src, db)
    assert counts(db) == before
    v2 = int(dict(sqlite3.connect(db).execute("SELECT key, value FROM meta"))["data_version"])
    assert v2 > v1
