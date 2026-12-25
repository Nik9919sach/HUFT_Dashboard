"""The ledger remembers folders, every file seen, and every run."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from engine.ledger import Folder, Ledger

T0 = datetime(2026, 12, 9, 7, 0)
T1 = datetime(2026, 12, 10, 7, 0)


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.led = Ledger(":memory:")
        self.fid = self.led.add_folder("local", "C:/drop", "Drop folder")

    def rec(self, outcome, checksum="c1", file_id="f1", name="a.csv", report_type=None, reason="", at=T0):
        self.led.record(self.fid, file_id, name, checksum, outcome, report_type, reason, at)

    def test_last_loaded_per_report_type_for_the_settings_list(self):
        self.assertEqual(self.led.last_loaded(), {})
        self.rec("loaded", "c1", "f1", "a.csv", "zepto_po", at=T0)
        self.rec("loaded", "c2", "f2", "b.csv", "zepto_po", at=T1)
        self.rec("rejected", "c3", "f3", "c.csv", "instamart_po", at=T1)
        self.assertEqual(self.led.last_loaded(), {"zepto_po": T1.isoformat(timespec="seconds")})

    def test_add_and_list_folders(self):
        self.assertEqual(self.led.folders(), [Folder(self.fid, "local", "C:/drop", "Drop folder", False)])

    def test_pause_folder(self):
        self.led.set_paused(self.fid, True)
        self.assertTrue(self.led.folders()[0].paused)

    def test_unseen_file_is_not_final(self):
        self.assertFalse(self.led.is_final(self.fid, "f1", "c1"))

    def test_loaded_file_is_final_for_same_checksum(self):
        self.rec("loaded", report_type="sales")
        self.assertTrue(self.led.is_final(self.fid, "f1", "c1"))

    def test_changed_checksum_is_not_final(self):
        self.rec("loaded", report_type="sales")
        self.assertFalse(self.led.is_final(self.fid, "f1", "c2"))

    def test_failed_file_is_retried(self):
        self.rec("failed", reason="boom")
        self.assertFalse(self.led.is_final(self.fid, "f1", "c1"))

    def test_not_recognised_stays_final_until_checksum_changes(self):
        for outcome in ("not_recognised", "ambiguous", "unsupported"):
            with self.subTest(outcome=outcome):
                self.rec(outcome, file_id=outcome)
                self.assertTrue(self.led.is_final(self.fid, outcome, "c1"))
                self.assertFalse(self.led.is_final(self.fid, outcome, "c9"))

    def test_view_splits_loaded_and_not_loaded(self):
        self.rec("loaded", file_id="f1", name="sales.csv", report_type="sales")
        self.rec("not_recognised", file_id="f2", name="odd.csv", reason="Columns do not match any report.")
        view = self.led.files_view()
        self.assertEqual([f["name"] for f in view["loaded"]], ["sales.csv"])
        self.assertEqual([f["name"] for f in view["not_loaded"]], ["odd.csv"])
        self.assertEqual(view["not_loaded"][0]["reason"], "Columns do not match any report.")
        self.assertEqual(view["loaded"][0]["folder_label"], "Drop folder")
        self.assertEqual(view["loaded"][0]["report_type"], "sales")

    def test_view_shows_latest_outcome_only(self):
        self.rec("failed", reason="boom", at=T0)
        self.rec("loaded", report_type="sales", at=T1)
        view = self.led.files_view()
        self.assertEqual(len(view["loaded"]), 1)
        self.assertEqual(view["not_loaded"], [])

    def test_removed_folder_keeps_history_hidden(self):
        self.rec("loaded", report_type="sales")
        self.led.remove_folder(self.fid)
        self.assertEqual(self.led.folders(), [])
        self.assertEqual(self.led.files_view(), {"loaded": [], "not_loaded": []})

    def test_last_run_and_flag_roundtrip(self):
        self.assertIsNone(self.led.last_run())
        run = self.led.start_run(T0)
        self.led.finish_run(run, T1, loaded=2, not_loaded=1, error="")
        last = self.led.last_run()
        self.assertEqual((last.started, last.finished, last.loaded, last.not_loaded, last.error), (T0, T1, 2, 1, ""))
        self.assertFalse(self.led.get_flag("needs_rebuild"))
        self.led.set_flag("needs_rebuild", True)
        self.assertTrue(self.led.get_flag("needs_rebuild"))

    def test_state_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state.db"
            a = Ledger(db)
            fid = a.add_folder("drive", "abc", "Drive")
            a.record(fid, "f1", "a.csv", "c1", "loaded", "sales", "", T0)
            a.close()
            b = Ledger(db)
            self.assertTrue(b.is_final(fid, "f1", "c1"))
            b.close()


if __name__ == "__main__":
    unittest.main()
