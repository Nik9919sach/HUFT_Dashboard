"""Fast runs (plan fix 3): unchanged files skipped without being read, the five steps with progress
and time left, Stop, the run log, and rebuilding only the days that changed. Made-up files only."""
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

import pandas as pd

from engine import sources
from engine.ledger import Ledger
from engine.progress import Progress
from engine.runner import run_once
from engine.sources import LocalFolderSource
from pipeline import load
from tests.test_inbox_sales import offtake_row, write_csv

T0, T1, T2 = datetime(2026, 12, 9, 7), datetime(2026, 12, 10, 7), datetime(2026, 12, 11, 7)


class CountingHash:
    """Counts how many files are read to work out a checksum."""

    def __init__(self):
        self.calls = 0
        self._real = sources._sha256

    def __enter__(self):
        def fake(path, chunk=1 << 20):
            self.calls += 1
            return self._real(path, chunk)
        sources._sha256 = fake
        return self

    def __exit__(self, *exc):
        sources._sha256 = self._real


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.drop, self.data, self.out = root / "drop", root / "data", root / "out"
        for d in (self.drop, self.data, self.out):
            d.mkdir()
        self.led = Ledger(":memory:")
        self.fid = self.led.add_folder("local", str(self.drop), "Drop")
        self.builds = []

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, data_dir, out_dir):
        self.builds.append(data_dir)

    def run_at(self, now=T0, progress=None, build=None):
        return run_once(now=now, ledger=self.led, make_source=lambda f: LocalFolderSource(f.ref),
                        data_dir=self.data, out_dir=self.out, build_fn=build or self.build, progress=progress)

    def day(self, day, qty=5):
        (self.drop / day).mkdir(exist_ok=True)
        write_csv(self.drop / day / "QC_Offtake_Fact_Zepto.csv", [offtake_row(qty=qty, date=day)])


