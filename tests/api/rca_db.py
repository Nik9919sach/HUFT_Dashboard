"""A huft.db with several weeks of simple sales, for the RCA tests."""
import datetime as dt

from api import db as dbmod
from api import loader

START = dt.date(2026, 10, 5)  # a Monday


def day(n):
    return (START + dt.timedelta(days=n)).isoformat()


def make(path, sales, products=(("Blinkit", "0", "B1", "Dog Food"), ("Blinkit", "1", "B2", "Cat Food"),
                                ("Zepto", "2", "B1", "Dog Food")),
         cities=(("Delhi", "Delhi", "North"), ("Pune", "Maharashtra", "West"))):
    """sales: rows of (date, platform, city, product, gmv, net_sales, units)."""
    conn = dbmod.open_data_rw(str(path))
    dbmod.init_data_schema(conn)
    by_day = {}
    for d, p, c, v, g, n, u in sales:
        by_day.setdefault(d, []).append((d, p, c, v, g, n, u, 0.0, 0.0, 0, 0.0, 0))
    for d, rows in by_day.items():
        loader.replace_day(conn, "fact_sales", d, rows)
    conn.executemany("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                     "VALUES(?,?,?,?,?,?,'1 kg',?)", [(p, v, v, b, c, "Var " + v, v) for p, v, b, c in products])
    conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)", list(cities))
    conn.close()
    return dbmod.open_data_ro(str(path))


def weekly(platform, city, product, week_nets, mrp=200.0, off=0.2):
    """Seven equal days a week, each week's net sales as given."""
    rows = []
    for w, net in enumerate(week_nets):
        for i in range(7):
            n = net / 7
            rows.append((day(7 * w + i), platform, city, product, n / (1 - off), n, round(n / (mrp * (1 - off)))))
    return rows
