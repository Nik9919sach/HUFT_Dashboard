"""The rebuilt Trends page, in a real browser against the real API (site/summaries/ -> huft.db).

Checks what a reader sees: every chart draws, charts are not squeezed in the Daily view, the
table view of a chart shows exactly the API's numbers in the page's formats, hover shows one
tooltip on every chart, zoom trims periods without changing any value, and nothing breaks the
page's security rules (no console errors)."""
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


DRAWN = ("() => { const cards = document.querySelectorAll('#page-trends .trend-grid:not([hidden]) [data-chart]');"
         " return Array.from(cards).every(c => c.querySelector('svg.recharts-surface, .chart-empty')); }")


def settle(page, draws):
    """New numbers in, and every visible chart drawn by React (it measures, then draws)."""
    wait(page, f"() => window.HUFT_TRENDS.draws > {draws}")
    wait(page, DRAWN)
    page.wait_for_timeout(500)          # the lines' 300 ms animation; dots show once it ends


def api_answer(site, page, call):
    """The API's own answer for the body the page last sent, signed in as the same user."""
    body = page.evaluate("() => window.HUFT_TRENDS.lastBody")
    c = site["app"].test_client()
    r = c.post("/api/v1/auth/login", json={"username": USER, "password": PASS})
    h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}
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


def test_every_chart_draws_without_errors(page):
    cards = page.eval_on_selector_all("#page-trends [data-chart]", "els => els.length")
    drawn = page.eval_on_selector_all("#page-trends [data-chart] svg.recharts-surface", "els => els.length")
    assert cards == 20 and drawn == 20
    assert page.eval_on_selector_all("#page-trends [data-chart] .w-note, #page-trends [data-chart] .chart-error", "e => e.length") == 0
    assert page.errors == []


def test_daily_charts_are_not_squeezed(page):
    assert page.evaluate("() => window.HUFT_TRENDS.state.grain") == "day"
    sizes = page.eval_on_selector_all("#page-trends [data-chart] .recharts-wrapper",
                                      "els => els.map(e => [e.clientWidth, e.clientHeight])")
    assert sizes and all(w >= 480 and h >= 220 for w, h in sizes), sizes
    # No dot on every day: with about 30 points per line, points appear on hover only.
    assert page.eval_on_selector_all('[data-chart="net_sales"] .recharts-line-dot', "e => e.length") == 0


def test_table_view_shows_the_api_numbers_together(page, site):
    d = api_answer(site, page, "sales/net_sales")
    head, rows = table_of(page, "net_sales")
    assert head == ["Period", "All picked platforms"]
    assert [r[0] for r in rows] == [p["label"] for p in d["periods"]]
    assert [r[1] for r in rows] == [fmt.money(v) for v in d["all"]]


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
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.4)
    page.wait_for_timeout(300)
    tip = page.locator('[data-chart="net_sales"] .tt').inner_text()
    assert "₹" in tip and "All picked platforms" in tip
    # The other sales charts follow the same period.
    others = page.eval_on_selector_all('#trend-top [data-chart] .tt', "e => e.length")
    assert others >= 6
    page.mouse.move(5, 5)


def test_zoom_trims_periods_and_keeps_values(page, site):
    d = api_answer(site, page, "sales/units_sold")
    keys = [p["key"] for p in d["periods"]]
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.evaluate(f"() => window.HUFT_TRENDS.zoom({keys[5]!r}, {keys[14]!r})")
    page.wait_for_timeout(300)
    head, rows = table_of(page, "units_sold")
    assert [r[0] for r in rows] == [p["label"] for p in d["periods"][5:15]]
    assert [r[1] for r in rows] == [fmt.whole(v) for v in d["all"][5:15]]
    assert page.evaluate("() => window.HUFT_TRENDS.draws") == draws     # zoom asks the server nothing
    page.click("#trend-zoom-reset")
    page.wait_for_timeout(300)
    assert len(table_of(page, "units_sold")[1]) == len(keys)


def test_weekly_and_monthly(page):
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="week"]')
    settle(page, draws)
    # Few points: each point gets a dot, a part week a hollow one. (Counted before the table
    # view, since going back to the chart replays the line's short animation.)
    dots = page.eval_on_selector_all('[data-chart="net_sales"] .recharts-line-dot', "e => e.length")
    _, rows = table_of(page, "net_sales")
    assert rows and all(r[0].startswith("Week of") for r in rows)
    assert dots == len(rows)
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="month"]')
    settle(page, draws)
    assert page.locator("#trend-top .trend-gate").is_visible()       # one month of data: Monthly needs 3
    draws = page.evaluate("() => window.HUFT_TRENDS.draws")
    page.click('#trend-grain [data-grain="day"]')
    settle(page, draws)
    assert page.errors == []
