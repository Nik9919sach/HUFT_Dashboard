"""End to end: real files dropped in a folder, one engine run, the 1 Oct check numbers come out.

Skipped on a machine without data/ (client files are kept out of Git).
"""
import json
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from engine.ledger import Ledger
from engine.runner import run_once
from engine.sources import LocalFolderSource
from pipeline import build, formulas as f, load
from tests import real_data as rd

HEADERS = json.loads((Path(__file__).parent / "headers.json").read_text(encoding="utf-8"))
T0, T1, T2 = datetime(2026, 12, 9, 7), datetime(2026, 12, 10, 7), datetime(2026, 12, 11, 7)


OLD_SALES_SIDE = {"QC_Offtake_Fact_Blinkit_Dog.csv", "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
                  "QC_Offtake_Fact_Zepto.csv", "QC_Offtake_Fact_Instamart.csv", "QC_Product_Master.csv",
                  "QC_Category_Size.csv", "QC_City_State_Master.csv"}
CLIENT_FILE = "QC Category Offtake & Share - All Platforms.csv"


def dropped_names():
    """The real files dropped in the folder: the client's set (Dec 2026) when data/ holds the client's
    sales file, otherwise the old layout. Never both, so one day's sales are not loaded twice."""
    names = [n for n in HEADERS if (rd.DATA_DIR / n).exists()]
    if rd.CLIENT_LAYOUT:
        return [n for n in names if n not in OLD_SALES_SIDE]
    return [n for n in names if n != CLIENT_FILE]


def snapshot(folder):
    """Every output file, subfolders included (latest/), keyed by its path in the folder."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestRealFilesThroughTheEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.drop, cls.data, cls.out = root / "drop", root / "data", root / "out"
        for d in (cls.drop, cls.data, cls.out):
            d.mkdir()
        cls.dropped = dropped_names()
        for name in cls.dropped:
            shutil.copy(rd.DATA_DIR / name, cls.drop / name)
        map_file = next(rd.DATA_DIR.glob("HUFT_Warehouse_City_Map*.xlsx"))
        shutil.copy(map_file, cls.data / map_file.name)   # set-up file, not a daily report
        cls.ledger = Ledger(":memory:")
        cls.ledger.add_folder("local", str(cls.drop), "Real files")
        source = lambda folder: LocalFolderSource(folder.ref)
        cls.first = run_once(now=T0, ledger=cls.ledger, make_source=source, data_dir=cls.data, out_dir=cls.out,
                             build_fn=build.build)
        cls.after_first = snapshot(cls.out)
        cls.second = run_once(now=T1, ledger=cls.ledger, make_source=source, data_dir=cls.data, out_dir=cls.out,
                              build_fn=build.build)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_file_loaded_and_numbers_rebuilt(self):
        self.assertEqual((self.first.loaded, self.first.not_loaded, self.first.errors), (len(self.dropped), 0, ()))
        self.assertTrue(self.first.rebuilt)

    def test_check_numbers_match_golden(self):
        huft = load.load_huft_offtake(self.data)
        places = rd.golden()["rounding"]
        views = [(None, rd.golden()["all_platforms"])] + [([p], g) for p, g in rd.golden()["platforms"].items()]
        for platforms, expected in views:
            actual = f.top_line(huft, platforms=platforms)
            for metric, want in expected.items():
                with self.subTest(platforms=platforms, metric=metric):
                    self.assertEqual(rd.rounded(actual[metric], places[metric]), want)

    def test_summaries_match_the_normal_build(self):
        with tempfile.TemporaryDirectory() as normal:
            build.build(rd.DATA_DIR, Path(normal))
            self.assertEqual(snapshot(normal)["sales.json"], self.after_first["sales.json"])
            self.assertEqual(snapshot(normal)["supply.json"], self.after_first["supply.json"])

    def test_second_run_loads_nothing_and_changes_nothing(self):
        self.assertEqual((self.second.loaded, self.second.not_loaded, self.second.rebuilt), (0, 0, False))
        self.assertEqual(snapshot(self.out), self.after_first)


@unittest.skipUnless(rd.HAS_SUPPLY_DATA, rd.NO_DATA_REASON)
class TestDailyDropsAddUp(unittest.TestCase):
    """Three generated days dropped one after another into the same folder (same file names)."""

    def test_later_runs_add_only_the_new_days(self):
        from pipeline import generator
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            days = Path(generator.generate(start="2026-10-01", days=3, seed=7, data_dir=rd.DATA_DIR, out_dir=root / "gen"))
            day_dirs = sorted(p for p in days.iterdir() if p.is_dir())
            drop, data, out = root / "drop", root / "data", root / "out"
            for d in (drop, data, out):
                d.mkdir()
            map_file = next(rd.DATA_DIR.glob("HUFT_Warehouse_City_Map*.xlsx"))
            shutil.copy(map_file, data / map_file.name)
            if (rd.DATA_DIR / "QC_City_State_Master.csv").exists():
                shutil.copy(rd.DATA_DIR / "QC_City_State_Master.csv", drop / "QC_City_State_Master.csv")
            ledger = Ledger(":memory:")
            ledger.add_folder("local", str(drop), "Daily")
            loaded = []
            for when, day in zip((T0, T1, T2), day_dirs):
                for p in day.iterdir():
                    shutil.copy(p, drop / p.name)
                report = run_once(now=when, ledger=ledger, make_source=lambda fo: LocalFolderSource(fo.ref),
                                  data_dir=data, out_dir=out, build_fn=build.build)
                self.assertEqual(report.errors, ())
                loaded.append(report.loaded)
            dates = sorted(load.load_all_offtake(data)["Date"].str.slice(0, 10).unique())
            self.assertEqual(dates, ["2026-10-01", "2026-10-02", "2026-10-03"])
            self.assertLessEqual(loaded[1], loaded[0])  # unchanged files are not loaded again
            day1 = load.load_huft_offtake(data)
            self.assertEqual(int(round(day1[day1["date"] == "2026-10-01"]["units"].sum())),
                             rd.golden()["all_platforms"]["units_sold"])


if __name__ == "__main__":
    unittest.main()
