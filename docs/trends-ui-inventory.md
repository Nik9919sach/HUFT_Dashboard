# Trends page: element inventory and review plan

Date: 18 Dec 2026. Status: plan, waiting for Nikhil's go. Ids are the `id` or `data-el` each element will carry, so tests, the bench page and bug reports can name it.

## 1. Elements

### Page frame

| Id | Element | Notes |
|---|---|---|
| `tr-page` | The Trends page | Container query root |
| `tr-theme` | Theme switch: Light, Dark, System | Saved in `localStorage` `huft-theme` inside try and catch. Shared with Home |
| `tr-filters` | Home's filter card moved onto Trends | As today |

### Section 0, controls

| Id | Element | Notes |
|---|---|---|
| `tr-grain` | Daily, Weekly, Monthly | Monthly gate message when under 3 months |
| `tr-periods` | Last 7, Last 14, Last 30 days, Custom | Default Last 14 |
| `tr-custom` | Custom date picker | Opens from Custom, uses `calendar.js` |
| `tr-compare` | Compare with previous period switch | On by default. Off hides every ghost and change |
| `tr-range` | Date label ("4 to 17 Dec 2026, vs 21 Nov to 3 Dec") | |
| `tr-no-prev` | "No earlier data to compare with" | Shows when the previous period starts before the data |

### Section 1, summary

| Id | Element | Notes |
|---|---|---|
| `tr-headlines` | Three headline sentences | From `trends-rules.js` (new, pure, tested) |
| `tr-kpis` | KPI strip | |
| `tr-kpi-net_sales` | Net sales tile | Wider tile |
| `tr-kpi-gmv_mrp` | GMV at MRP tile | |
| `tr-kpi-units_sold` | Units sold tile | |
| `tr-kpi-discount_pct` | Discount % tile | Change in points, neutral colour |
| `tr-kpi-aov` | AOV tile | Estimate tag |
| `tr-kpi-weighted_osa_pct` | Weighted OSA tile | Change in points |
| `tr-kpi-*-spark` | Sparkline in each tile | 2px line plus ghost |

### Sections 2 to 8, charts

| Id | Element | Parts |
|---|---|---|
| `tr-hero` | Net sales by day | `-title`, `-total`, `-plot`, `-avg`, `-daily`, `-ghost`, `-high`, `-low`, `-tooltip`, `-table` |
| `tr-tree` | What drove net sales (tree as boxes) | `-box-<metric>` (button, `aria-pressed`), `-link-<parent>-<metric>`, `-sentence`, `-open` (the opened chart: `-open-title`, `-open-summary`, `-open-plot`, `-open-ghost`, `-open-labels`, `-open-close`, `-open-table`) |
| `tr-mix` | Platform mix | `-plot`, `-band-<platform>`, `-label-<platform>`, `-single` (one platform picked) |
| `tr-discount` | Discount | `-plot`, `-combined`, `-line-<platform>`, `-band`, `-above` markers, `-note` |
| `tr-avail` | Availability heatmap | `-switch` (OSA, OOS, Listing), `-rows` (Platforms, Cities), `-grid`, `-cell`, `-legend`, `-sr-table` |
| `tr-supply` | Supply | `-switch` (platform), `-plot`, `-ordered`, `-received`, `-gap`, `-fill`, `-blinkit-note` |
| `tr-movers` | City movers | `-risers`, `-fallers`, `-row-<city>`, `-switch` (Cities, Products, if approved) |

### Shared parts on every chart card

| Id suffix | Element |
|---|---|
| `-tools` | Table and Copy data buttons |
| `-legend` | Legend, each item toggles its series |
| `-skeleton` | Loading shape |
| `-empty` | Empty message with what to try |
| `-error` | Error message with Retry |
| `-foot` | Footnote (estimate notes, Blinkit supply note) |
| `tr-cross` | The shared hover day across all time charts |

## 2. Eight point checklist (every element)

1. **Numbers right.** Matches Home for the same dates and filters, discount from totals, tree holds, units shown.
2. **Five second read.** The title and subtitle answer the question without hovering.
3. **States.** Loading, empty, error, one platform, nothing picked, short range, monthly gate.
4. **Sizes.** 320, 390, 768, 1024, 1366, 1440, 1920, 2560 px and 200% zoom. No sideways page scroll, no cut text.
5. **Themes.** Light and dark both read, contrast as in DESIGN.md, nothing hard coded.
6. **Keyboard and screen reader.** Tab reaches it, focus ring shows, a table or label gives the same facts.
7. **Projector.** Text 12px or more, lines 2px or more, readable from the back of a room.
8. **Speed and motion.** Home does not get slower, Trends draws in under a second after data arrives, reduced motion respected.

## 3. Review layer

| Part | What | Runs where |
|---|---|---|
| `site/trends-bench.html` | Every component alone with sample data cases (normal, one day, one platform, nulls, huge numbers, long city names, 90 days) and a width slider from 320 to 2560 | His browser. Uses only made-up sample data, never client data |
| `tests/ui/test_trends_*.py` | Playwright for Python: the checklist above as tests, screenshots per size and theme into `docs/review/after-*.png` | His PC |
| `site/vendor/axe.min.js` | axe-core (free, MPL licence) for the accessibility check, loaded only by tests | His PC |
| `site/ui-check.js` | Extended with Trends checks: sideways overflow, cut text, text under 12px, lines under 2px | His PC |
| `tests/test_trends_rules.py` and `site/trends-tests.html` | Rule engine, tree, ghost alignment, band maths, movers ranking | Cloud and his PC |
| One command | `python -m pytest tests tests/ui` | His PC runs all. Cloud runs the non-browser part |
| `docs/trends-review.md` | Bug log: element id, size, theme, what is wrong, fix, the test that guards it | Both |
| Review agent | An independent reviewer that checks the page against this list at the end | Only on his yes |

Every fix gets a test that fails before the fix and passes after it.
