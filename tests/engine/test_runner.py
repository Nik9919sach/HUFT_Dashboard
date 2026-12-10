"""One run: list each folder, skip files already handled, recognise, load, rebuild once."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from engine.ledger import Ledger
from engine.runner import run_once
from engine.sources import LocalFolderSource, SourceError, SourceFile
from pipeline import load
from tests.test_inbox_sales import offtake_row, write_csv

T0 = datetime(2026, 12, 9, 7, 0)
T1 = datetime(2026, 12, 10, 7, 0)


class FakeBuild:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, data_dir, out_dir):
        self.calls.append((data_dir, out_dir))
        if self.fail:
            raise RuntimeError("build broke")


class NativeFileSource(LocalFolderSource):
    def list_files(self):
        return super().list_files() + [SourceFile("g1", "Sheet", "t", "t", 0, False, "Google Docs and Sheets files are not supported. Upload the file as CSV or Excel.")]


class BrokenSource:
    def list_files(self):
        raise SourceError("Could not read the Drive folder: 404")


class TestRunOnce(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.drop, self.data, self.out = root / "drop", root / "data", root / "out"
        for d in (self.drop, self.data, self.out):
            d.mkdir()
        self.led = Ledger(":memory:")
        self.fid = self.led.add_folder("local", str(self.drop), "Drop")
        self.build = FakeBuild()

    def tearDown(self):
        self.tmp.cleanup()

    def run_at(self, now=T0, make_source=None, build=None):
        return run_once(now=now, ledger=self.led, make_source=make_source or (lambda f: LocalFolderSource(f.ref)),
                        data_dir=self.data, out_dir=self.out, build_fn=build or self.build)

    def drop_sales(self, name="QC_Offtake_Fact_Zepto.csv", qty=5, date="2026-10-01"):
        write_csv(self.drop / name, [offtake_row(qty=qty, date=date)])

    def test_files_in_date_subfolders_are_loaded_and_shown_with_their_folder(self):
        for day in ("2026-10-01", "2026-10-02"):
            (self.drop / day).mkdir()
            write_csv(self.drop / day / "QC_Offtake_Fact_Zepto.csv", [offtake_row(qty=5, date=day)])
        report = self.run_at()
        self.assertEqual(report.loaded, 2)
        names = sorted(f["name"] for f in self.led.files_view()["loaded"])
        self.assertEqual(names, ["2026-10-01/QC_Offtake_Fact_Zepto.csv", "2026-10-02/QC_Offtake_Fact_Zepto.csv"])
        self.assertEqual(len(list((self.data / "inbox" / "sales").glob("*.csv.gz"))), 2)
        self.assertEqual(self.run_at(now=T1).loaded, 0)   # nothing new the next day

    def test_new_files_are_loaded_and_build_runs_once(self):
        self.drop_sales("a.csv")
        self.drop_sales("b.csv", date="2026-10-02")
        report = self.run_at()
        self.assertEqual((report.loaded, report.not_loaded, report.rebuilt, report.errors), (2, 0, True, ()))
        self.assertEqual(len(self.build.calls), 1)
        self.assertEqual(len(list((self.data / "inbox" / "sales").iterdir())), 2)
        self.assertEqual(len(self.led.files_view()["loaded"]), 2)

    def test_second_run_does_nothing(self):
        self.drop_sales()
        self.run_at(T0)
        report = self.run_at(T1)
        self.assertEqual((report.loaded, report.not_loaded, report.rebuilt), (0, 0, False))
        self.assertEqual(len(self.build.calls), 1)

    def test_unrecognised_file_set_aside_with_reason_and_not_loaded_into_data(self):
        (self.drop / "odd.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        report = self.run_at()
        self.assertEqual((report.loaded, report.not_loaded), (0, 1))
        item = self.led.files_view()["not_loaded"][0]
        self.assertEqual(item["outcome"], "not_recognised")
        self.assertIn("do not match any report", item["reason"])
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertEqual(self.build.calls, [])

    def test_ambiguous_file_set_aside(self):
        # A made-up report the same size as Zepto inventory, so the file matches both equally
        from engine import signatures
        types = dict(signatures.REPORT_TYPES, twin=(signatures.REPORT_TYPES["zepto_inventory"] | {"Extra"}) - {"EAN"})
        (self.drop / "inv.csv").write_text("City,SKU Name,SKU Code,EAN,Units,Extra\nDelhi,a,b,c,1,x\n", encoding="utf-8")
        old = signatures.REPORT_TYPES
        signatures.REPORT_TYPES = types
        try:
            self.run_at()
        finally:
            signatures.REPORT_TYPES = old
        item = self.led.files_view()["not_loaded"][0]
        self.assertEqual(item["outcome"], "ambiguous")
        self.assertIn("more than one report", item["reason"])

    def test_same_name_new_content_is_reloaded_and_replaces_rows(self):
        self.drop_sales(qty=5)
        self.run_at(T0)
        self.drop_sales(qty=7)
        report = self.run_at(T1)
        self.assertEqual(report.loaded, 1)
        self.assertEqual(len(list((self.data / "inbox" / "sales").iterdir())), 2)
        rows = load.load_all_offtake(self.data)
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows["Offtake (Qty)"].iloc[0]), 7.0)

    def test_rejected_file_is_not_retried(self):
        (self.drop / "cities.csv").write_text("City,State\n", encoding="utf-8")
        self.run_at(T0)
        item = self.led.files_view()["not_loaded"][0]
        self.assertEqual((item["outcome"], item["reason"]), ("rejected", "The file has headers but no rows."))
        self.assertEqual(self.run_at(T1).not_loaded, 0)

    def test_failed_file_retried_next_run(self):
        self.drop_sales()

        class Flaky(LocalFolderSource):
            calls = 0

            def download(self, file, dest):
                Flaky.calls += 1
                if Flaky.calls == 1:
                    raise OSError("network dropped")
                super().download(file, dest)

        first = self.run_at(T0, make_source=lambda f: Flaky(f.ref))
        self.assertEqual(self.led.files_view()["not_loaded"][0]["outcome"], "failed")
        self.assertIn("network dropped", self.led.files_view()["not_loaded"][0]["reason"])
        self.assertEqual(first.loaded, 0)
        second = self.run_at(T1, make_source=lambda f: Flaky(f.ref))
        self.assertEqual(second.loaded, 1)
        self.assertEqual(self.led.files_view()["not_loaded"], [])

    def test_unreachable_folder_does_not_stop_other_folders(self):
        bad = self.led.add_folder("drive", "missing", "Gone")
        self.drop_sales()
        report = self.run_at(make_source=lambda f: BrokenSource() if f.id == bad else LocalFolderSource(f.ref))
        self.assertEqual(report.loaded, 1)
        self.assertEqual(len(report.errors), 1)
        self.assertIn("Gone", report.errors[0])
        self.assertIn("404", self.led.last_run().error)

    def test_paused_folder_skipped(self):
        self.drop_sales()
        self.led.set_paused(self.fid, True)
        self.assertEqual(self.run_at().loaded, 0)

    def test_build_failure_keeps_loaded_files_and_retries_build_next_run(self):
        self.drop_sales()
        first = self.run_at(T0, build=FakeBuild(fail=True))
        self.assertEqual(first.loaded, 1)
        self.assertFalse(first.rebuilt)
        self.assertTrue(any("build broke" in e for e in first.errors))
        self.assertTrue(self.led.get_flag("needs_rebuild"))
        second = self.run_at(T1)
        self.assertTrue(second.rebuilt)
        self.assertFalse(self.led.get_flag("needs_rebuild"))

    def test_google_native_file_listed_as_not_loaded(self):
        self.run_at(make_source=lambda f: NativeFileSource(f.ref))
        item = self.led.files_view()["not_loaded"][0]
        self.assertEqual((item["name"], item["outcome"]), ("Sheet", "unsupported"))

    def test_temp_excel_file_ignored(self):
        (self.drop / "~$book.xlsx").write_bytes(b"lock")
        self.assertEqual((self.run_at().loaded, self.run_at().not_loaded), (0, 0))
        self.assertEqual(self.led.files_view(), {"loaded": [], "not_loaded": []})

    def test_clock_is_passed_in(self):
        self.drop_sales()
        self.run_at(T0)
        self.assertEqual(self.led.files_view()["loaded"][0]["at"], "2026-12-09T07:00:00")
        self.assertEqual(self.led.last_run().started, T0)

    def test_loaded_item_shows_plain_report_name(self):
        self.drop_sales()
        self.run_at()
        self.assertEqual(self.led.files_view()["loaded"][0]["report_type"], "sales")


if __name__ == "__main__":
    unittest.main()
