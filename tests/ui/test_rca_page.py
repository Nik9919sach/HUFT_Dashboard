"""The RCA page in a real browser, on a small made-up database with one planted problem."""
import threading
import time

import pytest

from tests.api import rca_db
from tests.ui.conftest import SCREENS, wait

PASS = "correct-horse-battery"


@pytest.fixture(scope="module")
def rca_site(tmp_path_factory):
    from cryptography.fernet import Fernet
    from werkzeug.serving import make_server
    from api import db as dbmod
    from api.app import create_app
    from api.auth import store
    from api.config import Config
    from tests.api.refcheck import ROOT
    d = tmp_path_factory.mktemp("rca")
    sales = []
    for city in ("Delhi", "Pune"):
        for product in ("0", "1"):
            sales += rca_db.weekly("Blinkit", city, product, [70e3] * 4 + [21e3 if city == "Pune" else 70e3])
    rca_db.make(d / "huft.db", sales + rca_db.weekly("Zepto", "Delhi", "2", [35e3] * 5)).close()
    conn = dbmod.open_data_rw(str(d / "huft.db"))
    conn.executemany("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                     [("data_version", "71"), ("min_date", rca_db.day(0)), ("max_date", rca_db.day(34))])
    conn.close()
    cfg = Config(data_db=str(d / "huft.db"), auth_db=str(d / "auth.db"), secret_key=Fernet.generate_key(),
                 secure_cookie=False, rate_per_min=100000, site_dir=str(ROOT / "site"))
    conn = dbmod.open_auth(cfg.auth_db)
    store.create_user(conn, "nina", PASS, pages=["home", "trends", "rca"], now=cfg.clock())
    store.create_user(conn, "asha", PASS, role="admin", now=cfg.clock())
    store.create_user(conn, "omar", PASS, pages=["home", "trends"], now=cfg.clock())
    conn.close()
    server = make_server("127.0.0.1", 0, create_app(cfg), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{server.server_port}/", "db": cfg.data_db, "rca": cfg.rca_db}
    server.shutdown()


def signed_in(browser, site, who="nina", width=1280, address=""):
    pg = browser.new_context(viewport={"width": width, "height": 900}).new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(site["url"] + address)
    wait(pg, "() => { const l = document.getElementById('login'); return l && !l.hidden; }")
    pg.fill("#login-user", who)
    pg.fill("#login-pass", PASS)
    pg.click("#login-form button[type=submit]")
    wait(pg, "() => document.getElementById('login').hidden")
    return pg


def investigate(pg):
    wait(pg, "() => document.querySelectorAll('#cards .card').length > 0")
    pg.click("#page-home #date-range .cal-btn")
    pg.click('#page-home #date-range .cal-preset[data-id="7d"]')
    pg.click("#rca-start")
    wait(pg, "() => document.querySelector('[data-el=\"rca-where\"]')")


@pytest.fixture(scope="module")
def case(browser, rca_site):
    pg = signed_in(browser, rca_site)
    investigate(pg)
    yield pg
    pg.context.close()


def test_the_button_on_home_opens_a_case(case):
    assert case.evaluate("() => location.hash").startswith("#rca/")
    assert "31.1% under expected" in case.inner_text('[data-el="rca-headline"]')
    assert case.get_attribute('#side-nav a[data-page="rca"]', "aria-current") == "page"
    assert case.errors == []


def test_the_problem_city_is_marked_and_opens_to_its_variants(case):
    case.click('[data-el="rca-where"] [data-by="city"]')
    first = case.locator('[data-el="rca-where"] tbody tr').first
    assert "Pune" in first.inner_text() and "Stands out" in first.inner_text()
    first.locator("button").click()
    wait(case, "() => document.querySelector('[data-el=\"rca-where\"] .rca-crumb')")
    assert "Inside Pune" in case.inner_text('[data-el="rca-where"]')
    assert case.locator('[data-el="rca-where"] tbody tr').count() == 2


def test_discount_effect_is_never_shown_in_inr(case):
    row = case.locator('[data-el="rca-tree"] tbody tr', has_text="Discount").inner_text()
    assert "₹" not in row and "%" in row


def test_each_problem_shows_its_likely_reason_and_what_to_do(case):
    card = case.locator('[data-el="rca-why"]')
    first = card.locator("details").first
    assert "Pune" in first.locator("summary").inner_text()
    assert "Do now" in first.inner_text() and "Needs your input" in first.inner_text()


def test_the_checks_open_with_their_numbers(case):
    first = case.locator('[data-el="rca-why"] details').first
    assert first.evaluate("d => d.open")
    text = first.inner_text()
    assert "Ruled out" in text and "Cannot check" in text and "No confirmed warehouse for this city." in text
    second = case.locator('[data-el="rca-why"] details').nth(1)
    assert not second.evaluate("d => d.open")
    second.locator("summary").first.click()
    assert second.evaluate("d => d.open")


def test_the_excel_button_downloads_the_case(case):
    with case.expect_download() as got:
        case.click('[data-el="rca-excel"]')
    assert got.value.suggested_filename.startswith("HUFT RCA case ") and got.value.suggested_filename.endswith(".xlsx")


def test_the_address_opens_the_same_case_again(case):
    before = case.inner_text('[data-el="rca-head"]')
    case.reload()
    wait(case, "() => document.querySelector('[data-el=\"rca-where\"]')")
    assert case.inner_text('[data-el="rca-head"]') == before


def test_a_case_on_test_data_is_labelled(browser, rca_site, case):
    from api import db as dbmod
    assert case.locator('[data-el="rca-test-data"]').count() == 0
    conn = dbmod.open_data_rw(rca_site["db"])
    conn.execute("INSERT INTO meta(key,value) VALUES('test_data','Test data with planted stories')")
    conn.close()
    try:
        pg = signed_in(browser, rca_site)
        investigate(pg)
        assert pg.inner_text('[data-el="rca-test-data"]') == "Test data with planted stories"
        pg.context.close()
    finally:
        conn = dbmod.open_data_rw(rca_site["db"])
        conn.execute("DELETE FROM meta WHERE key='test_data'")
        conn.close()


def test_the_list_has_the_case(case):
    case.click('[data-el="rca-head"] a')
    wait(case, "() => document.querySelector('[data-el=\"rca-list\"] table')")
    assert "All platforms" in case.inner_text('[data-el="rca-list"]')
    case.click('[data-el="rca-list"] tbody a')
    wait(case, "() => document.querySelector('[data-el=\"rca-where\"]')")


# ---------------------------------------------------------------- following a case up
FOLLOW = '[data-el="rca-follow"]'


def says(pg, text):
    end = time.monotonic() + 30
    while text not in pg.inner_text(FOLLOW):
        assert time.monotonic() < end, pg.inner_text(FOLLOW)
        pg.wait_for_timeout(50)


def test_a_case_goes_from_open_to_closed_on_the_page(browser, rca_site):
    pg = signed_in(browser, rca_site)
    investigate(pg)
    card = pg.locator(FOLLOW)
    wait(pg, "() => !document.getElementById('rca-badge').hidden")
    before = int(pg.inner_text("#rca-badge-n"))
    assert before >= 1 and card.locator('[data-status="open"]').get_attribute("aria-pressed") == "true"
    card.locator('[data-status="closed"]').click()                  # not without a real cause
    says(pg, "Save the real cause first")
    pg.fill("#rca-note", "Half typed note")
    pg.fill("#rca-cause", "Late dispatch from Pune")
    card.locator("button", has_text="Save real cause").click()
    says(pg, "Pick if the likely reason was right")
    pg.check('input[name="rca-verdict"][value="useful"]')
    card.locator("button", has_text="Save real cause").click()
    says(pg, "Late dispatch from Pune")
    assert pg.input_value("#rca-note") == "Half typed note" and pg.input_value("#rca-cause") == ""
    card.locator('[data-status="closed"]').click()
    wait(pg, "() => document.querySelector('[data-el=\"rca-follow\"] [data-status=\"closed\"]').getAttribute('aria-pressed') === 'true'")
    wait(pg, f"() => (document.getElementById('rca-badge').hidden ? 0 : +document.getElementById('rca-badge-n').textContent) === {before - 1}")
    assert pg.inner_text('[data-el="rca-status"]') == "Closed"
    pg.click('[data-el="rca-head"] a')
    wait(pg, "() => document.querySelector('[data-el=\"rca-list\"] table')")
    pg.click('[data-el="rca-list"] [data-show="closed"]')
    assert pg.locator('[data-el="rca-list"] tbody tr').count() == 1 and "Closed" in pg.inner_text('[data-el="rca-list"] tbody')
    assert pg.errors == []
    pg.context.close()


def test_an_action_gets_an_owner_a_due_date_and_a_recheck(browser, rca_site):
    pg = signed_in(browser, rca_site)
    investigate(pg)
    card = pg.locator(FOLLOW)
    assert pg.input_value("#rca-action") == ""                      # no likely reason here, so nothing to suggest
    pg.fill("#rca-action", "Chase the open POs")
    pg.fill("#rca-owner", "Asha")
    card.locator("button", has_text="Add action").click()
    says(pg, "Pick a due date")
    pg.fill("#rca-due", rca_db.day(34))
    card.locator("button", has_text="Add action").click()
    says(pg, "Chase the open POs")
    row = card.locator('[data-el="rca-actions"] tbody tr')
    assert "Asha" in row.inner_text() and "8 Nov 2026" in row.inner_text()
    row.locator("button", has_text="Recheck").click()
    says(pg, "Recheck needs a full week of sales after the due date")
    row.locator('input[type="checkbox"]').check()
    wait(pg, "() => document.querySelector('[data-el=\"rca-actions\"] input[type=checkbox]').checked && !document.querySelector('[data-el=\"rca-actions\"] input[type=checkbox]').disabled")
    pg.reload()
    wait(pg, "() => document.querySelector('[data-el=\"rca-actions\"] input[type=checkbox]')")
    assert pg.locator('[data-el="rca-actions"] input[type="checkbox"]').is_checked()
    pg.set_viewport_size({"width": 320, "height": 900})
    pg.wait_for_timeout(300)
    assert pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 1
    assert pg.errors == []
    pg.context.close()


def test_investigate_on_trends_opens_a_case_for_the_same_dates(browser, rca_site):
    pg = signed_in(browser, rca_site)
    wait(pg, "() => document.querySelectorAll('#cards .card').length > 0")
    pg.click('#side-nav a[data-page="trends"]')
    wait(pg, "() => document.querySelector('#page-trends #date-range .cal-btn')")
    pg.click("#page-trends #date-range .cal-btn")
    pg.click('#page-trends #date-range .cal-preset[data-id="7d"]')
    button = pg.locator("#rca-start-trends")
    assert button.is_visible() and button.evaluate("b => !!b.closest('#tr-tree-band')")
    button.click()
    wait(pg, "() => document.querySelector('[data-el=\"rca-headline\"]')")
    assert "31.1% under expected" in pg.inner_text('[data-el="rca-headline"]') and "2 Nov to 8 Nov 2026" in pg.inner_text('[data-el="rca-head"]')
    pg.context.close()


def test_too_many_days_on_trends_says_so_next_to_the_button(browser, rca_site):
    pg = signed_in(browser, rca_site)
    wait(pg, "() => document.querySelectorAll('#cards .card').length > 0")
    pg.click('#side-nav a[data-page="trends"]')
    wait(pg, "() => document.querySelector('#page-trends #date-range .cal-btn')")
    pg.click("#page-trends #date-range .cal-btn")
    pg.click('#page-trends #date-range .cal-preset[data-id="all"]')
    pg.click("#rca-start-trends")
    wait(pg, "() => document.getElementById('rca-start-trends-msg').textContent.includes('14 days or fewer')")
    assert pg.evaluate("() => location.hash") == "#trends"
    pg.context.close()


def test_a_slow_case_is_waited_for(browser, rca_site):
    """A case on 90 days can take over 10 seconds, the usual limit of the page."""
    pg = signed_in(browser, rca_site)
    pg.route("**/api/v1/rca/cases", lambda r: (time.sleep(11), r.continue_()) if r.request.method == "POST" else r.continue_())
    investigate(pg)
    assert pg.evaluate("() => location.hash").startswith("#rca/")
    pg.context.close()


def test_no_access_hides_the_link_and_the_button(browser, rca_site):
    pg = signed_in(browser, rca_site, "omar", address="#rca")
    wait(pg, "() => document.querySelector('[data-el=\"rca-list\"]')")
    assert "Ask an admin" in pg.inner_text("#rca-root")
    assert not pg.is_visible('#side-nav a[data-page="rca"]')
    assert pg.evaluate("() => document.getElementById('rca-start').hidden && document.getElementById('rca-start-trends').hidden")
    pg.context.close()


def test_an_admin_marks_an_event_and_switches_alerts_on(browser, rca_site):
    pg = signed_in(browser, rca_site, "asha", address="#rca")
    wait(pg, "() => document.querySelector('[data-el=\"rca-alerts\"]')")
    card = pg.locator('[data-el="rca-alerts"]')
    assert "Automatic alerts are off" in card.inner_text()
    card.locator("summary").click()        # the settings are folded into one line (layout A)
    pg.fill("#rca-ev-name", "Diwali")
    pg.fill("#rca-ev-from", "2026-11-08")
    pg.fill("#rca-ev-to", "2026-11-06")
    card.locator("button", has_text="Add event").click()
    wait(pg, "() => !document.querySelector('[data-el=\"rca-alerts-msg\"]').hidden")
    assert "on or after the first" in card.inner_text()
    pg.fill("#rca-ev-to", "2026-11-10")
    card.locator("button", has_text="Add event").click()
    wait(pg, "() => document.querySelector('[data-el=\"rca-alerts\"] table')")
    assert "Diwali" in card.inner_text() and "8 to 10 Nov 2026" in card.inner_text()
    card.locator('[data-el="rca-alerts-switch"]').click()
    wait(pg, "() => document.querySelector('[data-el=\"rca-alerts\"]').innerText.includes('Automatic alerts are on')")
    pg.set_viewport_size({"width": 320, "height": 900})
    pg.wait_for_timeout(300)
    assert pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 1
    pg.set_viewport_size({"width": 1280, "height": 900})
    card.locator("button", has_text="Remove").click()
    card.locator("button", has_text="Yes, remove").click()      # removing asks once more (client review L8)
    wait(pg, "() => !document.querySelector('[data-el=\"rca-alerts\"] table')")
    assert pg.errors == []
    pg.context.close()


def test_an_automatic_case_says_what_started_it(browser, rca_site):
    from api.rca import detect, store
    conn = store.open_rca(rca_site["rca"])
    store.set_alerts(conn, True)
    store.add_event(conn, rca_db.day(30), rca_db.day(30), "Flash sale", "asha", 1.0)
    conn.close()
    assert detect.check(rca_site["db"], rca_site["rca"], 1_800_000_000.0) == "alert"
    pg = signed_in(browser, rca_site, address="#rca")
    wait(pg, "() => document.querySelector('[data-el=\"rca-list\"] table')")
    row = pg.locator('[data-el="rca-list"] tbody tr').first
    assert "Weekly check" in row.inner_text() and "Marked event" in row.inner_text()
    alerts = pg.locator('[data-el="rca-alerts"]')
    assert "Last week checked" in alerts.inner_text() and alerts.locator("button").count() == 0
    row.locator("a").click()
    wait(pg, "() => document.querySelector('[data-el=\"rca-alert\"]')")
    text = pg.inner_text('[data-el="rca-alert"]')
    assert "Blinkit net sales" in text and "Flash sale" in text and "normal range" in text
    assert pg.errors == []
    pg.context.close()


@pytest.mark.parametrize("width", [320, 768, 1280])
def test_the_page_fits_the_window(browser, rca_site, case, width):
    case.set_viewport_size({"width": width, "height": 900})
    case.wait_for_timeout(400)
    over = case.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    SCREENS.mkdir(exist_ok=True)
    case.screenshot(path=str(SCREENS / f"rca-{width}.png"), full_page=True)
    assert over <= 1


def test_axe_finds_no_serious_problems(case):
    from pathlib import Path
    case.set_viewport_size({"width": 1280, "height": 900})
    axe = next((Path(__file__).parent / "vendor").glob("axe*.js")).read_text(encoding="utf-8")
    case.evaluate(axe)
    bad = case.evaluate("async () => (await axe.run('#page-rca')).violations.filter(v => ['serious','critical'].includes(v.impact))"
                        ".map(v => [v.id, v.nodes.length, v.nodes[0].html.slice(0, 120)])")
    assert bad == []


def test_the_sign_in_screen_shows_one_form(browser, rca_site):
    pg = browser.new_page()
    pg.goto(rca_site["url"])
    pg.wait_for_selector("#login-form", state="visible")
    assert not pg.is_visible("#password-form")
    pg.close()


# ---------------------------------------------------------------- client review fixes (30 Dec 2026)
def test_the_case_names_its_baseline_and_its_measures(case):
    assert "earlier periods with the same weekdays" in case.inner_text('[data-el="rca-baseline"]')
    head = case.inner_text('[data-el="rca-head"]')
    assert "Gap vs expected" in head and "vs expected" in head
    tree = case.inner_text('[data-el="rca-tree"]')
    assert "Cities with sales" in tree and "Units per city" in tree and "Order" not in tree


def test_biggest_contributors_add_up_to_the_gap(case):
    top = case.inner_text('[data-el="rca-top"]')
    assert "Pune" in top and "Everything else" in top


def test_the_list_says_what_was_found_and_shows_cards_on_a_phone(browser, rca_site, case):
    pg = signed_in(browser, rca_site, address="#rca", width=390)
    wait(pg, "() => document.querySelector('[data-el=\"rca-list\"] table')")
    row = pg.locator('[data-el="rca-list"] tbody tr').first
    assert "Pune" in row.locator('td[data-label="What we found"]').inner_text()
    assert row.evaluate("tr => getComputedStyle(tr).display") == "block"
    assert pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 1
    pg.context.close()


# ---------------------------------------------------------------- layout A (30 Dec 2026)
def test_every_case_reads_in_one_order_under_a_step_bar(case):
    order = case.evaluate("() => [...document.querySelectorAll('#rca-root > *')].map(e => e.dataset.el || e.className)")
    assert order == ["rca-head", "rca-help", "rca-stepbar", "rca-tree", "rca-place", "rca-why", "rca-follow", "rca-how", "rca-glossary"]
    assert case.evaluate("() => getComputedStyle(document.querySelector('.rca-stepbar')).position") == "sticky"
    parts = case.evaluate("() => [...document.querySelectorAll('[data-el=\"rca-place\"] .rca-part')].map(e => e.dataset.el)")
    assert parts == ["rca-top", "rca-short", "rca-where", "rca-movers"]


def test_the_summary_has_a_day_chart_and_what_moved_a_bridge(case):
    assert case.locator('[data-el="rca-days"] svg text').count() == 14
    bridge = case.inner_text('[data-el="rca-bridge"]')
    assert "Selling price" in bridge and "₹" in bridge


def test_tree_rows_open_and_close(case):
    rows = case.locator('[data-el="rca-tree"] tbody tr')
    case.locator('[data-el="rca-tree"] .rca-fold-btn').first.click()
    assert rows.nth(0).is_visible() and not rows.nth(1).is_visible()
    case.locator('[data-el="rca-tree"] button', has_text="Open all").click()
    assert rows.nth(1).is_visible()


def test_the_list_has_a_monitor_line_tiles_and_a_new_case_button(browser, rca_site, case):
    pg = signed_in(browser, rca_site, address="#rca")
    wait(pg, "() => document.querySelector('[data-el=\"rca-tiles\"]')")
    assert "Automatic alerts" in pg.inner_text('[data-el="rca-monitor"]')
    assert pg.get_attribute('[data-el="rca-new"]', "href") == "#home"
    assert "Open cases" in pg.inner_text('[data-el="rca-tiles"]')
    assert not pg.evaluate("() => document.querySelector('[data-el=\"rca-alerts\"]').open")
    pg.context.close()


# ---------------------------------------------------------------- the rest of the review (30 Dec 2026)
def test_an_i_button_opens_the_glossary_at_its_word(case):
    case.locator('[data-el="rca-head"] .rca-info').first.click()
    assert case.evaluate("() => document.querySelector('[data-el=\"rca-glossary\"]').open")
    assert case.locator("#rca-g-expected.rca-g-on").count() == 1


def test_every_level_puts_the_biggest_fall_first_and_can_reverse(case):
    case.click('[data-el="rca-where"] [data-by="city"]')
    first = case.locator('[data-el="rca-where"] tbody tr').first
    assert "Pune" in first.inner_text()
    case.click('[data-el="rca-where"] button:has-text("Reverse order")')
    assert "Pune" not in case.locator('[data-el="rca-where"] tbody tr').first.inner_text()
    case.click('[data-el="rca-where"] button:has-text("Reverse order")')


def test_gains_and_falls_are_shown_above_the_levels(case):
    assert "Cities that fell" in case.inner_text('[data-el="rca-spread"]')
