"""Static checks on the Trends page files. No browser needed.
Each check guards a bug or a rule from docs/trends-review.md."""
import re
from pathlib import Path

from api.insights import RULES as API_RULES

SITE = Path(__file__).resolve().parents[1] / "site"
TRENDS = (SITE / "trends.js").read_text(encoding="utf-8")
VIEW = (SITE / "trends-view.js").read_text(encoding="utf-8")
INDEX = (SITE / "index.html").read_text(encoding="utf-8")


def test_trends_rules_match_home():
    m = re.search(r"const RULES = \{([^}]*)\}", TRENDS)
    pairs = dict(re.findall(r"(\w+):\s*(\d+)", m.group(1)))
    for k in ("lowOsaPct", "lowListingPct", "lowFillRatePct"):
        assert int(pairs[k]) == API_RULES[k], k
    js = (SITE / "insights.js").read_text(encoding="utf-8")
    for k in ("lowOsaPct", "lowListingPct", "lowFillRatePct"):
        assert re.search(k + r":\s*" + str(API_RULES[k]) + r"\b", js), k


def test_every_slot_trends_draws_into_exists_once():
    block = re.search(r"const EL = \{(.*?)\};", TRENDS, re.S).group(1)
    ids = re.findall(r'"(tr-[\w-]+)"', block)
    assert ids
    for i in ids:
        assert INDEX.count('id="' + i + '"') == 1, i


def test_no_duplicate_ids_in_trends_section():
    a = INDEX.index('id="page-trends"')
    b = INDEX.index("</section>", INDEX.index('id="tr-movers-band"'))
    ids = re.findall(r'\sid="([^"]+)"', INDEX[a:b])
    dup = {i for i in ids if ids.count(i) > 1}
    assert not dup, dup
    # chart cards take ids of their own; a slot must never share one (bug 0 in the review log)
    card_ids = set(re.findall(r'<\$\{Card\} id="([\w-]+)"', VIEW))
    assert len(card_ids) >= 5
    assert not card_ids & set(ids), card_ids & set(ids)


def test_versions_line_up():
    v = re.search(r'const VERSION = "([^"]+)"', TRENDS).group(1)
    assert "trends.js?v=" + v in INDEX
    assert "styles.css?v=" + v in INDEX


def test_lazy_files_exist():
    vendor = re.search(r"const VENDOR = \[(.*?)\];", TRENDS, re.S).group(1)
    for f in re.findall(r'"([\w./-]+\.js)', vendor):
        assert (SITE / f).exists(), f


def test_single_file_build_lists_real_files():
    src = (SITE.parent / "scripts" / "build_single_file.py").read_text(encoding="utf-8")
    names = re.findall(r'"([\w-]+\.js)"', re.search(r"SCRIPTS = \[(.*?)\]", src, re.S).group(1))
    for n in names:
        assert (SITE / n).exists(), n
    assert "trends-chart.js" not in names


def test_no_bar_charts_or_donuts_on_trends():
    used = re.search(r"const \{([^}]*)\} = RC;", VIEW).group(1)
    for name in ("Bar", "BarChart", "Pie", "PieChart", "RadialBar", "RadialBarChart"):
        assert name not in [x.strip() for x in used.split(",")], name
    assert "RC.Bar" not in VIEW and "RC.Pie" not in VIEW


def test_no_cdn_calls():
    for text in (TRENDS, VIEW, INDEX):
        for host in ("unpkg.com", "cdnjs", "jsdelivr", "esm.sh"):
            assert host not in text, host


def test_test_pages_run_under_the_api_server():
    """Bug 4: the API server's CSP blocks inline scripts and framing, so the Trends test page keeps its
    script in a file and opens the dashboard in its own window."""
    page = (SITE / "trends-tests.html").read_text(encoding="utf-8")
    assert "<iframe" not in page
    assert not re.search(r"<script>(?!\s*</script>)", page)
    bench = (SITE / "trends-bench.html").read_text(encoding="utf-8")
    assert not re.search(r"<script>(?!\s*</script>)", bench)


def test_charts_take_keyboard_focus_and_no_tiny_text():
    """Review findings 3, 4 and 18: every Recharts chart has its keyboard layer, heat cells take focus,
    and no chart text is drawn under 12 px."""
    view = (SITE / "trends-view.js").read_text(encoding="utf-8")
    assert "accessibilityLayer=${true}" in view
    assert "onFocus=" in view and "tabIndex=${at.ri === ri" in view
    assert not re.search(r'fontSize=(?:"|\$\{)(?:[0-9]|1[01])(?:\.\d+)?(?:"|\})', view)
