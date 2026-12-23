# Trends page: element inventory and review plan

Date: 18 Dec 2026. Status: built on the `trends-redesign` branch from the approved v4 samples.
Ids are the `data-el` (or `id`) each element carries in the page, so tests, the bench page and bug reports can name it.

## 1. Elements

### Page frame and controls

| Id | Element | Notes |
|---|---|---|
| `tr-bar` | The control bar under Home's filter card | Home's filter card moves onto Trends and back, as before |
| `date-range` | Home's date picker, on Trends too (one set of dates for both pages). Quick picks `cal-preset-day`, `-7d`, `-14d`, `-30d`, `-90d`, `-month`, `-lastmonth`, `-all`, each with its dates under its name, and a calendar for your own dates | Latest day by default (his pick, 23 Dec). Days outside the data can't be picked |
| `date-line` | "Showing 1 Oct to 29 Dec 2026, 90 days." over the filters; on Trends `date-compare` adds "Compared with ..., the 90 days before." | Says so when the data doesn't reach back far enough, or the dates hold no sales |
| `tr-grain` | Show by Daily, Weekly, Monthly | Set from the dates: up to 31 days daily, up to 89 weekly, then monthly. A click keeps your pick until the dates change (`tr-grain-note` says which). A part week or month names its days and its dot is lighter. On Compare, a part period is compared per day. Table rows name their days |
| `tr-compare` | Compare with previous period, or Off (`tr-compare-on`) | Off hides every ghost, change and the movers |

### Top line (`tr-top`)

| Id | Element | Notes |
|---|---|---|
| `tr-headlines` | Three headline cards (`tr-headline-0` to `-2`) | Home's `.insights` markup. With nothing to compare, one quiet line `tr-headline-note` in place of the cards. `tr-headlines-error` with Retry when Home's numbers fail |
| `tr-kpis` | Four KPI tiles | GMV at MRP, Units sold, Discount (neutral, change in points), Weighted OSA (change in points) |
| `tr-kpi-<key>` | One tile, a toggle button | Value plus a daily line in the tile's own muted colour, dashed ghost, best and worst day named (`-spark`). A click opens its full chart `tr-kpi-open` (card `tr-kpi-open-<key>`, `tr-kpi-open-close`) under the tiles, like a tree box |

### Net sales tree (`tr-tree-band`)

| Id | Element | Notes |
|---|---|---|
| `tr-tree` | The tree card | `-title`, `-sub`, `-sentence` (the note on the orange path), `-skeleton`, `-empty`, `-error` |
| `tr-tree-box-<k>` | Box for net, orders, aov, asp, atq | Button with `aria-pressed`. Estimate tag on Orders, AOV and ATQ |
| `tr-tree-link-<parent>-<k>` | Elbow connectors (760 px and wider) | The path with most of the change is orange (`hot`). Below 760 px they become `tr-eq` lines |
| `tr-tree-open` | The chart for the open box, under the tree | Card `tr-open-<k>`, `tr-tree-open-close`, `tr-tree-open-summary`. Net is open by default with the 7 day average, daily line, ghost, best and worst day |

### Platform mix, discount and supply (`tr-mds`)

| Id | Element | Notes |
|---|---|---|
| `tr-mix` | 100% stacked area of units sold by platform | End labels. One platform picked: its share of all platforms |
| `tr-discount` | Discount line for all picked platforms plus one per platform | Usual range band (p25 to p75) and markers above it. No band under 7 periods |
| `tr-supply` | Units ordered against units received, gap shaded | `tr-supply-switch` (Both, Zepto, Instamart), fill rate chart `tr-supply-fill` with the 85% line. Blinkit note in `tr-supply-foot` |

### Availability (`tr-avail-band`)

| Id | Element | Notes |
|---|---|---|
| `tr-avail` | Heatmap, platforms by period | `tr-avail-switch` (OSA, OOS, Listing), `tr-avail-grid`, `tr-avail-cell` (`data-low="1"` past the line: OSA under 80, OOS over 20, Listing under 50), `tr-avail-legend`, `tr-avail-sr-table` for screen readers. One tab stop, arrow keys move between cells |

### Cities that moved (`tr-movers-band`)

| Id | Element | Notes |
|---|---|---|
| `tr-movers` | One chart of the change in net sales (₹), top 8 risers and top 8 fallers in one list, biggest rise first and biggest fall last. A dot per city with a thin guide from zero | `tr-movers-plot`, rows `tr-movers-row` (`data-city`), change, % and before to now on the right. Cities under ₹2 L in both periods left out. A click or Enter sets the City filter |

### Shared parts on every chart card

| Id suffix | Element |
|---|---|
| `-title`, `-sub`, `-foot` | Title (a question), unit line, footnote |
| `-tools` | `-table-toggle` (Table) and `-copy` (Copy data, tab separated) |
| `-legend` | Legend, each item hides or shows its line |
| `-plot` | The chart |
| `-table` | The table view, the same numbers as the chart |
| `-skeleton` | Loading shape (first load) |
| `-empty` | Empty message with what to try |
| `-error` | Error message with Retry |

While new numbers load, the old ones stay on screen, faded, and all sections switch to the new numbers together.

## 2. Eight point checklist (every element)

1. **Numbers right.** Matches Home for the same dates and filters, discount from totals, units shown.
2. **Five second read.** The title and subtitle answer the question without hovering.
3. **States.** Loading, empty, error, one platform, nothing picked, short range, monthly gate.
4. **Sizes.** 320, 768, 1280 and 2560 px. No sideways page scroll, no cut text.
5. **Keyboard and screen reader.** Tab reaches it, focus ring shows, a table or label gives the same facts.
6. **Projector.** Text 12px or more, lines 2px or more.
7. **Speed and motion.** Home does not get slower, a filter change redraws in under 200 ms on 30 days, reduced motion respected.
8. **No bars, no donut.** The movers use dots with a thin guide line from zero.

## 3. Review layer

| Part | What | Runs where |
|---|---|---|
| `site/trends-bench.html` | Every part alone with made-up sample numbers, a width slider from 320 to 2560 px, a days switch and a state switch (drawn, loading, faded, empty, error) | Any browser |
| `site/trends-tests.html` | The data-free checks (core and calc) run at once. A button checks the real Trends page against Home's numbers in its own window | His browser, signed in |
| `tests/test_trends_calc.py` | The calc checks in Node | Cloud and his PC |
| `tests/test_trends_page_static.py` | Rules match Home, ids exist once, no bars, no CDN, test pages run under the API's CSP | Cloud and his PC |
| `tests/ui/test_trends_page.py` | Playwright checks named by element id, screenshots into `tests/ui/screens/` (kept out of Git) | His PC |
| `tests/ui/vendor/axe-4.10.2.min.js` | axe-core (free, MPL licence), loaded only by the accessibility check | His PC |
| One command | `python scripts/check_trends.py` prints a pass or fail table by element id | His PC runs all. Cloud runs it with `--no-browser` |
| `docs/trends-review.md` | Bug log: element id, size, what was wrong, fix, the test that guards it | Both |

Every fix gets a test that fails before the fix and passes after it.
