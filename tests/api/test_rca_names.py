"""RCA names its measures for what they are (client review C1, 30 Dec 2026): the count of selling
cities is "Cities with sales", not orders, on the page, in the Excel and in alerts."""
import json

from api.rca import store, tree
from tests.api.test_rca_cases import data, nina, rca_app, signed, start  # noqa: F401
from tests.api.test_rca_excel import book, excel, table


def test_the_tree_names_cities_not_orders():
    names = {k: v[1] for k, v in tree.BOXES.items()}
    assert (names["orders"], names["aov"], names["atq"]) == ("Cities with sales", "Sales per city", "Units per city")
    assert not any("order" in v[1].lower() or "order" in (v[2] or "").lower() for v in tree.BOXES.values())


def test_the_excel_uses_the_new_names_also_for_a_case_saved_before_them(nina, cfg):  # noqa: F811
    case = data(start(nina))
    conn = store.open_rca(cfg.rca_db)
    old = {"orders": ("Orders", "Cities where sold"), "aov": ("Average order value", "INR per city"),
           "atq": ("Average order quantity", "Units per city")}
    r = conn.execute("SELECT result FROM case_runs WHERE case_id=?", (case["id"],)).fetchone()
    result = json.loads(r["result"])
    for b in result["tree"]:
        if b["key"] in old:
            b["label"], b["unit"] = old[b["key"]]
    with conn:
        conn.execute("UPDATE case_runs SET result=? WHERE case_id=?", (json.dumps(result), case["id"]))
    conn.close()
    wb = book(excel(nina, case["id"]))
    drivers = [row["Driver"].strip() for row in table(wb["What moved"])]
    assert "Cities with sales" in drivers and "Sales per city" in drivers and "Units per city" in drivers
    words = " ".join(str(v) for row in wb["What moved"].iter_rows(values_only=True) for v in row if v)
    assert "order" not in words.lower()
