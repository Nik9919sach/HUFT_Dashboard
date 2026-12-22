"""The Trends page in a real browser against the real API (site/summaries/ -> huft.db).

Each check names the page element it covers (docs/trends-ui-inventory.md), so the runner
(scripts/check_trends.py) can print a pass or fail table by element id. Screenshots go to
tests/ui/screens/. Numbers are checked against the API's own answer for the same body."""
import json
import re
from pathlib import Path

import pytest

from api import fmt
from tests.ui.conftest import PASS, USER, draws, fail_calls, open_trends, settle, shot, slow_calls, wait

el = pytest.mark.el
AXE = Path(__file__).parent / "vendor" / "axe-4.10.2.min.js"


def api(site, page, path, home=False, **change):
    """The API's own answer for the body the page last sent, signed in as the same user."""
    body = dict(page.evaluate("() => window.HUFT_TRENDS.lastBody"))
    body.update(change)
    c = site["app"].test_client()
    r = c.post("/api/v1/auth/login", json={"username": USER, "password": PASS})
    h = {"X-HUFT-CSRF": r.get_json()["data"]["csrf"]}
    if home:
        body.pop("grain", None)
    r = c.post("/api/v1/" + path, json=body, headers=h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def text(page, key):
    return page.locator(f'[data-el="{key}"]').first.inner_text().strip()


def table(page, card):
    """Open a chart's table view, read header and rows, and go back to the chart."""
    page.click(f'[data-el="{card}-table-toggle"]')
    rows = page.eval_on_selector_all(f'[data-el="{card}"] table.tv tr', "trs => trs.map(tr => Array.from(tr.cells).map(c => c.textContent.trim()))")
    page.click(f'[data-el="{card}-table-toggle"]')
    return rows[0], rows[1:]


def click_and_settle(page, selector):
    d = draws(page)
    page.click(selector)
    settle(page, d)


# ---------- controls ----------
@el("tr-presets")
def test_presets(page):
    labels = page.eval_on_selector_all("#tr-presets [data-preset]", "bs => bs.map(b => b.textContent.trim())")
    assert labels == ["7D", "14D", "30D", "90D", "All", "Custom"]
    assert page.get_attribute('[data-el="tr-preset-14d"]', "aria-pressed") == "true"
    assert page.locator(".recharts-brush, #trend-zoom").count() == 0
    shot(page, "tr-bar")


@el("tr-range")
def test_range_text(page):
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    t = text(page, "tr-range")
    assert re.match(r"^\d{1,2}( \w{3})?( \d{4})? to \d{1,2} \w{3} \d{4}", t), t
    assert ", against " in t or "far enough" in t or not st["compare"]


@el("tr-headlines")
def test_headlines(page):
    assert page.locator('[data-el^="tr-headline-"]').count() == 3
    assert page.locator('[data-el="tr-headlines"].insights .insight .insight-title').count() == 3
    shot(page, "tr-headlines")


# ---------- top line ----------
@el("tr-kpis")
def test_kpis_equal_home(page, site):
    d = api(site, page, "home/cards/sales", home=True)["top"]
    want = {"gmv_mrp": fmt.money, "units_sold": fmt.whole, "discount_pct": fmt.pct, "weighted_osa_pct": fmt.pct}
    for k, f in want.items():
        assert text(page, f"tr-kpi-{k}-value") == f(d[k]), k
        assert page.locator(f'[data-el="tr-kpi-{k}-spark"] path.kpi-spark-line').count() == 1, k
    assert "pts" in text(page, "tr-kpi-discount_pct") or "No change" in text(page, "tr-kpi-discount_pct")
    shot(page, "tr-kpis")


@el("tr-kpi-discount_pct")
def test_kpi_opens_its_chart(page, site):
    """A tile click opens that number's full chart under the tiles, like a tree box. A second click closes it."""
    page.click('[data-el="tr-kpi-discount_pct"]')
    page.wait_for_selector('[data-el="tr-kpi-open-discount_pct-plot"] svg')
    assert page.get_attribute('[data-el="tr-kpi-discount_pct"]', "aria-pressed") == "true"
    d = api(site, page, "trends/sales/discount_pct")
    head, rows = table(page, "tr-kpi-open-discount_pct")
    assert len(rows) == len(d["periods"])
    assert rows[0][1] == fmt.pct(d["all"][0])
    page.click('[data-el="tr-kpi-discount_pct"]')
    assert page.locator('[data-el="tr-kpi-open"]').count() == 0


@el("tr-kpi-weighted_osa_pct-spark")
def test_tile_lines_are_daily_and_name_their_best_day(page):
    click_and_settle(page, '#tr-grain [data-grain="week"]')
    n = page.evaluate("() => document.querySelectorAll('[data-el=\"tr-kpi-gmv_mrp-spark\"] text').length")
    labels = page.locator('[data-el="tr-kpi-gmv_mrp-spark"] text').all_inner_texts()
    click_and_settle(page, '#tr-grain [data-grain="day"]')
    assert n == 2 and all(re.search(r"\d+ [A-Z][a-z]{2}$", t) for t in labels), labels


# ---------- net sales tree ----------
@el("tr-tree")
def test_tree_boxes_equal_home(page, site):
    d = api(site, page, "home/cards/sales", home=True)["top"]
    assert text(page, "tr-tree-box-net-value") == fmt.money(d["net_sales"])
    assert text(page, "tr-tree-box-orders-value") == fmt.whole(d["cities_where_sold"])
    assert text(page, "tr-tree-box-aov-value") == fmt.money(d["aov"])
    assert text(page, "tr-tree-box-asp-value") == fmt.money(d["asp"])
    assert text(page, "tr-tree-box-atq-value") == fmt.one(d["atq"])
    for k in ("orders", "aov", "atq"):
        assert "Estimate" in text(page, f"tr-tree-box-{k}"), k
    assert page.locator('[data-el^="tr-tree-link-"]').count() == 4
    assert page.locator('[data-el^="tr-tree-link-"].hot, [data-el^="tr-tree-link-"] .hot').count() >= 1
    shot(page, "tr-tree")


@el("tr-tree-open")
def test_net_chart_open_by_default_and_equals_api(page, site):
    assert page.get_attribute('[data-el="tr-tree-box-net"]', "aria-pressed") == "true"
    assert page.locator('[data-el="tr-open-net-plot"] svg.recharts-surface').count() == 1
    d = api(site, page, "trends/sales/net_sales")
    head, rows = table(page, "tr-open-net")
    assert head[0] in ("Day", "Week", "Month") and "₹" in head[1]
    assert [r[0].replace(" (part)", "") for r in rows] == [p["label"] for p in d["periods"]]
    assert [r[1] for r in rows] == [fmt.money(v) for v in d["all"]]
    shot(page, "tr-tree-open")


@el("tr-tree-box-orders")
def test_box_click_opens_its_chart_and_closes(page):
    page.click('[data-el="tr-tree-box-orders"]')
    wait(page, "() => !!document.querySelector('[data-el=\"tr-open-orders\"] svg.recharts-surface')")
    assert "Estimate" in text(page, "tr-open-orders-title")
    assert "average day" in text(page, "tr-tree-open-summary")
    page.click('[data-el="tr-tree-box-orders"]')
    page.wait_for_timeout(200)
    assert page.locator('[data-el="tr-tree-open"]').count() == 0
    page.click('[data-el="tr-tree-box-asp"]')
    page.wait_for_timeout(200)
    page.click('[data-el="tr-tree-open-close"]')
    page.wait_for_timeout(200)
    assert page.locator('[data-el="tr-tree-open"]').count() == 0
    page.click('[data-el="tr-tree-box-net"]')
    wait(page, "() => !!document.querySelector('[data-el=\"tr-open-net\"] svg.recharts-surface')")


# ---------- platform mix, discount, supply ----------
@el("tr-mix")
def test_mix(page, site):
    assert page.locator('[data-el="tr-mix-plot"] .recharts-area-area').count() >= 2
    d = api(site, page, "trends/sales/platform_mix")
    head, rows = table(page, "tr-mix")
    assert len(rows) == len(d["periods"])
    shot(page, "tr-mix")


@el("tr-discount")
def test_discount_equals_api(page, site):
    d = api(site, page, "trends/sales/discount_pct")
    head, rows = table(page, "tr-discount")
    assert head[1].startswith("All picked platforms")
    for i, r in enumerate(rows):
        assert r[1] == fmt.pct(d["all"][i])
    shot(page, "tr-discount")


@el("tr-discount-legend")
def test_legend_toggle(page):
    before = page.locator('[data-el="tr-discount-plot"] .recharts-line-curve').count()
    btn = page.locator('[data-el="tr-discount-legend"] button').nth(1)
    btn.click()
    page.wait_for_timeout(200)
    assert btn.get_attribute("aria-pressed") == "false"
    assert page.locator('[data-el="tr-discount-plot"] .recharts-line-curve').count() == before - 1
    btn.click()


@el("tr-mix-copy")
def test_copy_data(site, browser):
    pg = open_trends(browser, site, permissions=["clipboard-read", "clipboard-write"])
    pg.click('[data-el="tr-mix-copy"]')
    pg.wait_for_timeout(200)
    clip = pg.evaluate("() => navigator.clipboard.readText()")
    assert "\t" in clip.splitlines()[0] and len(clip.splitlines()) >= 2
    pg.context.close()


@el("tr-supply")
def test_supply_and_switch(page, site):
    assert page.locator('[data-el="tr-supply-plot"] svg.recharts-surface').count() == 1
    assert page.locator('[data-el="tr-supply-fill-plot"] .recharts-reference-line').count() == 1
    sw = page.locator('[data-el="tr-supply-switch"] button', has_text="Zepto")
    sw.click()
    page.wait_for_timeout(300)
    assert "Instamart" not in text(page, "tr-supply-sub")
    page.locator('[data-el="tr-supply-switch"] button', has_text="Both").click()
    shot(page, "tr-supply")


# ---------- availability ----------
@el("tr-avail")
def test_heatmap(page, site):
    d = api(site, page, "trends/availability/weighted_osa_pct")
    plats = [p for p in ["Blinkit", "Zepto", "Instamart"] if p in d["by_platform"]]
    assert page.locator('[data-el="tr-avail-cell"]').count() == len(plats) * len(d["periods"])
    low = sum(1 for p in plats for v in d["by_platform"][p] if v is not None and v < 80)
    assert page.locator('[data-el="tr-avail-cell"][data-low="1"]').count() == low
    assert page.locator('[data-el="tr-avail-sr-table"] tr').count() == len(plats) + 1
    page.locator('[data-el="tr-avail-switch"] button', has_text="OOS").click()
    page.wait_for_timeout(300)
    assert "Out-of-stock" in text(page, "tr-avail-sub")
    page.locator('[data-el="tr-avail-switch"] button', has_text="OSA").click()
    shot(page, "tr-avail")


# ---------- cities that moved ----------
@el("tr-movers")
def test_movers_and_click(page, site):
    rows = page.locator('[data-el="tr-movers-row"]')
    assert 1 <= rows.count() <= 16
    head, trs = table(page, "tr-movers")                               # one list, biggest rise to biggest fall
    change = [float(re.sub(r"[^0-9.-]", "", r[3].replace("−", "-")) or 0) for r in trs]
    assert change == sorted(change, reverse=True), change
    city = rows.first.get_attribute("data-city")
    shot(page, "tr-movers")
    d = draws(page)
    rows.first.click()
    settle(page, d)
    assert page.evaluate("() => window.HUFT_FILTERS().cities") == [city]
    d = draws(page)
    page.evaluate("(c) => window.HUFT_SET_CITY(c)", city)       # the same city again: back to all cities
    settle(page, d)


# ---------- shared hover ----------
@el("tr-open-net-plot")
def test_hover_shows_one_marker_on_every_time_chart(page):
    page.locator('[data-el="tr-open-net-plot"]').scroll_into_view_if_needed()
    box = page.locator('[data-el="tr-open-net-plot"] .recharts-wrapper').bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.5)
    page.wait_for_timeout(300)
    assert "₹" in page.locator('[data-el="tr-open-net"] .tt').first.inner_text()
    assert page.locator("#page-trends .recharts-tooltip-cursor").count() >= 4
    page.mouse.move(5, 5)


