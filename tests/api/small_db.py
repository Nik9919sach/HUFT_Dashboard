"""A small huft.db whose answers are worked out by hand in test_metrics.py."""
from api import db as dbmod
from api import loader

PRODUCTS = [  # platform, variant, brand, category, group
    ("Blinkit", "0", "B1", "Dog Food", "0"),
    ("Blinkit", "1", "B1", "Dog Food", "0"),
    ("Zepto", "2", "B1", "Dog Food", "0"),
    ("Zepto", "3", "B2", "Cat Food", "1"),
]
SALES = {  # date, platform, city, product, gmv, net, units, uwd, osa_x_units, osa_units, listing_sum, listing_count
    "2026-10-01": [("2026-10-01", "Blinkit", "Delhi", "0", 1000.0, 800.0, 10, 8.0, 900.0, 10, 90.0, 1),
                   ("2026-10-01", "Blinkit", "Pune", "1", 500.0, 450.0, 5, 4.5, 400.0, 5, 50.0, 1),
                   ("2026-10-01", "Zepto", "Delhi", "2", 300.0, 240.0, 3, 2.0, 300.0, 3, 100.0, 1)],
    "2026-10-02": [("2026-10-02", "Zepto", "Pune", "3", 200.0, 200.0, 2, 2.0, 100.0, 2, 40.0, 1)],
}
LISTED = {  # listed, nothing sold: date, platform, city, product, listing_sum, listing_count
    "2026-10-01": [("2026-10-01", "Blinkit", "Delhi", "1", 80.0, 1),
                   ("2026-10-01", "Blinkit", "Pune", "0", 0.0, 1),
                   ("2026-10-01", "Zepto", "Pune", "2", 30.0, 1)],
}
LISTING = {
    "2026-10-01": [("2026-10-01", "Blinkit", "Delhi", "B1", "Dog Food", 170.0, 2, 10000.0),
                   ("2026-10-01", "Blinkit", "Pune", "B1", "Dog Food", 50.0, 2, 5000.0),
                   ("2026-10-01", "Zepto", "Delhi", "B1", "Dog Food", 100.0, 1, 3000.0),
                   ("2026-10-01", "Zepto", "Pune", "B1", "Dog Food", 30.0, 1, 2000.0)],
    "2026-10-02": [("2026-10-02", "Zepto", "Pune", "B2", "Cat Food", 40.0, 1, 1000.0)],
}
SIZES = {
    "2026-10-01": [("2026-10-01", "Blinkit", "Delhi", "Dog Food", 10000.0),
                   ("2026-10-01", "Blinkit", "Pune", "Dog Food", 5000.0),
                   ("2026-10-01", "Zepto", "Delhi", "Dog Food", 3000.0),
                   ("2026-10-01", "Zepto", "Pune", "Dog Food", 2000.0)],
    "2026-10-02": [("2026-10-02", "Zepto", "Pune", "Cat Food", 1000.0)],
}
SUPPLY = {
    "2026-09-20": [("2026-09-20", "Zepto", "Pune", 2, 3, 100, 90, 80, 100, 80, 20, 9.0, 3)],
    "2026-09-21": [("2026-09-21", "Instamart", "Delhi", 1, 1, 50, 0, 50, 50, 50, 0, 0.0, 0)],
}


def make(path):
    conn = dbmod.open_data_rw(str(path))
    dbmod.init_data_schema(conn)
    for table, days in (("fact_sales", SALES), ("fact_listed", LISTED), ("fact_listing", LISTING), ("fact_size", SIZES), ("fact_supply", SUPPLY)):
        for day, rows in days.items():
            if table == "fact_listed":
                rows = [(*r, 0.0, 0) for r in rows]        # no availability in these small answers
            loader.replace_day(conn, table, day, rows)
    conn.executemany("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                     "VALUES(?,?,?,?,?,?,?,?)", [(p, v, v, b, c, "Var " + v, "1 kg", g) for p, v, b, c, g in PRODUCTS])
    conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)",
                     [("Delhi", "Delhi", "North"), ("Pune", "Maharashtra", "West")])
    conn.close()
    return str(path)