class TestSkipWithoutReading(Base):
    def test_second_run_reads_no_file(self):
        for d in ("2026-10-01", "2026-10-02", "2026-10-03"):
            self.day(d)
        with CountingHash() as h:
            first = self.run_at(T0)
            self.assertEqual(h.calls, 3)
            second = self.run_at(T1)
            self.assertEqual(h.calls, 3)          # nothing read again
        self.assertEqual((first.new, first.loaded), (3, 3))
        self.assertEqual((second.new, second.changed, second.skipped, second.loaded), (0, 0, 3, 0))

    def test_changed_file_is_found_and_counted_as_changed(self):
        self.day("2026-10-01", qty=5)
        self.run_at(T0)
        path = self.drop / "2026-10-01" / "QC_Offtake_Fact_Zepto.csv"
        self.day("2026-10-01", qty=7)
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))   # saved again later
        report = self.run_at(T1)
        self.assertEqual((report.changed, report.new, report.loaded), (1, 0, 1))
        rows = load.load_all_offtake(self.data)
        self.assertEqual(float(rows["Offtake (Qty)"].iloc[0]), 7.0)

    def test_ledger_rows_from_before_sizes_were_kept_are_filled_in_once(self):
        self.day("2026-10-01")
        self.run_at(T0)
        self.led.forget_stats()                   # as a state.db made by older code
        with CountingHash() as h:
            self.assertEqual(self.run_at(T1).skipped, 1)
            self.assertEqual(h.calls, 1)          # read once to check it
            self.run_at(T2)
            self.assertEqual(h.calls, 1)          # and never again

    def test_many_files_second_run_is_quick(self):
        # 1,273 small files in 91 day folders, about the size of the 90 day test folder in files
        for i in range(1273):
            folder = self.drop / f"2026-{10 + i // 450:02d}-{1 + (i // 14) % 28:02d}"
            folder.mkdir(exist_ok=True)
            (folder / f"odd_{i}.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.run_at(T0)
        with CountingHash() as h:
            began = time.perf_counter()
            report = self.run_at(T1)
            took = time.perf_counter() - began
        self.assertEqual((report.total, report.skipped, h.calls), (1273, 1273, 0))
        self.assertLess(took, 5.0)


class TestProgressAndStop(Base):
    def test_steps_counts_and_live_list(self):
        self.day("2026-10-01")
        self.day("2026-10-02")
        p = Progress()
        self.run_at(T0, progress=p)
        snap = p.snapshot()
        self.assertFalse(snap["active"])
        self.assertEqual([s["name"] for s in snap["steps"]],
                         ["finding", "checking", "copying", "rebuilding", "filling"])
        self.assertEqual(snap["counts"]["new"], 2)
        self.assertEqual(snap["counts"]["loaded"], 2)
        states = [r["state"] for r in snap["recent"]]
        self.assertEqual(states.count("loaded"), 2)
        self.assertIn("Sales", snap["recent"][0]["kind"])

    def test_time_left_while_copying(self):
        clock = [0.0]
        p = Progress(clock=lambda: clock[0])
        p.start("Run now", "2026-12-09T07:00:00")
        p.step("finding")
        clock[0] = 1
        p.step("checking", 10)
        clock[0] = 2
        p.tick(10)
        p.step("copying", 10)
        for _ in range(4):
            clock[0] += 3
            p.tick()
        snap = p.snapshot()
        # 6 files left at 3 s each, then rebuild and fill from the defaults
        self.assertEqual(snap["left"], 18 + 60 + 30)
        self.assertEqual(snap["step"], "copying")
        self.assertEqual((snap["done"], snap["total"]), (4, 10))
        self.assertTrue(0 < snap["percent"] < 100)

    def test_time_left_uses_past_runs(self):
        clock = [0.0]
        p = Progress(clock=lambda: clock[0])
        p.history = [({"rebuilding": 20.0, "filling": 5.0, "copying": 10.0}, 10)]
        p.start("Run now", "x")
        p.step("copying", 4)
        clock[0] = 2
        p.tick()
        self.assertEqual(p.snapshot()["left"], 6 + 20 + 5)

    def test_stop_ends_after_the_current_file_and_owes_the_rebuild(self):
        for d in ("2026-10-01", "2026-10-02", "2026-10-03"):
            self.day(d)
        p = Progress()
        real_handle = __import__("engine.runner", fromlist=["_handle"])._handle
        from engine import runner

        def stopping_handle(*a, **kw):
            out = real_handle(*a, **kw)
            p.request_stop()                     # Stop pressed while the first file loads
            return out
        runner._handle = stopping_handle
        try:
            report = self.run_at(T0, progress=p)
        finally:
            runner._handle = real_handle
        self.assertTrue(report.stopped)
        self.assertEqual(report.loaded, 1)
        self.assertFalse(report.rebuilt)
        self.assertEqual(self.builds, [])
        self.assertTrue(self.led.get_flag("needs_rebuild"))
        run = self.led.runs(1)[0]
        self.assertTrue(run["stopped"])
        nxt = self.run_at(T1)                     # the next run copies the other two and rebuilds
        self.assertEqual((nxt.loaded, nxt.rebuilt, nxt.stopped), (2, True, False))

    def test_stop_with_no_run_going_does_nothing(self):
        self.assertFalse(Progress().request_stop())


class TestRunLog(Base):
    def test_each_run_has_its_counts_and_its_own_files(self):
        self.day("2026-10-01")
        (self.drop / "odd.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.run_at(T0)
        self.day("2026-10-02")
        self.run_at(T1)
        newest, first = self.led.runs(2)
        self.assertEqual((first["new"], first["loaded"], first["failed"], first["skipped"]), (2, 1, 1, 0))
        self.assertEqual((newest["new"], newest["skipped"], newest["failed"]), (1, 2, 0))
        self.assertEqual(first["trigger"], "Run now")
        self.assertIn("copying", first["steps"])
        self.assertEqual([f["name"] for f in self.led.run_files(newest["id"])], ["2026-10-02/QC_Offtake_Fact_Zepto.csv"])
        self.assertEqual(sorted(f["outcome"] for f in self.led.run_files(first["id"])), ["loaded", "not_recognised"])

    def test_excel_log_has_runs_and_files(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from engine import runlog
        self.day("2026-10-01")
        self.run_at(T0)
        wb = load_workbook(BytesIO(runlog.workbook_bytes(self.led)))
        self.assertEqual(wb.sheetnames, ["Runs", "Files"])
        self.assertEqual(wb["Runs"].max_row, 2)
        self.assertEqual(wb["Files"]["B2"].value, "2026-10-01/QC_Offtake_Fact_Zepto.csv")
        self.assertEqual(wb["Files"]["D2"].value, "Loaded")

    def test_old_state_db_gets_the_new_columns(self):
        import sqlite3
        path = Path(self.tmp.name) / "old_state.db"
        c = sqlite3.connect(path)
        c.executescript("""
        CREATE TABLE folders (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL, label TEXT NOT NULL,
          paused INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE files (id INTEGER PRIMARY KEY, folder_id INTEGER NOT NULL, file_id TEXT NOT NULL, name TEXT NOT NULL,
          checksum TEXT NOT NULL, outcome TEXT NOT NULL, report_type TEXT, reason TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE runs (id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT, loaded INTEGER,
          not_loaded INTEGER, error TEXT);
        INSERT INTO runs (started, finished, loaded, not_loaded, error) VALUES ('2026-12-01T07:00:00', '2026-12-01T07:01:00', 3, 0, '');
        """)
        c.commit()
        c.close()
        led = Ledger(path)
        run = led.runs()[0]
        self.assertEqual((run["loaded"], run["new"], run["steps"], run["stopped"]), (3, None, {}, False))
        led.close()


def _frame(rows):
    return pd.DataFrame(rows)


class TestOfftakeCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.inbox = self.data / "inbox" / "sales"
        self.inbox.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, name, rows):
        write_csv(self.inbox / name, rows)

    def test_cached_stack_equals_reading_everything(self):
        self.add("20261201T070000_000000__a.csv", [offtake_row(qty=1, date="2026-10-01"),
                                                   offtake_row(qty=2, date="2026-10-02")])
        first = load.load_all_offtake(self.data, cache=True)
        pd.testing.assert_frame_equal(first, load.load_all_offtake(self.data))
        # a later file adds a day and corrects one: later rows replace earlier ones
        self.add("20261202T070000_000001__b.csv", [offtake_row(qty=9, date="2026-10-02"),
                                                   offtake_row(qty=3, date="2026-10-03")])
        again = load.load_all_offtake(self.data, cache=True)
        pd.testing.assert_frame_equal(again, load.load_all_offtake(self.data))
        self.assertEqual(sorted(again["Offtake (Qty)"].astype(float)), [1.0, 3.0, 9.0])

    def test_cache_is_not_used_when_an_older_file_changes(self):
        self.add("20261201T070000_000000__a.csv", [offtake_row(qty=1, date="2026-10-01")])
        load.load_all_offtake(self.data, cache=True)
        path = self.inbox / "20261201T070000_000000__a.csv"
        self.add(path.name, [offtake_row(qty=4, date="2026-10-01")])
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        got = load.load_all_offtake(self.data, cache=True)
        self.assertEqual(float(got["Offtake (Qty)"].iloc[0]), 4.0)

    def test_clear_cache(self):
        self.add("20261201T070000_000000__a.csv", [offtake_row(qty=1, date="2026-10-01")])
        load.load_all_offtake(self.data, cache=True)
        self.assertTrue((self.data / "cache" / load.OFFTAKE_CACHE).exists())
        load.clear_cache(self.data)
        self.assertFalse((self.data / "cache" / load.OFFTAKE_CACHE).exists())


class TestFillOnlyChangedDays(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def tables(self, db):
        import sqlite3
        c = sqlite3.connect(db)
        out = {}
        for t in ("fact_sales", "fact_listed", "fact_listing", "fact_size", "fact_supply",
                  "rollup_sales_day", "rollup_listing_day", "rollup_size_day", "dim_product", "dim_city"):
            out[t] = sorted(c.execute(f"SELECT * FROM {t}").fetchall(), key=repr)
        c.close()
        return out

    def test_only_new_or_changed_days_are_written_and_the_result_is_the_same(self):
        from api import build_db
        from tests.engine.test_fill_dashboard_db import _summaries
        src, db = self.root / "summaries", self.root / "huft.db"
        _summaries(src, ["2026-10-01", "2026-10-02"])
        stats = {}
        build_db.build(src, db, stats=stats)
        self.assertGreater(stats["days_written"], 0)
        build_db.build(src, db, stats=stats)
        self.assertEqual(stats["days_written"], 0)              # nothing changed, nothing written
        _summaries(src, ["2026-10-01", "2026-10-02", "2026-10-03"])
        build_db.build(src, db, stats=stats)
        written = stats["days_written"]
        self.assertGreater(written, 0)
        fresh = self.root / "fresh.db"
        build_db.build(src, fresh)
        self.assertEqual(self.tables(db), self.tables(fresh))
        build_db.forget_days(db)
        build_db.build(src, db, stats=stats)
        self.assertGreater(stats["days_written"], written)      # Rebuild everything writes every day


if __name__ == "__main__":
    unittest.main()