# ---------- grain, compare, presets, custom ----------
@el("tr-grain")
def test_weekly_and_monthly(page):
    click_and_settle(page, '#tr-grain [data-grain="week"]')
    _, rows = table(page, "tr-open-net")
    assert rows and all(r[0].startswith("Week of") for r in rows)
    # Monthly works on any range now, 14D included: no message, one row per month.
    click_and_settle(page, '#tr-grain [data-grain="month"]')
    assert "Monthly needs" not in text(page, "tr-mix")
    _, rows = table(page, "tr-open-net")
    assert rows and all(re.match(r"[A-Z][a-z]{2} [0-9]{4}", r[0]) for r in rows), rows
    click_and_settle(page, '#tr-grain [data-grain="day"]')
    assert page.errors == []


@el("tr-preset-all")
def test_all_dates_monthly_equals_home(site, page):
    """All dates by month: one row per month, part months name their days, the months add up to Home."""
    sd = page.evaluate("() => window.HUFT_STATE.salesDates")
    click_and_settle(page, '[data-el="tr-preset-all"]')
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    assert (st["from"], st["to"]) == (sd[0], sd[-1])
    click_and_settle(page, '#tr-grain [data-grain="month"]')
    got = api(site, page, "trends/sales/net_sales")
    assert not got["gated"] and len(got["periods"]) == len({d[:7] for d in sd})
    home = api(site, page, "home/cards/sales", home=True)["top"]
    assert abs(sum(v for v in got["all"] if v) - home["net_sales"]) < 1
    _, rows = table(page, "tr-open-net")
    for p, r in zip(got["periods"], rows):
        assert r[0].startswith(p["label"]) and (", " in r[0]) == p["part"], (p, r[0])
    click_and_settle(page, '#tr-grain [data-grain="day"]')
    click_and_settle(page, '[data-el="tr-preset-90d"]')
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    assert st["to"] == sd[-1] and st["preset"] == "90d"
    click_and_settle(page, '[data-el="tr-preset-14d"]')
    assert page.errors == []


