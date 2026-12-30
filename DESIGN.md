# DESIGN.md: HUFT dashboard look

Status: proposal, version 2 (18 Dec 2026). Changed after Nikhil's review of the first samples.

## The rule

The dashboard keeps the look it has today. Fonts, the sidebar, the dark page header, the filter card, chips, cards, spacing, shadows, page colours and the page width all stay exactly as `site/styles.css` has them. Trends uses those same classes. Nothing in this file changes Home.

Only the charts on Trends are new. This file sets their colours and how they are drawn.

There is no dark theme. The dashboard has none today, so Trends gets none either. A theme switch would be a later change, only if Nikhil asks for it.

## 1. What stays from styles.css (unchanged)

| Thing | Where it comes from |
|---|---|
| Font | Rubik 400, 500, 600 (`--font`) |
| Page and card colours | `--page-bg` #f5f4f1, `--white`, `--ink` #151515, `--text-2` #5c5c5c, `--text-3` #8a8a8a, `--line` #ebe9e5, `--line-strong` #d6d3cd |
| Brand | `--orange` #ff6d1f, `--orange-soft` #fd8542, `--mark` #e0560e, `--orange-tint` #fff2ea |
| Shape and depth | `--radius` 10px, `--shadow`, `--shadow-lift` |
| Page width | `--page` 1320px, sidebar `--side-w` 72px |
| Header | `.hero` (dark, orange top stripe), title "Trends" |
| Filters | `.filter-card`, `.chip`, `.multi`, `.reset`, `.field-label` |
| Period and grain | `.trend-bar` with `.chip` buttons (7D, 14D, 30D, Custom and Daily, Weekly, Monthly) |
| Sections | `.band`, `.band-head h2` (orange bar), `.footnote` |
| Headline sentences | Home's `.insights` cards |
| KPI tiles | `.panel.kpi` with `.kpi-badge` good, bad and flat |
| Chart cards | `.panel.trend-card`, `.chart-title`, `.chart-sub`, `.tv-toggle` for Table, Copy data and in-card switches |
| Legend and tooltip | `.tl`, `.tl-btn`, `.tt` |
| Estimate tag | `.tag` "Estimate" |

## 2. Chart colours (new, muted)

The first samples used bright series colours. These are softer versions of the same hues. Lines are still told apart by direct labels at the line ends, by thickness (the main series is thicker) and by dashes (the previous period is dashed).

### Main series

| Token | Value | Use |
|---|---|---|
| `--chart-main` | #d8692e | The one main line per chart (7-day average, combined discount, units received, sparklines) |
| `--chart-main-soft` | #f0bf9f | Daily net sales under the average |
| `--chart-ghost` | #9a958e, dashed | The previous period |
| `--chart-band` | #d8692e at 10% | Usual range band on discount |
| `--chart-loss` | #b5534a at 13% | Gap between ordered and received |
| `--chart-good` | #3d8a6a | A city that rose |
| `--chart-bad` | #b5534a | A city that fell, low fill rate days, heatmap cells below 85% |

### Platforms (charts only)

Home keeps its own platform colours in the filter chips and Home charts. Trends charts use these muted versions.

| Platform | Home today | Trends charts |
|---|---|---|
| Blinkit | #0f8a5f | #2e7a5e |
| Zepto | #6b3fd4 | #8473c6 |
| Instamart | #e5487f | #d27a97 |

The platform mix area uses these at 78% opacity.

### Net sales tree (one colour per metric, used for the line in the opened chart)

| Series | Colour |
|---|---|
| Net sales | #d8692e, 3.5px |
| Orders | #4a76b0 |
| ASP | #a7832e |
| AOV | #3f8f8a |
| ATQ | #8a74c4 |

### Availability heatmap (platform rows only)

Seven steps of one muted slate blue, light to dark: #eef2f6 #d6e0ea #b8c9da #96afc6 #7593b0 #587896 #3e5d79. Darker is higher, which is better. Cells below 85% get a 2px `--chart-bad` outline. No-data cells are hatched. The city version is dropped.

### Checks that were run

The dataviz palette validator, light mode, on white:

- Platforms, all pairs: colour blind separation passes (worst 10.1), normal vision passes (15.3), all three pass 3:1 contrast. The muted green is just under the chroma floor, which is the point of muting it, and every platform line has a label.
- Drivers, in the order drawn: colour blind separation passes (worst 8.9), normal vision passes (15.3), all five pass 3:1. The teal is under the chroma floor for the same reason, and every line has an end label. In version 3 only one metric line shows at a time, in the chart a box opens, so these colours never sit side by side.

## 3. Chart marks

- Lines 2px, the main series 3 to 3.5px. Nothing under 2px, so lines read on a projector.
- Markers only on hover, on the highest and lowest day, and on discount days above the usual range.
- Gridlines horizontal only, hairline `--line`. Axis numbers in `--text-2` at 12px.
- Direct labels at line ends. A `.tl` legend as well, and each legend item turns its series on and off.
- One y axis per chart. No bars of any kind. No donut or pie. Dumbbells are allowed.
- Motion: see "Loading and motion" below. `prefers-reduced-motion` is respected.

## 4. Layout

Trends keeps Home's page width (1320px), so a 1920 screen shows the same layout with more margin, as Home does. On phones the dashboard's own phone rules apply: the sidebar becomes the menu button, cards and charts go one per row, KPI tiles two per row.

Order on the page: filters, period bar, Top line (three headline cards, four KPI tiles: GMV at MRP, Units sold, Discount, Weighted OSA), Net sales tree (five boxes, Net sales chart open under them by default, a click opens another box's chart), Platform mix, discount and supply (mix beside discount, supply full width under them), Availability by platform (heatmap), Cities that moved (risers and fallers side by side).

## 5. Mapping to code (plan only, not built yet)

Chart colours go into one `CHART` object in the Trends code and a few `--chart-*` variables added to the end of styles.css. No existing variable changes.


## One number, one place

Every number shows once on the page. Net sales, Orders, AOV, ASP and ATQ live in the tree. The tiles show only what the tree doesn't. Headline cards tell the story in words. A chart opened from a box shows the days, never the box's own figure again.


## Loading and motion (28 Dec 2026)

Nikhil's picks: skeleton boxes on every page, Home look A (picked over C on 28 Dec), Trends B, RCA C, Settings run bar and check mark. Code: `site/look.css`, `site/look.js`.

- Skeleton: soft grey boxes (`--sk-base` #ecebe7) with a light moving shine, drawn in the exact markup the numbers will fill (the real cards, rows and table cells with placeholder values), so nothing jumps. Shown on the first load and when the sidebar brings you back to Home. A filter change keeps the old numbers, faded, as before.
- Home: the number lands, a small line of the picked days (at least the last 7) draws under it, then a change chip against the same number of days just before pops in. Green is better, red is worse, grey is neither (discount, platform mix). Stock cards have no line (one day's file).
- Trends B: on the opened chart the main line draws, the area under it fills, and a dot runs to the latest point and shows its value. The net sales tree boxes grow in, top box first. Other charts draw in 0.8 s.
- RCA C: a case shows its steps (Scope, What moved, Where, Why, Act) on a timeline that joins them and ticks each done step one by one. The cards come in 60 ms apart.
- Settings: the run bar moves smoothly between updates, and a check mark draws when a run you watched ends without a problem.
- Every animation runs once per load and ends within about a second. With reduced motion, everything shows in its final state and the skeleton stays still.


## RCA layout A (30 Dec 2026)

Nikhil picked layout A, the guided report, from three mockups (canvas "RCA page layouts A, B and C"). His picks: 1a 2a 3a 4a 5a 6a.

- Case page, one order for every case: Summary (headline, baseline dates, four figures, day chart of actual against expected), a step bar that stays on top (Summary, What moved, Where, Why, Follow up, each with how far it has got), What moved (bridge chart from expected to actual in three steps beside the driver table, rows open and close), Where it happened (one card: Biggest contributors, Act on, Every level, Moved unusually), Why it happened, Follow up, How this was worked out.
- The bridge has one Selling price step for MRP, discount and mix together, because discount is never shown in rupees.
- Case list: a monitor line (alerts on or off, last check, next marked event, New investigation), four count tiles, the cases (cards below 900 px), and the alert rules and marked events folded into one line.
- Chart colours are the Trends ones: actual #d8692e, expected #9a958e dashed, gains #3d8a6a, falls #b5534a.
