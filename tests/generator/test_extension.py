"""Test data after 29 Dec 2026: the days before stay as they were, growth turns yearly, and every
event in pipeline/generator/events.py shows up in the files and in the dashboard's numbers.

The real calendar runs from 30 Dec 2026 to 31 May 2027, too long for a test. So the tests move
EXTENSION_START to 4 Oct 2026 and every event into the next ten days (TEST_CALENDAR), and check a
14 day run. A second run with the old calendar (nothing after 29 Dec) gives the days before.
"""
import contextlib
import functools
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import client_format as cf
from pipeline.generator import config as C
from pipeline.generator import events as E
from pipeline.generator import sales as SL
from tests import real_data as rd
from tests.generator import gen_fixture as g

DAYS = 14
EXT = "2026-10-04"
TEST_CALENDAR = {
    (C, "EXTENSION_START"): EXT,
    (C, "SALE_WINDOWS"): [
        dict(name="Test sale", start="2026-10-06", end="2026-10-07", platforms=None, units_lift=0.30, extra_discount=0.07),
        dict(name="Test Zepto war", start="2026-10-08", end="2026-10-09", platforms={"Zepto"}, units_lift=0.18, extra_discount=0.08),
    ],
    (C, "LONG_LEAD"): dict(name="Long lead times", start="2026-10-05", end="2026-10-07", factor=1.7),
    (C, "MANY_EXPIRED"): dict(name="Many expired POs", start="2026-10-05", end="2026-10-07",
                              platforms={"Blinkit", "Instamart"}, p_fail=0.50),
    (C, "WAREHOUSE_SHORT"): dict(name="One Blinkit warehouse short", start="2026-10-20", end="2026-10-22"),
    (E, "STOCK_OUT"): dict(start="2026-10-05", end="2026-10-07", platform="Blinkit"),
    (E, "MRP_RISE"): dict(start="2026-10-08", factor=1.08, units_kept=0.94, per_platform=2),
    (E, "NEW_SKU"): dict(start="2026-10-06", platform="Blinkit", ramp_days=4, first_share=0.10, full_share=0.60,
                         category="Dog Treats"),
    (E, "DELIST"): dict(start="2026-10-07", platform="Instamart"),
    (E, "NEW_CITY"): dict(start="2026-10-05", platform="Instamart", ramp_days=4, first_share=0.30, full_share=0.60),
    (E, "MISSING_DAY"): "2026-10-09",
    (E, "DUPLICATE_DAY"): "2026-10-10",
    (E, "CORRECTED_DAY"): dict(date="2026-10-11", platform="Zepto", wrong_factor=2.0),
    (E, "EXTRA_COLUMN"): dict(date="2026-10-12", column="Remarks"),
    (E, "PLATFORM_MISSING"): dict(date="2026-10-13", platform="Instamart"),
    (E, "SHARE_OVER_100"): dict(date="2026-10-14", value="140.0"),
}
FAR = {(C, "EXTENSION_START"): "2099-01-01"}


@contextlib.contextmanager
def patched(values):
    old = {k: getattr(k[0], k[1]) for k in values}
    try:
        for (mod, name), v in values.items():
            setattr(mod, name, v)
        yield
    finally:
        for (mod, name), v in old.items():
            setattr(mod, name, v)


def _run(values, out, **kw):
    from pipeline import generator
    with patched(values):
        generator.generate(start=g.START, days=kw.pop("days", DAYS), seed=g.SEED, data_dir=rd.DATA_DIR,
                           out_dir=out, huft_only=True, **kw)
    return Path(out)


@functools.lru_cache(maxsize=1)
def event_dir():
    return _run(TEST_CALENDAR, tempfile.mkdtemp(prefix="huft_ext_"))


@functools.lru_cache(maxsize=1)
def plain_dir():
    return _run(FAR, tempfile.mkdtemp(prefix="huft_plain_"), days=5)


def day(date, root=None):
    return (root or event_dir()) / date


def sales(date, root=None, path=None):
    return pd.read_csv(path or day(date, root) / cf.CLIENT_SALES_FILE, dtype=str, keep_default_na=False)


def num(s):
    return pd.to_numeric(s, errors="coerce")


def calendar():
    """The picks the run made, from the answer file."""
    return pd.read_csv(event_dir() / E.ANSWERS_DIR / E.ANSWERS_FILE, dtype=str, keep_default_na=False)


def pick(event):
    rows = calendar()
    return rows[rows["event"] == event].iloc[0]