@el("tr-compare")
def test_compare_off(page):
    click_and_settle(page, '#tr-compare [data-compare="off"]')
    assert "Turn Compare on" in text(page, "tr-movers")
    assert page.locator('[data-el="tr-headline-note"]').count() == 1      # one quiet line, not a card
    assert page.locator('[data-el^="tr-headline-"].insight').count() == 0
    assert "vs previous" not in text(page, "tr-kpis")
    assert ", against" not in text(page, "tr-range")
    click_and_settle(page, '#tr-compare [data-compare="on"]')


@el("tr-custom")
def test_custom_dates(page):
    sd = page.evaluate("() => window.HUFT_STATE.salesDates")
    click_and_settle(page, '[data-el="tr-preset-custom"]')
    d = draws(page)
    page.fill("#tr-from", sd[-3])
    page.dispatch_event("#tr-from", "change")
    settle(page, d)
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    assert st["from"] == sd[-3] and st["preset"] == "custom"
    click_and_settle(page, '[data-el="tr-preset-14d"]')


@el("tr-preset-30d")
def test_filter_change_under_200ms_on_30_days(page):
    click_and_settle(page, '[data-el="tr-preset-30d"]')
    times = []
    for _ in range(3):
        click_and_settle(page, '[data-el="tr-preset-14d"]')
        click_and_settle(page, '[data-el="tr-preset-30d"]')
        times.append(page.evaluate("() => window.HUFT_TRENDS.lastDrawMs"))
    print("30-day redraw ms:", times)
    (Path(__file__).parent / "screens").mkdir(exist_ok=True)
    (Path(__file__).parent / "screens" / "timings.json").write_text(json.dumps({"redraw_30d_ms": times}))
    assert min(times) < 200, times
    click_and_settle(page, '[data-el="tr-preset-14d"]')


