"""The demo folder for Vercel (scripts/build_deploy_folder.py)."""
import tempfile
import unittest
from pathlib import Path

from scripts import build_deploy_folder as bd

SITE = Path(__file__).resolve().parent.parent / "site"
HAS_SUMMARIES = all((SITE / "summaries" / p).exists() for p in bd.DATA_FILES)


@unittest.skipUnless(HAS_SUMMARIES, "site/summaries is not built (run python -m pipeline.build)")
class TestDeployFolder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "deploy"
        bd.build(cls.out)
        cls.files = sorted(p.relative_to(cls.out).as_posix() for p in cls.out.rglob("*") if p.is_file())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_has_the_page_its_scripts_images_and_data(self):
        for name in ["index.html", "styles.css", "img/huft.svg", "summaries/sales.json", "summaries/latest/sales.json",
                     "summaries/latest/listing.json", "summaries/latest/sizes.json", "summaries/geo.json"] + bd.SCRIPTS:
            self.assertIn(name, self.files)

    def test_leaves_out_test_pages_stress_data_and_mockups(self):
        for name in self.files:
            self.assertFalse(name.endswith("tests.html"), name)
            self.assertFalse(name.startswith("summaries/stress/"), name)
            self.assertFalse(name.startswith("mockups/"), name)
            self.assertNotIn(name, ["speed.html", "ui-check.js"])

    def test_settings_says_it_works_on_the_live_server(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn(bd.DEMO_SETTINGS_NOTE, html)
        self.assertNotIn("Start the service to link folders", html)

    def test_every_script_the_page_loads_is_in_the_folder(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        for script in bd.SCRIPTS:
            self.assertIn('src="' + script, html)


if __name__ == "__main__":
    unittest.main()