class TestGrowth(unittest.TestCase):
    def test_same_as_before_until_extension_then_yearly(self):
        for p in ["Blinkit", "Zepto", "Instamart"]:
            r, y = C.TREND_PER_DAY[p], C.YEARLY_GROWTH[p]
            dec29 = pd.Timestamp("2026-12-29")
            self.assertEqual(SL.growth_factor(p, 90, dec29), (1 + r) ** 89)
            may31 = pd.Timestamp("2027-05-31")
            self.assertAlmostEqual(SL.growth_factor(p, 243, may31), (1 + r) ** 89 * (1 + y) ** (153 / 365), places=12)
            step = SL.growth_factor(p, 91, pd.Timestamp("2026-12-30")) / SL.growth_factor(p, 90, dec29)
            self.assertLess(step, 1.002)      # no jump on 30 Dec

    def test_new_season_points_do_not_move_the_days_before(self):
        old_winter = {"2026-10-01": 1.00, "2026-12-15": 1.60, "2027-01-31": 1.60}
        for date in pd.date_range("2026-10-01", "2026-12-29"):
            for s in C.SEASONS[2:]:
                self.assertEqual(SL._season_level(s, date), 1.0, s["name"])
            self.assertEqual(SL._season_level(C.SEASONS[1], date),
                             SL._season_level(dict(C.SEASONS[1], points=old_winter), date))

    def test_sale_windows_only_after_extension(self):
        self.assertIsNone(SL.sale_window("Zepto", pd.Timestamp("2026-12-29")))
        self.assertEqual(SL.sale_window("Zepto", pd.Timestamp("2027-01-24"))["name"], "Republic Day sale")
        self.assertEqual(SL.sale_window("Zepto", pd.Timestamp("2027-02-10"))["name"], "Zepto discount war")
        self.assertIsNone(SL.sale_window("Blinkit", pd.Timestamp("2027-02-10")))


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestDaysBeforeStayTheSame(unittest.TestCase):
    def test_days_before_extension_are_byte_for_byte_the_same(self):
        for date in ["2026-10-01", "2026-10-02", "2026-10-03"]:
            for f in sorted(day(date, plain_dir()).iterdir()):
                other = day(date) / f.name
                if f.suffix == ".xlsx":       # the xlsx carries its creation time
                    self.assertTrue(pd.read_excel(f, dtype=str).equals(pd.read_excel(other, dtype=str)), f.name)
                else:
                    self.assertEqual(f.read_bytes(), other.read_bytes(), f"{date} {f.name}")

    def test_write_from_writes_only_later_days_and_the_same_bytes(self):
        out = _run(FAR, tempfile.mkdtemp(prefix="huft_from_"), days=5, write_from="2026-10-04")
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["2026-10-04", "2026-10-05"])
        for date in ["2026-10-04", "2026-10-05"]:
            for f in sorted(day(date, plain_dir()).iterdir()):
                if f.suffix != ".xlsx":
                    self.assertEqual(f.read_bytes(), (out / date / f.name).read_bytes(), f"{date} {f.name}")


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestEventsInTheFiles(unittest.TestCase):
    def test_answer_file_lists_every_event(self):
        events = set(calendar()["event"])
        for name in ["Test sale", "Test Zepto war", "SKU out of stock in one city", "MRP rise", "New SKU launched",
                     "SKU delisted", "City added", "Long lead times", "Many expired POs", "One warehouse short",
                     "Missing day", "Same day uploaded twice", "Wrong file then corrected re-upload",
                     "File with one extra column", "One platform missing for a day", "Category share above 100%",
                     "Yearly growth"]:
            self.assertIn(name, events)

    def test_stock_out(self):
        p = pick("SKU out of stock in one city")
        for date in ["2026-10-05", "2026-10-06", "2026-10-07"]:
            f = sales(date)
            rows = f[(f["Product ID"] == p["product_id"]) & (f["City"] == p["city"])]
            self.assertGreater(len(rows), 0)
            self.assertTrue((rows["Offtake (Qty)"] == "").all(), date)
            self.assertTrue((num(rows["Wt. OSA %"]) == 0).all(), date)
        f = sales("2026-10-08")
        rows = f[(f["Product ID"] == p["product_id"]) & (f["City"] == p["city"])]
        self.assertGreater(num(rows["Offtake (Qty)"]).sum(), 0)

    def test_sale_days_carry_more_discount(self):
        def disc(date, plat):
            f = sales(date)
            return num(f.loc[f["Platform"] == plat, "Wt. Discount %"]).mean()
        # 5 Oct is day 5, one of the old promo days, so 10 Oct is the normal day here
        self.assertGreater(disc("2026-10-06", "Blinkit") - disc("2026-10-10", "Blinkit"), 5)
        self.assertGreater(disc("2026-10-08", "Zepto") - disc("2026-10-10", "Zepto"), 6)
        self.assertLess(abs(disc("2026-10-08", "Blinkit") - disc("2026-10-10", "Blinkit")), 2)

    def test_mrp_rise(self):
        rows = calendar()
        rise = rows[rows["event"] == "MRP rise"]
        self.assertEqual(len(rise), 6)
        before, after = sales("2026-10-07"), sales("2026-10-08")
        for _, r in rise.iterrows():
            b = num(before.loc[(before["Platform"] == r["platform"]) & (before["Product ID"] == r["product_id"]), "MRP"])
            a = num(after.loc[(after["Platform"] == r["platform"]) & (after["Product ID"] == r["product_id"]), "MRP"])
            self.assertAlmostEqual(a.mean() / b.mean(), 1.08, places=3)

    def test_new_sku(self):
        p = pick("New SKU launched")["product_id"]
        self.assertFalse((sales("2026-10-05")["Product ID"] == p).any())
        f = sales("2026-10-10")
        rows = f[f["Product ID"] == p]
        self.assertGreater(len(rows), 0)
        self.assertTrue((rows["Item ID"] != "").all())
        self.assertGreater(num(rows["Offtake (Qty)"]).sum(), 0)

    def test_delisted(self):
        p = pick("SKU delisted")["product_id"]
        self.assertTrue((sales("2026-10-06")["Product ID"] == p).any())
        for date in ["2026-10-07", "2026-10-10"]:
            self.assertFalse((sales(date)["Product ID"] == p).any(), date)

    def test_new_city(self):
        c = pick("City added")["city"]
        f = sales("2026-10-04")
        self.assertFalse(((f["Platform"] == "Instamart") & (f["City"] == c)).any())
        f = sales("2026-10-08")
        rows = f[(f["Platform"] == "Instamart") & (f["City"] == c)]
        self.assertGreater(len(rows), 0)
        self.assertTrue((rows["State"] != "").all())
        src = pick("City added")["detail"].split("from ")[1].split(",")[0]
        same = f[(f["Platform"] == "Instamart") & (f["City"] == src)]
        self.assertEqual((rows["Est. Category Size"] == "").sum(), (same["Est. Category Size"] == "").sum())
        self.assertLess((rows["Est. Category Size"] == "").mean(), 0.5)

    def test_data_problem_files(self):
        self.assertFalse((day("2026-10-09") / cf.CLIENT_SALES_FILE).exists())
        self.assertTrue((day("2026-10-09") / "Zepto PO Dump.csv").exists())
        self.assertTrue((event_dir() / E.ANSWERS_DIR / "missing_day" / "2026-10-09" / cf.CLIENT_SALES_FILE).exists())
        dup = event_dir() / "2026-10-10 copy" / cf.CLIENT_SALES_FILE
        self.assertEqual(dup.read_bytes(), (day("2026-10-10") / cf.CLIENT_SALES_FILE).read_bytes())
        wrong = sales("2026-10-11")
        right = sales("x", path=event_dir() / "2026-10-11 corrected" / cf.CLIENT_SALES_FILE)
        zw = num(wrong.loc[wrong["Platform"] == "Zepto", "Offtake (Qty)"]).sum()
        zr = num(right.loc[right["Platform"] == "Zepto", "Offtake (Qty)"]).sum()
        self.assertEqual(zw, 2 * zr)
        self.assertEqual(list(sales("2026-10-12").columns)[-1], "Remarks")
        self.assertFalse((sales("2026-10-13")["Platform"] == "Instamart").any())
        self.assertTrue((sales("2026-10-14")["Est. Category Share"] == "140.0").any())