# ---------- states ----------
@el("tr-supply-error")
def test_error_then_retry(site, browser):
    pg = open_trends(browser, site)
    undo = fail_calls(pg, "**/api/v1/trends/supply/**")
    d = draws(pg)
    pg.click('[data-el="tr-preset-7d"]')
    wait(pg, f"() => window.HUFT_TRENDS.draws > {d}")
    wait(pg, "() => !!document.querySelector('[data-el=\"tr-supply-error\"]')")
    assert pg.locator('[data-el="tr-mix-plot"]').count() == 1           # one failed section leaves the rest
    undo()
    pg.locator('[data-el="tr-supply-error"] button').click()
    wait(pg, "() => !!document.querySelector('[data-el=\"tr-supply-plot\"] svg')")
    pg.context.close()


@el("tr-supply-empty")
def test_blinkit_only_shows_the_supply_note(page):
    for name in ("Zepto", "Instamart"):            # untick them on the shared filter card
        d = draws(page)
        page.click(f'#platform-chips .chip[data-v="{name}"]')
        settle(page, d)
    assert page.evaluate("() => window.HUFT_FILTERS().platforms") == ["Blinkit"]
    assert "Blinkit supply flow" in text(page, "tr-supply")
    d = draws(page)
    page.click('#platform-chips .chip[data-v="__all"]')
    settle(page, d)


