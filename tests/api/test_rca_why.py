"""Why it happened and what to do (plan 4.5 to 4.7): one small example for each cause."""
import json
import re

import pytest

from api import db as dbmod
from api.rca import evidence, explain, run
from api.rca.scope import parse_scope
from tests.api import rca_db
from tests.api.rca_db import day

# A variant that sold 100 units a week and now sells 40, with everything else as usual.
USUAL = dict(u0=100.0, u1=40.0, n0=16000.0, n1=6400.0, off0=20.0, off1=20.0, mrp0=200.0, mrp1=200.0, osa0=92.0, osa1=92.0,
             listing0=90.0, listing1=90.0, category0=1000.0, category1=1000.0, received=50, usual=50.0, until="2026-11-08",
             supply_missing=None, asked=80, delivered=80, dispatch_missing=None, stock_status=None, remark=None, warehouses=[])


def why(**changes):
    return explain.explain(USUAL | changes)


def state(item, key):
    return next(c["state"] for c in item["causes"] if c["key"] == key)


SHORT = dict(osa1=61.0, received=22, delivered=32, stock_status="Out of Stock", remark="31 qty available at sister location")


@pytest.mark.parametrize("key, changes", [
    ("dispatch", SHORT),
    ("received", dict(osa1=61.0, received=22)),
    ("stuck", dict(osa1=61.0)),
    ("listing", dict(listing1=30.0)),
    ("offer", dict(off1=10.0, n1=7200.0)),
    ("discount", dict(u1=95.0, off1=45.0, n1=10450.0)),
    ("mrp", dict(mrp1=230.0, n1=7360.0)),
    ("category", dict(category1=420.0)),
])
def test_each_cause_is_found_and_named(key, changes):
    item = why(**changes)
    assert state(item, key) == "supported"
    assert item["likely"]["key"] == key
    assert item["action"]["now"] and item["sentence"].startswith("Likely reason: ")


@pytest.mark.parametrize("key", ["dispatch", "received", "stuck", "osa", "listing", "offer", "discount", "mrp", "category"])
def test_each_cause_is_ruled_out_with_its_numbers_when_nothing_moved(key):
    item = why()
    cause = next(c for c in item["causes"] if c["key"] == key)
    assert cause["state"] == "ruled out" and re.search(r"\d", cause["text"])


def test_with_no_cause_it_asks_the_team():
    item = why()
    assert item["likely"] is None and "Needs your input" in item["sentence"]
    assert item["action"] == {"now": "Needs your input.", "next": None}


@pytest.mark.parametrize("key, changes, says", [
    ("received", dict(supply_missing="No confirmed warehouse for this city.", received=None, usual=None), "No confirmed warehouse"),
    ("stuck", dict(osa1=60.0, supply_missing="No PO data for these dates.", received=None, usual=None), "No PO data"),
    ("dispatch", dict(osa1=60.0, received=20, asked=0, delivered=0, dispatch_missing="No dispatch data for these dates."), "No dispatch data"),
    ("osa", dict(osa1=None), "availability"),
    ("listing", dict(listing0=None), "listing"),
    ("category", dict(category0=None), "category"),
])
def test_a_cause_that_cannot_be_checked_says_what_is_missing(key, changes, says):
    cause = next(c for c in why(**changes)["causes"] if c["key"] == key)
    assert cause["state"] == "cannot check" and says.lower() in cause["text"].lower()


def test_competitors_always_need_the_team():
    assert state(why(), "competitor") == "cannot check" == state(why(**SHORT), "competitor")


def test_two_causes_can_both_be_supported():
    item = why(**SHORT, off1=10.0)
    assert state(item, "dispatch") == state(item, "offer") == state(item, "osa") == "supported"


def test_the_cause_that_explains_most_of_the_fall_comes_first():
    """Availability slipped by 11 points, too little for a fall of 60%. The offer that ended comes first."""
    assert why(osa1=81.0, off1=8.0)["likely"]["key"] == "offer"
    assert why(osa1=20.0, off1=8.0)["likely"]["key"] == "stuck"


def test_supply_is_not_blamed_when_the_shops_had_stock():
    item = why(received=10, delivered=10)
    assert state(item, "received") == state(item, "dispatch") == "ruled out" and item["likely"] is None


def test_a_short_dispatch_is_not_blamed_when_the_warehouse_got_its_usual_units():
    item = why(osa1=61.0, delivered=20)
    assert state(item, "dispatch") == "ruled out" and item["likely"]["key"] == "stuck"


