"""The redesigned Trends page, in a real browser against the real API (site/summaries/ -> huft.db).

Checks what a reader sees: summary cards with Home's numbers for the picked dates, a main net
sales chart (bars plus a 7-day average), a drill-in chart with value labels when a card is
clicked, a platform share ring, quick period buttons in place of the old zoom strip, charts that
are not squeezed in the Daily view, table views that show exactly the API's numbers in the page's
formats, hover that shows one tooltip on every chart, and no console errors."""
import threading

import pytest
from cryptography.fernet import Fernet
from werkzeug.serving import make_server

from api import build_db
from api import db as dbmod
from api import fmt
from api.app import create_app
from api.auth import store
from api.config import Config
from tests.api import refcheck as rc

pytestmark = pytest.mark.skipif(not rc.SUMMARIES.joinpath("sales.json").exists(),
                                reason="needs site/summaries/ (kept out of Git)")
USER, PASS = "viewer1", "correct-horse-battery"
PLATFORMS = ["Blinkit", "Zepto", "Instamart"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("ui")
    build_db.build(rc.SUMMARIES, d / "huft.db")
    cfg = Config(data_db=str(d / "huft.db"), auth_db=str(d / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, rate_per_min=100000, site_dir=str(rc.ROOT / "site"))
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, USER, PASS, role="viewer", now=cfg.clock())
    conn.close()
    app = create_app(cfg)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{server.server_port}/", "app": app}
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def wait(page, js, timeout=60000):
    # The page's CSP blocks Playwright's wait_for_function (it evaluates strings), so poll.
    import time
    end = time.perf_counter() + timeout / 1000
    while time.perf_counter() < end:
        if page.evaluate(js):
            return
        page.wait_for_timeout(50)
    raise AssertionError("timed out: " + js)


@pytest.fixture(scope="module")
def page(site, browser):
    pg = browser.new_page(viewport={"width": 1400, "height": 1000})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and "401" not in m.text else None)
    pg.goto(site["url"])
    wait(pg, "() => { const l = document.getElementById('login'); return l && !l.hidden; }")
    pg.fill("#login-user", USER)
    pg.fill("#login-pass", PASS)
    pg.click("#login-form button[type=submit]")
    wait(pg, "() => document.querySelectorAll('#cards .card').length > 0")
    pg.click('nav a[data-page="trends"]')
    wait(pg, "() => window.HUFT_TRENDS && window.HUFT_TRENDS.draws > 0")
    wait(pg, DRAWN)
    return pg


DRAWN = ("() => { const cards = document.querySelectorAll('#page-trends .trend-grid:not([hidden]) [data-chart], #trend-main:not([hidden]) [data-chart]');"
         " return Array.from(cards).every(c => c.querySelector('svg.recharts-surface, svg.ring-svg, .chart-empty'))"
         " && document.querySelectorAll('#trend-kpis [data-kpi]').length > 0; }")
PRESETS = ["7D", "30D", "90D", "This month", "All dates"]
SMALL_CHARTS = 12          # net sales tree 5, discount 1, availability 3, supply 3


def settle(page, draws):
    """New numbers in, and every visible chart drawn by React (it measures, then draws)."""
    wait(page, f"() => window.HUFT_TRENDS.draws > {draws}")
    wait(page, DRAWN)
    page.wait_for_timeout(600)          # the bars' short grow animation