@el("tr-supply-fill-plot")
def test_a_late_answer_never_mixes_old_and_new(site, browser):
    """Bug 3: one slow answer drew new values on the old periods and crashed the fill rate chart."""
    pg = open_trends(browser, site)

    slow_calls(pg, "**/api/v1/trends/supply/units_ordered", 700)
    for preset in ("30d", "7d", "14d"):
        click_and_settle(pg, f'[data-el="tr-preset-{preset}"]')
    assert pg.errors == []
    assert pg.locator('[data-el="tr-supply-fill-plot"] svg.recharts-surface').count() == 1
    pg.context.close()


@el("page-trends")
def test_no_errors(page):
    assert page.errors == []


# ---------- widths, motion, accessibility ----------
@pytest.mark.parametrize("width", [320, 768, 1280, 2560])
@el("page-trends-widths")
def test_widths(site, browser, width):
    pg = open_trends(browser, site, width=width)
    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 1, f"page is {over}px wider than the window"
    wide = pg.evaluate("""() => Array.from(document.querySelectorAll('#page-trends svg')).filter(s => {
        const b = s.getBoundingClientRect(); const box = s.closest('.tr-heat-scroll') || s.closest('.panel, .card, figure');
        return box && b.width > box.getBoundingClientRect().width + 1; }).length""")
    assert wide == 0
    if width < 760:
        assert pg.locator(".tr-eq").count() >= 2
    pg.screenshot(path=str(Path(__file__).parent / "screens" / f"trends-{width}.png"), full_page=True, animations="disabled")
    assert pg.errors == []
    pg.context.close()


@el("reduced-motion")
def test_reduced_motion(site, browser):
    pg = open_trends(browser, site, reduced_motion="reduce")
    moving = pg.evaluate("""() => Array.from(document.querySelectorAll('#page-trends .tr-section *')).filter(e => {
        const s = getComputedStyle(e); return (s.animationName !== 'none' && parseFloat(s.animationDuration) > 0.01)
          || parseFloat(s.transitionDuration) > 0.01; }).length""")
    assert moving == 0
    assert pg.evaluate("() => window.matchMedia('(prefers-reduced-motion: reduce)').matches")
    pg.context.close()


@el("axe")
def test_axe_finds_no_serious_problems(site, browser):
    pg = open_trends(browser, site, bypass_csp=True)
    pg.add_script_tag(path=str(AXE))
    res = pg.evaluate("() => axe.run(document.getElementById('page-trends'), {resultTypes: ['violations']})")
    bad = [(v["id"], v["impact"], len(v["nodes"])) for v in res["violations"] if v["impact"] in ("serious", "critical")]
    (Path(__file__).parent / "screens" / "axe.json").write_text(json.dumps(res["violations"], indent=1)[:200000])
    assert not bad, bad
    pg.context.close()


@pytest.mark.parametrize("width", [320, 1280, 2560])
@el("bench")
def test_bench_draws_every_part(site, browser, width):
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.goto(site["url"] + "trends-bench.html")
    wait(pg, "() => !!window.HUFT_BENCH")
    pg.eval_on_selector("#bench-width", f"(e) => {{ e.value = '{width}'; e.dispatchEvent(new Event('input')); }}")
    pg.wait_for_timeout(600)
    assert pg.locator(".bench-item").count() == 8
    assert pg.locator(".bench-item .recharts-surface").count() >= 5
    pg.screenshot(path=str(Path(__file__).parent / "screens" / f"bench-{width}.png"), full_page=True, animations="disabled")
    assert errors == []
    ctx.close()


