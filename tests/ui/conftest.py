"""Shared set-up for the browser checks: the real API on the real summaries (site/summaries/, kept
out of Git), one signed-in browser page, and a record of each check by the page element it covers.
scripts/check_trends.py reads that record and prints the pass or fail table."""
import json
import threading
import time
from pathlib import Path

import pytest

UI = Path(__file__).parent
SCREENS = UI / "screens"
RESULTS = SCREENS / "results.json"
USER, PASS = "viewer1", "correct-horse-battery"
_rows = []


def pytest_configure(config):
    config.addinivalue_line("markers", "el(id): the page element (data-el) this check covers")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    if "tests/ui/" not in item.nodeid.replace("\\", "/"):
        return
    m = item.get_closest_marker("el")
    el = m.args[0] if m else item.name
    if rep.when == "call" or (rep.when == "setup" and rep.outcome != "passed"):
        why = ""
        if rep.outcome != "passed":
            lr = rep.longrepr
            why = str(lr.reprcrash.message if hasattr(lr, "reprcrash") else lr[2] if isinstance(lr, tuple) else lr)[:200]
        _rows.append({"el": el, "check": item.name, "outcome": rep.outcome, "why": why})


def pytest_sessionfinish(session):
    if _rows:
        SCREENS.mkdir(exist_ok=True)
        RESULTS.write_text(json.dumps(_rows, indent=1), encoding="utf-8")


def wait(page, js, timeout=60000):
    # The page's CSP blocks Playwright's wait_for_function (it evaluates strings), so poll.
    end = time.perf_counter() + timeout / 1000
    while time.perf_counter() < end:
        if page.evaluate(js):
            return
        page.wait_for_timeout(50)
    raise AssertionError("timed out: " + js)


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    from tests.api import refcheck as rc
    if not rc.SUMMARIES.joinpath("sales.json").exists():
        pytest.skip("needs site/summaries/ (kept out of Git)")
    from cryptography.fernet import Fernet
    from werkzeug.serving import make_server
    from api import build_db
    from api import db as dbmod
    from api.app import create_app
    from api.auth import store
    from api.config import Config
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


@pytest.fixture(scope="session")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def open_trends(browser, site, width=1280, height=1000, **ctx):
    """A new signed-in page on Trends, drawn. Errors in the page are kept on page.errors."""
    context = browser.new_context(viewport={"width": width, "height": height}, **ctx)
    pg = context.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and "401" not in m.text else None)
    pg.goto(site["url"])
    wait(pg, "() => { const l = document.getElementById('login'); return l && !l.hidden; }")
    pg.fill("#login-user", USER)
    pg.fill("#login-pass", PASS)
    pg.click("#login-form button[type=submit]")
    wait(pg, "() => document.querySelectorAll('#cards .card').length > 0")
    sd = pg.evaluate("() => window.HUFT_STATE.salesDates")
    from datetime import date, timedelta
    week = max(sd[0], (date.fromisoformat(sd[-1]) - timedelta(days=6)).isoformat())
    assert pg.evaluate("() => [window.HUFT_STATE.picked.from, window.HUFT_STATE.picked.to]") == [week, sd[-1]]  # Home opens on the latest week
    if width <= 760:                    # on phones the sidebar opens from the menu button
        pg.click(".side-menu")
        pg.wait_for_timeout(500)        # it slides in
    pg.click('nav a[data-page="trends"]')
    settle(pg, 0)
    # The Trends checks read 14 days of charts: pick them in the shared date picker.
    d = pg.evaluate("() => window.HUFT_TRENDS.draws")
    pg.click("#page-trends #date-range .cal-btn")
    pg.click('#page-trends #date-range .cal-preset[data-id="14d"]')
    settle(pg, d)
    return pg


DRAWN = ("() => { const T = window.HUFT_TRENDS; if (!T) return false;"
         " return !document.querySelector('#page-trends [data-el$=\"-skeleton\"]') && !document.querySelector('#page-trends .w-stale'); }")


def settle(page, draws):
    """A draw past `draws` has finished, no section is loading, and the paint has stopped changing."""
    wait(page, f"() => window.HUFT_TRENDS && window.HUFT_TRENDS.draws > {draws}")
    wait(page, DRAWN)
    last = -1
    for _ in range(40):
        p = page.evaluate("() => window.HUFT_TRENDS.paints")
        if p == last:
            break
        last = p
        page.wait_for_timeout(120)
    page.wait_for_timeout(350)          # line draw-in animation


def draws(page):
    return page.evaluate("() => window.HUFT_TRENDS.draws")


def shot(page, el, name=None, width=None):
    """Screenshot one element by data-el into tests/ui/screens/."""
    SCREENS.mkdir(exist_ok=True)
    loc = page.locator(f'[data-el="{el}"]').first
    loc.scroll_into_view_if_needed()
    loc.screenshot(path=str(SCREENS / f"{name or el}{'-' + str(width) if width else ''}.png"), animations="disabled")


@pytest.fixture(scope="module")
def page(site, browser):
    pg = open_trends(browser, site)
    yield pg
    pg.context.close()


# ---------- faking one widget's answer when the page sends a batch ----------
# The page sends the calls of a click together to /api/v1/batch (site/api.js), and alone only on a
# retry. These helpers fail or slow one widget inside the batch, and the same widget sent alone.
def _matches(path, pattern):
    """path as the page sends it in a batch (/trends/...), pattern as for pg.route (**/api/v1/...)."""
    import fnmatch
    return fnmatch.fnmatch("http://x/api/v1" + path, pattern)


def fail_calls(pg, pattern, status=500):
    """Every call whose path matches pattern (like '**/trends/supply/**') answers with an error."""
    import json as _json

    def batch(route):
        resp = route.fetch()
        data = resp.json()
        calls = _json.loads(route.request.post_data)["calls"]
        for i, c in enumerate(calls):
            if _matches(c["path"], pattern):
                data["data"]["results"][i] = {"ok": False, "status": status,
                                              "error": {"code": "INTERNAL", "message": "Made to fail by the test."}}
        route.fulfill(response=resp, body=_json.dumps(data))
    pg.route("**/api/v1/batch", batch)
    pg.route(pattern, lambda r: r.fulfill(status=status, body="{}"))
    return lambda: (pg.unroute("**/api/v1/batch"), pg.unroute(pattern))


def slow_calls(pg, pattern, ms):
    """A batch holding a call that matches pattern (or the call alone) answers ms later."""
    import json as _json

    def batch(route):
        calls = _json.loads(route.request.post_data or "{}").get("calls", [])
        if any(_matches(c["path"], pattern) for c in calls):
            pg.wait_for_timeout(ms)
        route.continue_()

    def alone(route):
        pg.wait_for_timeout(ms)
        route.continue_()
    pg.route("**/api/v1/batch", batch)
    pg.route(pattern, alone)

