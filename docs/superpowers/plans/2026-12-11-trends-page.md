# Trends Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Trends placeholder with daily, weekly and monthly trends of Home's metrics, the net sales tree, discount, availability by platform and Zepto/Instamart supply, all following Home's filters.

**Architecture:** Everything is computed in the browser from the summary files Home already loads (spec approach A). A pure module (`trends-core.js`) splits dates into periods and calls the existing `HUFTMetrics` functions once per period, so every number equals Home's for the same dates. A small SVG chart module draws the lines; `trends.js` renders the page. The Flask service sends summary files gzip-compressed.

**Tech Stack:** Plain JavaScript in `site/` (no build, no libraries), browser test pages run in the browser pane, Python 3.14 + Flask for the service, unittest.

**Spec:** `docs/superpowers/specs/2026-12-11-trends-page-design.md`

## Global Constraints

- Discount is always a percentage and always from totals: `100 * (1 - net_sales / gmv)`. Never an average.
- GMV is always at MRP.
- A period's value equals what Home shows with that period as its date range and the same other filters.
- Orders (estimate) = cities where sold; AOV (estimate) = net sales per selling city; ATQ (estimate) = units per selling city. Every estimate carries Home's "estimate" tag.
- Weeks run Monday to Sunday. Months are calendar months. A cut period is marked as part.
- Monthly needs at least 3 calendar months of data, checked per chart on that chart's own dates. Message: "Monthly needs at least 3 months of data. The data covers N so far."
- Supply: Zepto and Instamart only, by PO date. Blinkit note: "Blinkit supply flow is coming in the next update" with the same body text as Home's note (`site/index.html` around line 216). Fill rate and units lost cover closed POs only.
- No chart library, nothing installed, works in the single-file copy (`scripts/build_single_file.py`).
- Do not edit `tests/golden/`. Do not write into the real `data/` folder.
- Plain words in anything a user reads. Structure first; no visual polish beyond what reads clearly.

## Review Focus

- Filters that leave nothing (no platform, a city with no sales in a period): the period shows a gap, not 0 and not a crash.
- A date range that starts mid-week or mid-month: first and last periods are marked part, never silently compared as whole.
- One platform picked: Platform mix shows that platform's share of all platforms, as Home does.
- A day with sales but no supply (or supply but no sales, e.g. 19 Aug): each chart draws only its own dates.
- Switching pages and back: Home's date range is untouched by Trends' date range, and the shared filters stay.

---

### Task 1: Platform mix as a shared function

Home computes platform mix inline in `site/app.js` render (around lines 736-748). Trends needs the same rule per period, so it moves into `metrics.js` and Home calls it.

**Files:**
- Modify: `site/metrics.js` (add and export `platformMix`)
- Modify: `site/app.js` render (use it; Home output unchanged)
- Test: `site/tests.html`

**Interfaces:**
- Produces: `HUFTMetrics.platformMix(store, filters, allPlatforms: string[]) -> { shares: {[platform]: number|null}, headline: number|null, lead: string|null, scope: "picked"|"all" }`. Several platforms picked: shares of units over the picked platforms; headline = the leading platform's share, lead = that platform, scope "picked". One platform: shares = {that platform: its units over units on `allPlatforms` with the same other filters}, headline = that value, lead = that platform, scope "all". No units: nulls.

- [ ] **Step 1: Write failing checks in `site/tests.html`** using the records the page already builds there: `platformMix` with all three platforms gives shares that sum to 100 (within 0.01) and `scope === "picked"`; with `["Zepto"]` gives `shares.Zepto === 100 * zeptoUnits / allUnits` and `scope === "all"`; a filter with no matching rows gives `headline === null`.
- [ ] **Step 2: Open `http://127.0.0.1:8050/site/tests.html` in the browser pane; the new checks fail.**
- [ ] **Step 3: Implement `platformMix` in `metrics.js`; replace the inline block in `app.js` with a call, keeping `top.platform_mix`, `p.m.platform_mix` and `mixUnit` exactly as now.**
- [ ] **Step 4: `tests.html` all pass; `nav-tests.html` unchanged result.**
- [ ] **Step 5: Commit** `git commit -m "Move platform mix into metrics.js so Trends can reuse it"`