# ---------- regression tests for the independent review's findings (docs/trends-review.md) ----------
@el("tr-custom")
def test_custom_dates_past_the_data_end_at_the_last_day(page):
    sd = page.evaluate("() => window.HUFT_STATE.salesDates")
    click_and_settle(page, '[data-el="tr-preset-custom"]')
    d = draws(page)
    page.evaluate("""(v) => { const a = document.getElementById('tr-from'), b = document.getElementById('tr-to');
      a.value = v[0]; b.value = v[1]; b.dispatchEvent(new Event('change', { bubbles: true })); }""", [sd[-3], "2099-01-31"])
    settle(page, d)
    st = page.evaluate("() => window.HUFT_TRENDS.state")
    assert st["to"] == sd[-1], st
    assert text(page, "tr-range").startswith("Data covers")
    d = draws(page)
    page.evaluate("""() => { const a = document.getElementById('tr-from'), b = document.getElementById('tr-to');
      a.value = '2099-01-01'; b.value = '2099-01-31'; b.dispatchEvent(new Event('change', { bubbles: true })); }""")
    page.wait_for_timeout(200)
    assert text(page, "tr-range").startswith("No data in the picked dates")
    assert page.locator("#trend-empty").is_visible()
    click_and_settle(page, '[data-el="tr-preset-14d"]')


@el("tr-headlines-error")
def test_cards_failure_shows_retry_and_keeps_the_open_chart(site, browser):
    pg = open_trends(browser, site)
    undo = fail_calls(pg, "**/api/v1/home/cards/sales")
    d = draws(pg)
    pg.click('[data-el="tr-preset-7d"]')
    wait(pg, f"() => window.HUFT_TRENDS.draws > {d}")
    wait(pg, "() => !!document.querySelector('[data-el=\"tr-headlines-error\"]')")
    assert pg.locator('[data-el="tr-headlines-error"] button').count() == 1
    assert pg.locator('[data-el="tr-open-net-plot"]').count() == 1      # its own numbers loaded fine
    undo()
    pg.locator('[data-el="tr-headlines-error"] button').click()
    wait(pg, "() => document.querySelectorAll('[data-el^=\"tr-headline-\"]').length === 3")
    pg.context.close()


@el("tr-avail-cell")
def test_heat_cells_work_from_the_keyboard(page):
    cell = page.locator('[data-el="tr-avail-cell"][tabindex="0"]')
    assert cell.count() == 1                                            # one tab stop for the grid
    cell.focus()
    assert page.locator(".tr-heat-tip").count() == 1                    # the value shows on focus
    page.keyboard.press("ArrowRight")
    assert page.evaluate("() => document.activeElement.getAttribute('data-ci')") == "1"
    page.keyboard.press("End")
    n = page.locator('[data-el="tr-avail-cell"][data-ri="0"]').count()
    assert page.evaluate("() => document.activeElement.getAttribute('data-ci')") == str(n - 1)


@el("tr-open-net-plot")
def test_every_time_chart_takes_focus_and_has_a_summary(page):
    for key in ("tr-open-net", "tr-mix", "tr-discount", "tr-supply"):
        plot = page.locator(f'[data-el="{key}-plot"]')
        label = plot.get_attribute("aria-label")
        assert " from " in label and "Highest" in label, (key, label)
        assert plot.locator('[tabindex="0"]').count() >= 1, key


@pytest.mark.parametrize("width", [320, 390])
@el("tr-bar")
def test_touch_targets_on_a_phone(site, browser, width):
    pg = open_trends(browser, site, width=width, height=900)
    small = pg.evaluate("""() => Array.from(document.querySelectorAll('#page-trends .tr-section button, [data-el="tr-bar"] button')).filter((b) => b.offsetParent)
      .filter((b) => !b.closest('.kpi-strip') && !b.classList.contains('tr-box')).map((b) => [b.textContent.trim(), b.getBoundingClientRect().height])
      .filter((x) => x[1] < 44)""")
    rows = pg.evaluate("() => Array.from(document.querySelectorAll('[data-el=\"tr-movers-row\"] .tr-mover-hit')).map((r) => r.getBoundingClientRect().height)")
    pg.context.close()
    assert not small, small
    assert all(h >= 44 for h in rows), rows


@el("tr-avail-grid")
def test_no_text_under_12px_on_trends(page):
    tiny = page.evaluate("""() => Array.from(document.querySelectorAll('#page-trends .tr-section *')).filter((n) => n.offsetParent !== null || n instanceof SVGElement)
      .filter((n) => Array.from(n.childNodes).some((c) => c.nodeType === 3 && c.textContent.trim()))
      .map((n) => [n.textContent.trim().slice(0, 30), parseFloat(getComputedStyle(n).fontSize)]).filter((x) => x[1] < 12)""")
    assert not tiny, tiny[:10]
