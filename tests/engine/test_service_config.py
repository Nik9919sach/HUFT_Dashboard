"""The engine's settings and the Drive link reader (moved from the old server tests)."""
import tempfile
import unittest
from pathlib import Path

from engine.config import load
from engine.service import drive_folder_id


class TestConfig(unittest.TestCase):
    def test_load_reads_values_and_resolves_paths_against_config_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.toml"
            p.write_text('[engine]\nrun_time = "06:30"\ndata_dir = "data"\n', encoding="utf-8")
            c = load(p)
            self.assertEqual((c.run_time.hour, c.run_time.minute), (6, 30))
            self.assertEqual(c.data_dir, Path(tmp) / "data")
            self.assertEqual(c.db_path, Path(tmp) / "engine" / "state.db")

    def test_example_config_loads_for_the_engine_and_the_dashboard(self):
        from api.config import load as load_api
        example = Path(__file__).resolve().parents[2] / "config.example.toml"
        self.assertEqual(load(example).run_time.hour, 7)
        self.assertEqual(load_api(str(example)).port, 8060)

    def test_old_admin_section_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.toml"
            p.write_text('[admin]\npassword_hash = "h"\nsecret_key = "s"\n[engine]\n', encoding="utf-8")
            self.assertFalse(hasattr(load(p), "admin_password_hash"))


class TestDriveFolderId(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(drive_folder_id("https://drive.google.com/drive/u/0/folders/XYZ_9-a"), "XYZ_9-a")
        self.assertEqual(drive_folder_id("  XYZ_9-a  "), "XYZ_9-a")
        self.assertEqual(drive_folder_id("https://drive.google.com/open?id=XYZ"), "XYZ")
        self.assertEqual(drive_folder_id("not a link!"), "")


if __name__ == "__main__":
    unittest.main()