### Task 2: Periods and series (`site/trends-core.js`)

**Files:**
- Create: `site/trends-core.js`
- Create: `site/trends-tests.html` (browser test page, same `check()` style as `settings-tests.html`, title "PASS n/m" or "FAIL n/m")

**Interfaces:**
- Consumes: `HUFTMetrics.topLine`, `supplyTopLine`, `platformMix` (Task 1).
- Produces on `window.HUFTTrends`:
  - `periods(dates: string[], grain: "day"|"week"|"month", from: string, to: string) -> Period[]` where `Period = { key, label, from, to, part }`. Only periods holding at least one of `dates` inside `[from, to]`. Period `from`/`to` are clipped to `[from, to]` and to the first/last of `dates`; `part` is true when clipping shortened it. Labels: day "1 Oct", week "Week of 28 Sep", month "Oct 2026". Dates are ISO `YYYY-MM-DD`; compute weekdays in UTC.
  - `monthsCovered(dates: string[]) -> number` (distinct calendar months).
  - `MIN_MONTHS = 3`
  - `salesSeries(store, filters, periods, allPlatforms) -> Array<{ period, top, perPlatform: {[p]: metrics}, mix }>` where `top = topLine(store, {...filters, from: period.from, to: period.to})`, `perPlatform` for each picked platform, `mix = platformMix(...)` for that period. A period with no units for the filter gets `top = null`.
  - `supplySeries(records, filters, periods, supplyPlatforms) -> Array<{ period, top, perPlatform }>` using only `filters.platforms ∩ supplyPlatforms`.

- [ ] **Step 1: Write failing checks** on small hand-made records built with `HUFTMetrics.makeSales` (2 platforms, 3 cities, dates 2026-09-28 to 2026-10-13):
  - `periods(dates, "week", "2026-09-30", "2026-10-13")` gives keys starting Monday 2026-09-28; the first is `part` (starts 30 Sep), the last is whole.
  - `periods(..., "month", ...)` over Sep 28 to Oct 13 gives 2 periods, both `part`.
  - `monthsCovered(["2026-08-19","2026-09-01","2026-10-30"]) === 3`; `monthsCovered` of 30 October days is 1.
  - For every weekly period, `salesSeries(...)[i].top.net_sales` and `.discount_pct` equal `topLine` with that range (to 1e-9).
  - Tree: for each period, `top.net_sales ≈ top.aov * top.cities_where_sold` and `top.aov ≈ top.asp * top.atq` (relative 1e-9).
  - Discount for all platforms equals `100 * (1 - Σnet / Σgmv)` of the period's rows, and differs from the plain mean of the two platforms' discounts in the fixture (build the fixture so it does).
  - `supplySeries` with platforms `["Blinkit","Zepto"]` and `supplyPlatforms ["Zepto","Instamart"]` only uses Zepto.
  - A filter on a city with no sales in one week gives `top === null` for that week.
- [ ] **Step 2: Open `trends-tests.html`; checks fail (`HUFTTrends` undefined).**
- [ ] **Step 3: Implement `trends-core.js`.**
- [ ] **Step 4: All checks pass.**
- [ ] **Step 5: Commit** `git commit -m "Add Trends period split and series on top of HUFTMetrics"`

### Task 3: Line chart (`site/trends-chart.js`)

**Files:**
- Create: `site/trends-chart.js`
- Modify: `site/styles.css` (chart block)
- Test: `site/trends-tests.html`