@unittest.skipUnless(g.HAS_ALL, g.GENERATOR_SKIP_REASON)
class TestSupplyEvents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pipeline.generator import supply as S
        tpl = pd.read_csv(rd.DATA_DIR / "Instamart PO Dump.csv", dtype=str, keep_default_na=False)
        btpl = pd.read_csv(rd.DATA_DIR / "Blinkit PO Dump.csv", dtype=str, keep_default_na=False)
        with patched(TEST_CALENDAR):
            cls.im = S.Sim("Instamart", tpl, "OrderedQty", "FacilityName", 1293, 0.003, g.START, g.SEED, "SkuCode")
            cls.bl = S.Sim("Blinkit", btpl, "units_ordered", "facility_name", 18315, 0.004, g.START, g.SEED, "item_id")
            cls.before = pd.concat([cls.im.batch(o) for o in range(0, 3)])
            cls.inside = pd.concat([cls.im.batch(o) for o in range(4, 7)])
            cls.bl_lines = cls.bl.lines(4, 25)
            cls.bl_fac = btpl["facility_name"].to_numpy()

    def test_long_lead_and_many_failed_lines(self):
        self.assertGreater(self.inside["lead"].mean(), 1.4 * self.before["lead"].mean())
        self.assertGreater(self.inside["fail"].mean(), 0.40)
        self.assertLess(self.before["fail"].mean(), 0.20)

    def test_one_warehouse_gets_nothing_in_its_window(self):
        ln = self.bl_lines
        arrive = pd.Timestamp(g.START) + pd.to_timedelta(ln["o"] + ln["lead"], unit="D")
        fac = self.bl_fac[ln["tpl"].to_numpy()]
        hit = (fac == self.bl.short_facility) & (arrive >= "2026-10-20") & (arrive <= "2026-10-22")
        self.assertGreater(hit.sum(), 0)
        self.assertTrue(ln.loc[hit, "fail"].all())
        self.assertTrue((ln.loc[hit, "recv"] == 0).all())


