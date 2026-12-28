"""The page folder for Vercel (scripts/build_deploy_folder.py)."""
import re
import tempfile
import unittest
from pathlib import Path

from scripts import build_deploy_folder as bd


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

    def test_has_every_file_the_page_loads(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        used = re.findall(r'(?:src|href)="(?!https?:|/|#|data:)([^"?]+)', html)
        for name in ["api.js", "rca.js", "rca.css", "trends.js", "styles.css", "img/huft.svg"]:
            self.assertIn(name, used)
        for name in used:
            self.assertIn(name, self.files)

    def test_has_the_files_trends_loads_later_and_the_platform_logos(self):
        for name in ["trends-calc.js", "trends-view.js", "img/blinkit.png", "img/zepto.png", "img/instamart.png"]:
            self.assertIn(name, self.files)
        self.assertEqual(len([n for n in self.files if n.startswith("vendor/") and n.endswith(".js")]), 5)

    def test_has_no_sales_data(self):
        """The page asks the service for its numbers after sign-in, so client data never goes to Vercel."""
        self.assertEqual([n for n in self.files if n.endswith(".json") or n.startswith("summaries")], [])

    def test_leaves_out_test_pages_and_mockups(self):
        for name in self.files:
            self.assertFalse("tests" in name or "bench" in name or name.startswith("mockups/"), name)
            self.assertNotIn(name, ["speed.html", "ui-check.js", "metrics.js"])

    def test_settings_does_not_tell_a_visitor_to_start_the_service(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn(bd.DEMO_SETTINGS_NOTE, html)
        self.assertNotIn("api.serve", html)


if __name__ == "__main__":
    unittest.main()
