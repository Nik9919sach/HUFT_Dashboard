"""Run now fills the dashboard's database after it rebuilds the numbers (made-up files, no client data)."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from engine.config import load
from engine.service import build_and_fill


def _summaries(folder, days):
    """The smallest summary files api.build_db reads: one sale per day."""
    folder.mkdir(parents=True, exist_ok=True)
    sales_cols = ["date", "platform", "city", "product", "gmv", "net_sales", "units", "units_without_discount",
                  "osa_x_units", "osa_units", "listing_sum", "listing_count"]
    (folder / "sales.json").write_text(json.dumps({"columns": sales_cols, "rows": [
        [d, "Zepto", "Pune", "1", 100.0, 80.0, 1, 1.0, 90.0, 1, 90.0, 1] for d in days]}), encoding="utf-8")
    (folder / "listing.json").write_text(json.dumps({"columns": ["date", "platform", "city", "brand", "category",
                                                                 "listing_sum", "listing_count"], "rows": []}))
    (folder / "sizes.json").write_text(json.dumps({"columns": ["date", "platform", "city", "category",
                                                               "category_size_sp"], "rows": []}))
    (folder / "supply.json").write_text(json.dumps({"columns": ["po_date", "platform", "city", "pos_raised", "po_lines",
                                                                "units_ordered", "units_dispatched", "units_received",
                                                                "closed_ordered", "closed_received", "units_lost",
                                                                "days_sum", "days_lines"], "rows": []}))
    (folder / "products.json").write_text(json.dumps({"columns": ["platform", "product", "brand", "category", "variant",
                                                                  "size", "group"],
                                                      "rows": [["Zepto", "1", "HUFT", "Dog Treats", "A", "1 kg", 0]]}))
    (folder / "geo.json").write_text(json.dumps({"cities": {"Pune": ["Maharashtra", "West"]}}))


class TestRunNowFillsTheDashboardDb(unittest.TestCase):
    def test_config_reads_the_dashboard_db_from_the_api_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.toml"
            p.write_text('[engine]\ndata_dir = "data"\n[api]\ndata_db = "dash/huft.db"\n', encoding="utf-8")
            self.assertEqual(load(p).dashboard_db, Path(tmp) / "dash" / "huft.db")
            p.write_text('[engine]\ndata_dir = "data"\n', encoding="utf-8")
            self.assertIsNone(load(p).dashboard_db)

    def test_rebuild_then_fill(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            p = tmp / "config.toml"
            p.write_text('[engine]\ndata_dir = "data"\n[api]\ndata_db = "huft.db"\n', encoding="utf-8")
            config = load(p)
            days = ["2026-10-01", "2026-10-02", "2026-10-03"]
            run = build_and_fill(config, rebuild=lambda data_dir, out_dir: _summaries(Path(out_dir), days))
            run(tmp / "data", tmp / "summaries")
            c = sqlite3.connect(tmp / "huft.db")
            got = [r[0] for r in c.execute("SELECT DISTINCT date FROM rollup_sales_day ORDER BY date")]
            c.close()
            self.assertEqual(got, days)

    def test_a_fill_reads_the_new_data_into_memory(self):
        """The run and the dashboard are one service: after a fill the new day totals are in memory,
        so the first click after a run does not wait for them."""
        from api import metrics as M
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            p = tmp / "config.toml"
            p.write_text('[engine]\ndata_dir = "data"\n[api]\ndata_db = "huft.db"\n', encoding="utf-8")
            M.clear_cache()
            build_and_fill(load(p), rebuild=lambda d, o: _summaries(Path(o), ["2026-10-01"]))(tmp / "data", tmp / "summaries")
            held = {k[2] if k[0] in ("full", "dim_days") else k[0] for k in M._FULL}
            self.assertTrue({"rollup_sales_day", "brand", "category", "product_day"} <= held, held)
            M.clear_cache()

    def test_no_dashboard_db_means_rebuild_only(self):
        calls = []

        class C:
            dashboard_db = None
        build_and_fill(C(), rebuild=lambda d, o: calls.append("rebuild"), fill=lambda o, db: calls.append("fill"))("d", "o")
        self.assertEqual(calls, ["rebuild"])


    def test_a_run_with_no_new_files_still_catches_the_dashboard_up(self):
        """The rebuilt numbers have 3 days, the dashboard database 1: the run fills the other 2."""
        from engine.service import Engine, dashboard_days
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            p = tmp / "config.toml"
            p.write_text('[engine]\ndata_dir = "data"\nout_dir = "summaries"\n[api]\ndata_db = "huft.db"\n',
                         encoding="utf-8")
            config = load(p)
            _summaries(tmp / "summaries", ["2026-10-01"])
            from api import build_db
            build_db.build(tmp / "summaries", tmp / "huft.db")
            _summaries(tmp / "summaries", ["2026-10-01", "2026-10-02", "2026-10-03"])
            engine = Engine(config, None, None, None, None)
            self.assertTrue(engine.catch_up_dashboard())
            self.assertEqual(sorted(dashboard_days(tmp / "huft.db")), ["2026-10-01", "2026-10-02", "2026-10-03"])
            self.assertFalse(engine.catch_up_dashboard())      # already up to date: nothing to do


if __name__ == "__main__":
    unittest.main()