@unittest.skipUnless(g.HAS_ALL and rd.HAS_SUPPLY_DATA, g.GENERATOR_SKIP_REASON)
class TestTheEngineReadsTheEvents(unittest.TestCase):
    """The 14 days go through one engine run, as the daily run would read them from Drive."""

    @classmethod
    def setUpClass(cls):
        from engine.ledger import Ledger
        from engine.runner import run_once
        from engine.sources import LocalFolderSource
        from pipeline import build, load
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        data, out = root / "data", root / "out"
        data.mkdir(), out.mkdir()
        map_file = next(rd.DATA_DIR.glob("HUFT_Warehouse_City_Map*.xlsx"))
        shutil.copy(map_file, data / map_file.name)
        ledger = Ledger(":memory:")
        ledger.add_folder("local", str(event_dir()), "Test data")
        cls.result = run_once(now=datetime(2026, 12, 26, 7), ledger=ledger,
                              make_source=lambda folder: LocalFolderSource(folder.ref),
                              data_dir=data, out_dir=out, build_fn=build.build)
        cls.huft = load.load_huft_offtake(data)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def units(self, date, platform=None):
        h = self.huft
        d = h[h["date"].astype(str).str.slice(0, 10) == date]
        if platform:
            d = d[d["platform"] == platform]
        return float(d["units"].sum())

    def truth(self, path, platform=None):
        f = sales("x", path=path)
        f = f[f["Item ID"] != ""]
        if platform:
            f = f[f["Platform"] == platform]
        return float(num(f["Offtake (Qty)"]).sum())

    def test_every_file_loads(self):
        self.assertEqual(self.result.errors, ())
        self.assertEqual(self.result.not_loaded, 0)

    def test_missing_day_is_a_gap(self):
        self.assertEqual(self.units("2026-10-09"), 0)
        self.assertGreater(self.units("2026-10-08"), 0)

    def test_duplicate_day_counted_once(self):
        self.assertEqual(self.units("2026-10-10"), self.truth(day("2026-10-10") / cf.CLIENT_SALES_FILE))

    def test_corrected_upload_wins(self):
        right = event_dir() / "2026-10-11 corrected" / cf.CLIENT_SALES_FILE
        self.assertEqual(self.units("2026-10-11", "Zepto"), self.truth(right, "Zepto"))

    def test_extra_column_day_loads(self):
        self.assertEqual(self.units("2026-10-12"), self.truth(day("2026-10-12") / cf.CLIENT_SALES_FILE))

    def test_platform_missing_day(self):
        self.assertEqual(self.units("2026-10-13", "Instamart"), 0)
        self.assertGreater(self.units("2026-10-13", "Zepto"), 0)

    def test_new_sku_counts_as_huft(self):
        p = pick("New SKU launched")["product_id"]
        self.assertGreater(float(self.huft.loc[self.huft["product_id"] == p, "units"].sum()), 0)


if __name__ == "__main__":
    unittest.main()
