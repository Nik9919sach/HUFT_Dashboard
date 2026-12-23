"""A made-up huft.db for the insight rules (tests/api/test_insights.py). No client data.

Four months, 1 Jul to 31 Oct 2026, every day. Sales grow each month (so monthly net sales rise
three months in a row), and a few events are planted in the week of 25 to 31 Oct against the week
before, so each rule has something to find:
- Hyderabad sells 40% less and its OSA falls 20 points (biggest city drop, stock with sales drop);
- variant 3 (Brand B, Cat Food, Blinkit) sells 60% less (biggest variant drop);
- Noida sells half as much on Instamart, with no stock problem (the next city drop);
- Zepto discounts deeper (discount goes up, Zepto moves it most);
- Chennai's OSA is far below the other cities all the time;
- Zepto's closed POs fill 80% (fill rate below 85%);
- Instamart's OSA sits at 70% (shelf availability below 80%) and its listing at 30% (thin listing).
"""
import datetime

from api import db as dbmod
from api import loader

START, END = datetime.date(2026, 7, 1), datetime.date(2026, 10, 31)
EVENT_FROM = datetime.date(2026, 10, 25)
CITIES = {"Mumbai": ("Maharashtra", "West"), "Pune": ("Maharashtra", "West"), "Delhi": ("Delhi", "North"),
          "Noida": ("Uttar Pradesh", "North"), "Chennai": ("Tamil Nadu", "South"), "Hyderabad": ("Telangana", "South")}
CITY_SIZE = {"Mumbai": 5, "Pune": 2, "Delhi": 4, "Noida": 1.5, "Chennai": 2.5, "Hyderabad": 3}
PRODUCTS = [  # platform, variant, brand, category, group
    ("Blinkit", "0", "Brand A", "Dog Food", "0"),
    ("Blinkit", "1", "Brand A", "Dog Food", "0"),
    ("Blinkit", "2", "Brand A", "Cat Food", "1"),
    ("Blinkit", "3", "Brand B", "Cat Food", "2"),
    ("Zepto", "4", "Brand A", "Dog Food", "3"),
    ("Zepto", "5", "Brand B", "Cat Food", "4"),
    ("Instamart", "6", "Brand A", "Dog Food", "5"),
]
BASE_UNITS = {"0": 6, "1": 4, "2": 3, "3": 5, "4": 4, "5": 2, "6": 3}
MRP = {"0": 500, "1": 300, "2": 400, "3": 250, "4": 500, "5": 250, "6": 500}
DISCOUNT = {"Blinkit": 0.20, "Zepto": 0.22, "Instamart": 0.10}
OSA = {"Blinkit": 92.0, "Zepto": 90.0, "Instamart": 70.0}
LISTING = {"Blinkit": 80.0, "Zepto": 70.0, "Instamart": 30.0}
MONTH_GROWTH = {7: 1.0, 8: 1.1, 9: 1.2, 10: 1.3}


def _days():
    d = START
    while d <= END:
        yield d
        d += datetime.timedelta(days=1)


def _rows(day):
    iso = day.isoformat()
    event = day >= EVENT_FROM
    wiggle = 1 + 0.03 * ((day.toordinal() * 7) % 5 - 2) / 2      # a small, fixed day-to-day swing
    sales, size = [], {}
    for plat, var, brand, cat, _ in PRODUCTS:
        for city, k in CITY_SIZE.items():
            units = round(BASE_UNITS[var] * k * MONTH_GROWTH[day.month] * wiggle)
            osa = OSA[plat] - (25 if city == "Chennai" else 0)
            if event and city == "Hyderabad":
                units, osa = round(units * 0.6), osa - 20
            if event and var == "3":
                units = round(units * 0.4)
            if event and city == "Noida" and plat == "Instamart":
                units = round(units * 0.5)
            if units <= 0:
                continue
            disc = DISCOUNT[plat] + (0.06 if event and plat == "Zepto" else 0)
            gmv = units * MRP[var]
            net = round(gmv * (1 - disc), 2)
            sales.append((iso, plat, city, var, float(gmv), net, units, round(units * 0.8, 2),
                          round(osa * units, 2), units, LISTING[plat], 1))
            key = (iso, plat, city, cat)
            size[key] = size.get(key, 0.0) + net * 4        # HUFT is about a quarter of its category
    listing = []
    for (d, plat, city, cat), v in size.items():
        for brand in ("Brand A", "Brand B"):
            listing.append((d, plat, city, brand, cat, LISTING[plat] * 2, 2, round(v / 2, 2)))
    return sales, listing, [k + (round(v, 2),) for k, v in size.items()]


def make(path):
    conn = dbmod.open_data_rw(str(path))
    dbmod.init_data_schema(conn)
    for day in _days():
        sales, listing, size = _rows(day)
        iso = day.isoformat()
        loader.replace_day(conn, "fact_sales", iso, sales)
        loader.replace_day(conn, "fact_listing", iso, listing)
        loader.replace_day(conn, "fact_size", iso, size)
        supply = []
        for plat, fill in (("Zepto", 0.80), ("Instamart", 0.95)):
            for city in ("Mumbai", "Delhi"):
                ordered = 100
                got = int(ordered * fill)
                supply.append((iso, plat, city, 1, 2, ordered, ordered, got, ordered, got, ordered - got, 6.0, 2))
        loader.replace_day(conn, "fact_supply", iso, supply)
    conn.executemany("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                     "VALUES(?,?,?,?,?,?,?,?)", [(p, v, v, b, c, "Variant " + v, "1 kg", g) for p, v, b, c, g in PRODUCTS])
    conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)",
                     [(c, s, r) for c, (s, r) in CITIES.items()])
    conn.commit()
    conn.close()
    return str(path)
