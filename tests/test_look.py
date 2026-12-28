"""Skeleton loading and motion (28 Dec 2026): site/look.js checked in Node, and the page wiring
checked from the files, so a missing script, an animation without a reduced-motion stop or a
default date change shows up without a browser."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
INDEX = (SITE / "index.html").read_text(encoding="utf-8")
CSS = (SITE / "look.css").read_text(encoding="utf-8")
APP = (SITE / "app.js").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_look_js_in_node():
    r = subprocess.run(["node", str(ROOT / "tests" / "js" / "run-look-tests.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_look_loads_before_the_pages_that_use_it():
    order = [m for m in re.findall(r'<script src="([\w-]+\.js)\?v=', INDEX)]
    assert order.index("look.js") < order.index("app.js") < order.index("rca.js")
    assert 'href="look.css?v=' in INDEX


def test_every_animation_stops_for_reduced_motion():
    reduced = re.search(r"@media \(prefers-reduced-motion: reduce\) \{(.*?)\n\}", CSS, re.S).group(1)
    for sel in (".sk", ".card-trend *", ".tr-tree .tr-box", ".tr-run-area", ".rca-steps *", ".rca-in > .rca-card", ".set-done", ".tr-runner"):
        assert sel in reduced, sel
    # Each keyframe animation used is one of the few defined here, none runs forever except the skeleton shine.
    infinite = re.findall(r"animation:[^;]*infinite", CSS)
    assert all("sk-shine" in a for a in infinite), infinite


def test_animations_stay_under_about_a_second():
    for dur in re.findall(r"animation: [\w-]+ ([\d.]+)s", CSS):
        assert float(dur) <= 1.0 or dur == "1.3", dur      # 1.3 s is the skeleton shine, which loops


def test_pages_open_on_their_own_dates():
    assert "LOOK.latestWeek(state.salesDates)" in APP and "LOOK.latestMonth(state.salesDates)" in APP
    assert 'DEFAULT_PRESET = "day"' not in APP
    # Picking dates yourself keeps them on both pages.
    assert APP.count("state.datesByHand = true") >= 2


def test_home_trend_lines_come_from_home_and_skip_stock():
    assert '"/home/sparks"' in APP
    js = re.search(r"const TREND_GROUP = \{\};(.*?)// Which way", APP, re.S).group(1)
    assert "STOCK_CARDS" not in js


def test_home_lines_are_not_drawn_with_dashes():
    # A dash on a stretched line (vector-effect: non-scaling-stroke) is measured in screen pixels,
    # so it left a gap in the middle of every line. The line is uncovered from left to right instead.
    assert not re.search(r"\.spark-line[^}]*stroke-dasharray", CSS)
    assert "stroke-dashoffset" not in re.search(r"@keyframes line-draw \{(.*)\}", CSS).group(1)