def test_the_ladder_goes_down_to_the_remark_and_then_asks():
    steps = why(**SHORT)["ladder"]
    assert [s["answer"].split(" ")[0] for s in steps][-1] == "Needs"
    text = " ".join(s["question"] + " " + s["answer"] for s in steps)
    for part in ("92.0% to 61.0%", "44%", "40%", "Out of Stock", "31 qty available at sister location"):
        assert part in text
    assert len(steps) == 6


def test_the_ladder_stops_at_the_first_missing_data_and_says_which():
    steps = why(osa1=61.0, received=None, usual=None, supply_missing="No confirmed warehouse for this city.")["ladder"]
    assert steps[-1]["answer"] == "Cannot check. No confirmed warehouse for this city."
    assert len(steps) == 3


def test_stock_is_moved_from_the_sister_location_only_when_the_file_shows_some():
    assert "sister location" in why(**SHORT)["action"]["now"]
    assert "sister location" not in why(**SHORT | {"remark": ""})["action"]["now"]


def test_nothing_is_ever_called_the_cause_and_discount_is_never_in_inr():
    for changes in (SHORT, {}, dict(off1=5.0), dict(u1=95.0, off1=45.0, n1=10450.0), dict(mrp1=230.0)):
        text = json.dumps(why(**changes))
        assert "caused by" not in text.lower() and "root cause" not in text.lower()
        for c in why(**changes)["causes"]:
            assert not ("discount" in c["text"].lower() and "₹" in c["text"])


@pytest.mark.parametrize("key, changes", [("osa", dict(osa0=60.0)), ("listing", dict(listing0=40.0)),
                                          ("category", dict(category1=1700.0)), ("mrp", dict(mrp1=180.0))])
def test_a_rise_uses_the_same_checks_the_other_way_and_pushes_no_action(key, changes):
    item = why(u1=180.0, **{"n1": 28800.0} | changes)
    assert item["likely"]["key"] == key
    assert item["action"]["now"].startswith("No action needed")
    assert not {"received", "dispatch", "stuck"} & {c["key"] for c in item["causes"]}


def test_a_rise_from_a_bigger_offer_asks_if_the_discount_paid_off():
    """Client review C5: growth bought with a deeper discount can still cost margin."""
    item = why(u1=180.0, n1=28800.0, off1=32.0)
    assert item["likely"]["key"] == "offer"
    assert item["action"]["now"] == "Review whether the bigger offer paid off, and check that stock can keep up."


# ---------------------------------------------------------------- read from the database
W = "Pune P2 - Feeder Warehouse"
WEEK = {"from": day(28), "to": day(34)}
KNOWN = {"platforms": {"Blinkit", "Zepto"}, "cities": {"Delhi", "Pune"}, "brands": set(), "categories": set(), "products": set()}


@pytest.fixture
def make(tmp_path):
    """Pune's variant 0 falls to 30% in the last week, with availability down from 90 to 30."""
    def build(osa=30.0, sql=(), sales=None, **over):
        rows = sales or [r for city in ("Delhi", "Pune") for v in ("0", "1") for r in rca_db.weekly(
            "Blinkit", city, v, [70e3] * 4 + [21e3 if (city, v) == ("Pune", "0") else 70e3])]
        path = tmp_path / "huft.db"
        rca_db.make(path, rows).close()
        c = dbmod.open_data_rw(str(path))
        c.execute("UPDATE fact_sales SET osa_units=units, osa_x_units=units*90.0, listing_sum=95, listing_count=1")
        c.execute("UPDATE fact_sales SET osa_x_units=units*? WHERE date>=? AND city='Pune' AND product='0'", (osa, day(28)))
        c.execute("UPDATE dim_product SET item_id='i'||variant, product_id='p'||variant")
        c.execute("INSERT INTO dim_warehouse VALUES('Blinkit', ?, 'Pune')", (W,))
        for n in range(-14, 35):       # ten units land every day, five in the last two weeks
            c.execute("INSERT INTO fact_supply_line VALUES('Blinkit', ?, ?, 'i0', ?, ?, 10, ?, 'Received', 'x')",
                      (f"PO{n + 14:02}", W, day(n - 8), day(n), over.get("got", 4) if n >= 21 else 10))
            c.execute("INSERT INTO fact_dispatch VALUES('Blinkit', ?, 'i0', ?, ?, 10, ?, 'Partially Delivered', ?, ?, 'x')",
                      (W, day(n), f"PO{n + 14:02}", over.get("sent", 4) if n >= 10 else 10, "Out of Stock" if n >= 10 else "Done",
                       "31 qty available at sister location" if n >= 10 else ""))
        for s in sql:
            c.execute(s)
        c.commit()
        c.close()
        return dbmod.open_data_ro(str(path))
    return build


