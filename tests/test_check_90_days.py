"""The 90-day maths check finds a wrong number and passes a right one (made-up files, no client data)."""
import sqlite3

import pandas as pd
import pytest

from api import db as dbmod
from api import loader
from scripts import check_90_days as chk

DAYS = ["2026-10-31", "2026-11-01", "2026-12-01"]   # three months, two weeks, so Monthly is shown
MASTER = pd.DataFrame({
    "Platform": ["Blinkit", "Blinkit", "Zepto", "Instamart", "Zepto"],
    "Product ID": ["101", "102", "z-1", "IM01", "z-9"],
    "Brand": ["HUFT", "Sara's", "HUFT", "HUFT", "Other"],
    "Own Brand SKU (has Item ID)": ["Yes", "Yes", "yes", "Yes", "No"],
})
COLS = ["Platform", "Date", "City", "Product ID", "Offtake (MRP)", "Offtake (SP)", "Offtake (Qty)", "Category"]


def _rows(day, k):
    return [  # platform, date, city, product, gmv, sp, units
        ("Blinkit", day, "Delhi", "101", 1000 * k, 800 * k, 10 * k, "Dog Treats"),
        ("Blinkit", day, "Pune", "102", 500, 450, 5, "Dog Treats"),
        ("Zepto", day, "Delhi", "z-1", 300, 240, 3, "Dog Treats"),        # Delhi on two platforms: counts once
        ("Zepto", day, "Delhi", "z-9", 9999, 9999, 99, "Dog Treats"),     # not HUFT: dropped
        ("Instamart", day, "Mumbai", "IM01", 0, 0, 0, "Dog Treats"),       # nothing sold: no city
    ]


@pytest.fixture
def setup(tmp_path):
    days_dir = tmp_path / "days"
    for k, day in enumerate(DAYS, 1):
        f = days_dir / day
        f.mkdir(parents=True)
        MASTER.to_csv(f / chk.MASTER, index=False)
        rows = pd.DataFrame(_rows(day, k), columns=COLS)
        rows[rows["Platform"] == "Blinkit"].to_csv(f / chk.OFFTAKE[0], index=False)
        z = rows[rows["Platform"] == "Zepto"]
        pd.concat([z.assign(**{"Offtake (SP)": 1}), z]).to_csv(f / chk.OFFTAKE[2], index=False)  # repeat: last wins
        rows[rows["Platform"] == "Instamart"].to_csv(f / chk.OFFTAKE[3], index=False)
    db = tmp_path / "huft.db"
    conn = dbmod.open_data_rw(str(db))
    dbmod.init_data_schema(conn)
    for k, day in enumerate(DAYS, 1):
        sold = [(d, p, c, pid, g, s, u, u * 0.8, 90.0 * u, u, 90.0, 1)
                for p, d, c, pid, g, s, u, _ in _rows(day, k) if u > 0 and pid != "z-9"]
        loader.replace_day(conn, "fact_sales", day, sold)
    conn.executemany("INSERT INTO dim_product(platform, variant, variant_no, brand, category, variant_name, size, grp) "
                     "VALUES(?,?,?,?,?,?,?,?)", [("Blinkit", "101", "101", "HUFT", "Dog Treats", "a", "1 kg", "0"),
                                                 ("Blinkit", "102", "102", "Sara's", "Dog Treats", "b", "1 kg", "0"),
                                                 ("Zepto", "z-1", "z-1", "HUFT", "Dog Treats", "c", "1 kg", "0"),
                                                 ("Instamart", "IM01", "IM01", "HUFT", "Dog Treats", "d", "1 kg", "0")])
    conn.executemany("INSERT INTO dim_city(city, state, region) VALUES(?,?,?)",
                     [("Delhi", "Delhi", "North"), ("Pune", "Maharashtra", "West"), ("Mumbai", "Maharashtra", "West")])
    conn.commit()
    conn.close()
    return days_dir, db, tmp_path / "out"


def test_raw_sums_follow_the_rules(setup):
    days_dir, _, _ = setup
    _, raw = chk.read_all(days_dir, log=lambda *_: None)
    e = chk.expected(raw, DAYS[0], DAYS[0])
    assert (e["gmv_mrp"], e["net_sales"], e["units_sold"], e["cities_where_sold"]) == (1800, 1490, 18, 2)
    assert e["discount_pct"] == pytest.approx(100 * (1 - 1490 / 1800))


def test_right_numbers_pass(setup):
    res, _ = chk.run(*setup, log=lambda *_: None)
    assert res.bad == []
    assert all(ok == n and n > 0 for _, ok, n, _ in res.rows), res.rows


def test_a_wrong_number_is_caught(setup):
    days_dir, db, out = setup
    c = sqlite3.connect(db)
    c.execute("UPDATE fact_sales SET net_sales = net_sales + 1 WHERE date=? AND product='z-1'", (DAYS[1],))
    c.execute("UPDATE rollup_sales_day SET net_sales = net_sales + 1 WHERE date=? AND platform='Zepto'", (DAYS[1],))
    c.execute("UPDATE meta SET value = value + 1 WHERE key='data_version'")
    c.commit()
    c.close()
    res, out = chk.run(days_dir, db, out, log=lambda *_: None)
    assert any(b["view"] == f"day {DAYS[1]}, Zepto" and b["metric"] == "net_sales" for b in res.bad)
    assert (out / "check-90-days-mismatches.csv").exists()


def test_a_missing_day_is_caught(setup):
    days_dir, db, out = setup
    c = sqlite3.connect(db)
    for t in ("fact_sales", "rollup_sales_day"):
        c.execute(f"DELETE FROM {t} WHERE date=?", (DAYS[2],))
    c.commit()
    c.close()
    res, _ = chk.run(days_dir, db, out, log=lambda *_: None)
    first = res.rows[0]
    assert first[0].startswith("1.") and first[1] == 2 and first[2] == 3