def api_answer(site, page, call, home=False):
    """The API's own answer for the body the page last sent, signed in as the same user.
    home=True asks Home's card call for the same filters and dates (no grain)."""
    body = dict(page.evaluate("() => window.HUFT_TRENDS.lastBody"))
    c = site["app"].test_client()
    r = c.post("/api/v1/auth/login", json={"username": USER, "password": PASS})
    h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}
    if home:
        body.pop("grain", None)
        r = c.post("/api/v1/home/" + call, json=body, headers=h)
    else:
        r = c.post("/api/v1/trends/" + call, json=body, headers=h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def table_of(page, chart_id):
    """Open a chart's table view and read it: header row and body rows as text."""
    card = f'[data-chart="{chart_id}"]'
    page.click(card + " .tv-toggle")
    rows = page.eval_on_selector_all(card + " table tr", "trs => trs.map(tr => Array.from(tr.cells).map(c => c.textContent.trim()))")
    page.click(card + " .tv-toggle")      # back to the chart
    return rows[0], rows[1:]


def pick_period(page, label):
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click(f'#trend-presets button:text-is("{label}")')
    settle(page, draws)


def test_every_chart_draws_without_errors(page):
    assert page.eval_on_selector_all("#trend-kpis [data-kpi]", "els => els.length") == 8
    assert page.eval_on_selector_all("#trend-kpis [data-kpi] svg.kpi-spark", "els => els.length") == 8
    assert page.eval_on_selector_all("#page-trends .trend-grid [data-chart] svg.recharts-surface", "els => els.length") == SMALL_CHARTS
    assert page.locator('[data-chart="net_sales"] svg.recharts-surface').count() == 1
    assert page.locator('[data-chart="platform_share"] svg.ring-svg').count() == 1
    assert page.eval_on_selector_all("#page-trends .chart-error, #page-trends .kpi-error", "e => e.length") == 0
    assert page.errors == []


def test_quick_periods_replace_the_zoom_strip(page):
    assert page.locator("#trend-zoom, #trend-zoom-field, .recharts-brush").count() == 0
    labels = page.eval_on_selector_all("#trend-presets button", "bs => bs.map(b => b.textContent.trim())")
    assert labels == PRESETS
    assert page.locator('#trend-presets button[aria-pressed="true"]').inner_text().strip() == "30D"


def test_daily_charts_are_not_squeezed(page):
    assert page.evaluate("() => window.HUFT_TRENDS.state.grain") == "day"
    sizes = page.eval_on_selector_all("#page-trends .trend-grid [data-chart] .recharts-wrapper",
                                      "els => els.map(e => [e.clientWidth, e.clientHeight])")
    assert sizes and all(w >= 480 and h >= 220 for w, h in sizes), sizes
    w, h = page.eval_on_selector('[data-chart="net_sales"] .recharts-wrapper', "e => [e.clientWidth, e.clientHeight]")
    assert w >= 700 and h >= 280, (w, h)


def test_summary_cards_show_homes_numbers(page, site):
    d = api_answer(site, page, "cards/sales", home=True)
    shown = dict(page.eval_on_selector_all("#trend-kpis [data-kpi]",
                                           "els => els.map(e => [e.dataset.kpi, e.querySelector('.kpi-value').textContent.trim()])"))
    fmt_of = {"gmv_mrp": fmt.money, "net_sales": fmt.money, "units_sold": fmt.whole, "discount_pct": fmt.pct,
              "aov": fmt.money, "atq": fmt.one, "platform_mix": fmt.pct, "contribution_pct": fmt.pct}
    for key, f in fmt_of.items():
        assert shown[key] == f(d["top"][key]), key


def test_main_chart_is_bars_with_a_seven_day_average(page, site):
    d = api_answer(site, page, "sales/net_sales")
    n = len(d["periods"])
    assert page.locator('[data-chart="net_sales"] .recharts-bar-rectangle').count() == n
    assert page.locator('[data-chart="net_sales"] .recharts-line-curve').count() == (1 if n > 7 else 0)
    head, rows = table_of(page, "net_sales")
    assert head == ["Period", "All picked platforms"]
    assert [r[0] for r in rows] == [p["label"] for p in d["periods"]]
    assert [r[1] for r in rows] == [fmt.money(v) for v in d["all"]]


def test_card_click_opens_bars_with_value_labels(page, site):
    assert page.locator('[data-chart="drill"]').count() == 0
    page.click('#trend-kpis [data-kpi="units_sold"]')
    wait(page, "() => !!document.querySelector('[data-chart=\"drill\"] svg.recharts-surface')")
    page.wait_for_timeout(600)
    assert page.locator('#trend-kpis [data-kpi="units_sold"][aria-pressed="true"]').count() == 1
    d = api_answer(site, page, "sales/units_sold")
    n = len(d["periods"])
    assert page.locator('[data-chart="drill"] .recharts-bar-rectangle').count() == n
    labels = page.locator('[data-chart="drill"] .bar-label').count()
    assert 1 <= labels <= (n if n <= 14 else 3)
    _, rows = table_of(page, "drill")
    assert [r[1] for r in rows] == [fmt.whole(v) for v in d["all"]]
    page.click('#trend-kpis [data-kpi="units_sold"]')          # a second click closes it
    page.wait_for_timeout(300)
    assert page.locator('[data-chart="drill"]').count() == 0


def test_platform_ring_shows_each_platforms_share(page, site):
    d = api_answer(site, page, "cards/sales", home=True)
    per = {p["platform"]: p["m"]["net_sales"] for p in d["per_platform"]}
    total = sum(v or 0 for v in per.values())
    rows = page.eval_on_selector_all('[data-chart="platform_share"] .ring-row',
                                     "rs => rs.map(r => [r.dataset.name, r.querySelector('.ring-share').textContent.trim(), r.querySelector('.ring-val').textContent.trim()])")
    assert [r[0] for r in rows] == list(per)
    for name, share, val in rows:
        assert val == fmt.money(per[name])
        assert share == fmt.pct(100 * (per[name] or 0) / total)


def test_period_buttons_change_the_dates(page, site):
    pick_period(page, "7D")
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    assert st["preset"] == "7d"
    d = api_answer(site, page, "sales/net_sales")
    assert len(d["periods"]) <= 7
    assert page.locator('[data-chart="net_sales"] .recharts-bar-rectangle').count() == len(d["periods"])
    pick_period(page, "30D")


def test_table_view_shows_the_api_numbers_by_platform(page, site):
    d = api_answer(site, page, "sales/discount_pct")
    head, rows = table_of(page, "discount")
    assert head == ["Period", "All picked platforms"] + PLATFORMS
    for i, r in enumerate(rows):
        assert r[1] == fmt.pct(d["all"][i])
        assert r[2:] == [fmt.pct(d["by_platform"][p][i]) for p in PLATFORMS]
    s = api_answer(site, page, "supply/units_ordered")
    head, rows = table_of(page, "supply_units_ordered")
    assert head == ["Period"] + s["platforms"]
    assert [r[1:] for r in rows] == [[fmt.whole(s["by_platform"][p][i]) for p in s["platforms"]] for i in range(len(s["periods"]))]


def test_hover_shows_one_tooltip_on_every_chart(page):
    page.locator('[data-chart="net_sales"]').scroll_into_view_if_needed()
    box = page.locator('[data-chart="net_sales"] .recharts-wrapper').bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.5)
    page.wait_for_timeout(300)
    tip = page.locator('[data-chart="net_sales"] .tt').inner_text()
    assert "₹" in tip and "All picked platforms" in tip
    others = page.eval_on_selector_all('#page-trends .trend-grid [data-chart] .tt', "e => e.length")
    assert others >= 6
    page.mouse.move(5, 5)


def test_weekly_and_monthly(page):
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="week"]')
    settle(page, draws)
    _, rows = table_of(page, "net_sales")
    assert rows and all(r[0].startswith("Week of") for r in rows)
    assert page.locator('[data-chart="net_sales"] .recharts-bar-rectangle').count() == len(rows)
    assert page.locator('[data-chart="net_sales"] .recharts-line-curve').count() == 0     # the average is daily only
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="month"]')
    settle(page, draws)
    assert page.locator("#trend-summary .trend-gate").is_visible()       # one month of data: Monthly needs 3
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="day"]')
    settle(page, draws)
    assert page.errors == []