def items(conn, **scope):
    return run.run(conn, parse_scope({**WEEK, **scope}, KNOWN))["why"]


def pune(conn):
    return next(i for i in items(conn) if (i["city"], i["product"]) == ("Pune", "0"))


def test_a_case_names_the_reason_from_the_real_tables(make):
    item = pune(make())
    assert item["likely"]["key"] == "dispatch"
    assert item["gap"] == pytest.approx(-49e3, rel=0.02)
    w = item["warehouses"][0]
    assert (w["warehouse"], w["received"], w["usual"]) == (W, 56, 140.0)
    assert w["ordered"] == 140 and 0 < len(w["pos"]) <= 5
    json.dumps(item)


def test_supply_as_usual_means_the_stock_did_not_reach_the_stores(make):
    assert pune(make(got=10, sent=10))["likely"]["key"] == "stuck"


def test_days_with_no_sale_count_as_out_of_stock(make):
    """Sold nothing for six days: those days are only in fact_listed, with availability 0."""
    conn = make(osa=90.0, got=10, sent=10, sql=[
        f"DELETE FROM fact_sales WHERE city='Pune' AND product='0' AND date>'{day(28)}'",
        *[f"INSERT INTO fact_listed VALUES('{day(n)}','Blinkit','Pune','0',95,1,0,1)" for n in range(29, 35)]])
    cause = next(c for c in pune(conn)["causes"] if c["key"] == "osa")
    assert cause["state"] == "supported" and "12.9%" in cause["text"]


def test_a_variant_with_no_rows_at_all_is_not_listed_any_more(make):
    item = pune(make(got=10, sent=10, sql=[f"DELETE FROM fact_sales WHERE city='Pune' AND product='0' AND date>='{day(28)}'"]))
    assert item["likely"]["key"] == "listing"


def test_a_city_without_a_confirmed_warehouse_says_so(make):
    item = pune(make(sql=["DELETE FROM dim_warehouse"]))
    assert item["warehouses"] == [] and item["warehouse_note"] == "No confirmed warehouse for this city."
    assert item["likely"]["key"] == "osa"


def test_supply_files_that_stop_early_cannot_be_used(make):
    item = pune(make(sql=[f"DELETE FROM fact_supply_line WHERE grn_date>'{day(20)}'"]))
    assert state(item, "received") == "cannot check"


def test_a_file_that_ends_a_few_days_early_is_compared_over_full_blocks(make):
    """The scorecard comes once a week. Missing days at the end must not look like a shortage."""
    item = pune(make(got=10, sent=10, sql=[f"DELETE FROM fact_supply_line WHERE grn_date>'{day(30)}'"]))
    assert item["warehouses"][0]["received"] == 140 and state(item, "received") == "ruled out"


def test_a_product_that_does_not_join_says_no_supply_data(make):
    item = pune(make(sql=["UPDATE dim_product SET item_id=NULL"]))
    assert item["warehouse_note"].startswith("No supply data") and state(item, "received") == "cannot check"


def test_orders_not_sent_yet_are_not_counted_as_short(make):
    item = pune(make(got=4, sent=10, sql=[f"UPDATE fact_dispatch SET delivered=0, status='Order Confirmed' WHERE indent_date>='{day(32)}'"]))
    assert item["likely"]["key"] == "received"


def test_a_problem_hidden_by_a_normal_total_still_gets_a_reason(make):
    rows = []
    for city in ("Delhi", "Pune"):
        for v in ("0", "1"):
            last = 21e3 if (city, v) == ("Pune", "0") else 119e3 if (city, v) == ("Delhi", "1") else 70e3
            rows += rca_db.weekly("Blinkit", city, v, [70e3, 70.5e3, 69.5e3, 70e3] + [last])
    conn = make(sales=rows)
    result = run.run(conn, parse_scope(WEEK, KNOWN))
    assert result["verdict"] == "normal" and result["short_list"]["rows"] == []
    assert [(i["city"], i["product"], i["likely"]["key"]) for i in result["why"]] == [("Pune", "0", "dispatch")]


def test_every_item_has_an_action_or_asks(make):
    for i in items(make()):
        assert i["action"]["now"]


def test_a_short_warehouse_names_the_pos_to_chase():
    w = [{"warehouse": "A", "received": 5, "ordered": 50, "usual": 50.0, "pos": ["PO9", "PO8"]}]
    assert "PO9, PO8" in why(osa1=61.0, received=22, warehouses=w)["action"]["now"]