**Interfaces:**
- Produces: `HUFTChart.line(el: Element, opts) -> void` with `opts = { periods: Period[], series: Array<{ name, color, values: (number|null)[] }>, fmt: (v) => string, unitNote?: string }`. Draws an SVG: one path per series, a point per value (hollow when `periods[i].part`), gaps where a value is null, y axis from 0 (or the min when negatives), 3 to 5 y labels, x labels thinned to fit. Hover shows a tooltip with the period label, "part week"/"part month" when part, and each series' formatted value; it dispatches `trends:hover` on `document` with `{ index }`, and every chart listens and shows its marker at that index. Text through `textContent` only.
- Uses the colours already in `app.js` (`PLATFORM_COLOR`) via the caller; the chart takes colours from `opts`.

- [ ] **Step 1: Failing checks:** after `HUFTChart.line` with 2 series and 5 periods (one part, one null): 2 paths; 9 points; 1 hollow point per series at the part index; dispatching `trends:hover` `{index: 2}` makes the marker visible on every chart drawn; a series name `<img src=x>` renders as text.
- [ ] **Step 2: Checks fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Checks pass.**
- [ ] **Step 5: Commit** `git commit -m "Add a small SVG line chart for Trends"`

### Task 4: The Trends page

**Files:**
- Create: `site/trends.js`
- Modify: `site/index.html` (Trends section replaces the placeholder; scripts `trends-core.js`, `trends-chart.js`, `trends.js` after `app.js`; asset version `?v=2026-12-11a` everywhere it appears, including `nav-tests.html` and `settings-tests.html`; drop the Trends `side-dot` and "(being built)" label)
- Modify: `site/app.js` (end of `render()`: `if (window.HUFT_TRENDS) window.HUFT_TRENDS.refresh();` and expose `window.HUFT_RECORDS_READY` promise or equivalent so Trends renders once data is in)
- Modify: `site/nav.js` only if needed to move the filter card (below)
- Modify: `site/styles.css`, `scripts/build_single_file.py` (`SCRIPTS` gains the three new files)
- Test: `site/trends-tests.html`, `site/nav-tests.html`

**Interfaces:**
- Consumes: `window.HUFT_STATE` (records, supply, salesDates, supplyDates, platforms, supplyPlatforms), `window.HUFT_FILTERS()`, `HUFTTrends`, `HUFTChart`, `HUFTMetrics`.
- Produces: `window.HUFT_TRENDS = { refresh(), state }` where `state = { grain: "day"|"week"|"month", from, to }`; defaults: grain "day", from/to = first/last sales date.

**Page, top to bottom:**
1. Header "Trends", sub "How HUFT sales, availability and supply move over time".
2. The shared filter card: when Trends opens, move Home's `section.filter-card` node into Trends (and back on leaving), with the date field hidden while on Trends. Trends adds its own row: date presets "All dates", "Last 7 days", "Last 14 days", "October 2026"-style one per month in the data, and a Daily / Weekly / Monthly toggle. Trends' dates never change `state.picked.from/to`.
3. "Top line": 8 small charts in Home's card order (GMV at MRP, Net sales, Units sold, Discount, AOV estimate, ATQ estimate, Platform mix with one line per platform, HUFT share of category sales estimate). Several platforms picked: one line for all picked, except Platform mix.
4. "Net sales tree": Net sales on top; AOV (estimate) and Orders (estimate, "selling cities") below; ASP and ATQ (estimate) below AOV. One line short of text under the tree: "Net sales = AOV x Orders. AOV = ASP x ATQ. Orders are counted as selling cities: there are no order counts in the data." For weekly and monthly, AOV and ATQ note "per selling city in the week/month".
5. "Discount": all picked platforms combined plus one line per platform.
6. "Availability by platform": Weighted OSA, Out-of-stock rate, Dark store listing; one line per platform.
7. "Supply (Zepto and Instamart)": Units ordered, Received rate (GRN fill rate), Units lost; one line per supply platform picked; the Blinkit note; "Fill rate and units lost count closed POs only, so recent periods can look low."
8. Monthly gate per chart group, message from Global Constraints. Sales groups use sales dates; supply uses supply dates.

- [ ] **Step 1: Failing checks in `trends-tests.html`** (iframe on `index.html?navtest&t=<now>#trends`, same pattern as `settings-tests.html`):
  - Trends shows 8 top line charts, the tree's 5 charts, discount, 3 availability, 3 supply charts.
  - Default grain is daily with one point per sales date in the data.
  - Weekly: the net sales value of the first week equals `HUFTMetrics.topLine(records, {...HUFT_FILTERS(), from, to}).net_sales` for that week.
  - Pick only Zepto in the shared filter: charts redraw; Platform mix value equals Zepto's share of all platforms.
  - Changing Trends' date preset leaves `HUFT_STATE.picked.from/to` as they were; going to Home shows Home's own dates.
  - Monthly with 30 days of sales shows the 3-month message on sales groups; supply draws monthly when its dates span 3 months.
  - Supply section has no Blinkit line and shows the Blinkit note.
  - Estimate tags on AOV, ATQ, Orders and HUFT share of category sales.
- [ ] **Step 2: Update `nav-tests.html`:** Trends is built (not "being built", no `side-dot`); Forecast still is. The three net-sales/units checks read their expected values from `HUFT_STATE`-independent golden numbers only when the data is the 1 Oct set: guard them with `HUFT_STATE.salesDates.length === 1`, else check they equal `HUFTMetrics.topLine` on the current data.
- [ ] **Step 3: Checks fail.**
- [ ] **Step 4: Implement `trends.js`, markup and styles.**
- [ ] **Step 5: `trends-tests.html`, `nav-tests.html`, `settings-tests.html`, `tests.html` all pass.**
- [ ] **Step 6: Commit** `git commit -m "Build the Trends page: top line, net sales tree, discount, availability and supply"`

### Task 5: Compressed summary files

**Files:**
- Modify: `server/app.py` (`site_file`)
- Test: `tests/engine/test_server.py`

**Interfaces:**
- Produces: for `GET /site/summaries/<name>.json` with `Accept-Encoding` containing `gzip`, the response body is gzip with `Content-Encoding: gzip` and `Vary: Accept-Encoding`; otherwise plain. Compressed bytes are cached in memory keyed by path and modification time. Other paths unchanged, still only under `site/`.

- [ ] **Step 1: Failing tests:** `test_summary_json_sent_compressed_when_asked` (gzip header, `gzip.decompress(body)` equals the file bytes), `test_summary_json_plain_when_not_asked`, `test_compressed_copy_refreshes_after_rebuild` (rewrite the file with a later mtime, new body returned).
- [ ] **Step 2: Run** `python -m unittest tests.engine.test_server` — new tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python -m unittest discover -s tests/engine -t .` — all pass.
- [ ] **Step 5: Commit** `git commit -m "Send summary files compressed from the dashboard service"`

### Task 6: Load 30 days, measure, document

**Files:**
- Modify: `docs/speed-report.md` (new section: Trends with 30 days)
- Modify: `docs/engine-handover.md` only if anything about the run changed

- [ ] **Step 1: Link `G:\My Drive\HUFT_Generated_Data` (the parent) as a local folder in the engine data at `D:/HUFT_data` and run once** (script calling `engine.runner.run_once` with `config.toml`, as done on 11 Dec). Expected: 30 days loaded (2 and 3 Oct already loaded are skipped), `sales.json` dates 2026-10-01 to 2026-10-30.
- [ ] **Step 2: Measure** with the service running: size of each summary file plain and compressed, Home first render (`HUFT_FIRST_RENDER_MS`), Trends first render for daily and weekly, time to redraw after a platform filter click. Record in `docs/speed-report.md`.
- [ ] **Step 3: Full checks:** `python -m unittest discover -s tests/engine -t .`, the fast suite (`tests.test_check_numbers tests.test_data_rules tests.test_filters tests.test_formulas tests.test_geo tests.test_golden_frozen tests.test_products tests.test_summaries tests.test_supply tests.test_availability tests.test_inbox_sales`), and all four browser test pages.
- [ ] **Step 4: Commit** `git commit -m "Report Trends speed on 30 days"`
