# Trends redesign: audit and design plan

Date: 18 Dec 2026. Status: plan only, waiting for Nikhil's go (brief step 5). No UI code is written for this yet.
Look and tokens: `DESIGN.md` at the repo root. Element list: `docs/trends-ui-inventory.md`.
Sample layouts to look at: the "HUFT Trends redesign samples" page (link in the report). Every number on it is made up.

## 0. Changes after Nikhil's review (version 2, 18 Dec)

Nikhil's feedback on the first samples: he did not like the city heatmap, the overall dashboard design must stay the same (fonts and everything), and chart colours were too loud.

1. **Dashboard look kept exactly.** The samples now use the real `site/styles.css` and the real sidebar, dark header, filter card, chips, cards, insight cards, KPI tiles, band headings and footnotes. Only the chart drawings are new. DESIGN.md is rewritten around this.
2. **City heatmap dropped.** Availability shows platform rows only. The "Top 15 cities" switch is gone, so no new endpoint is needed.
3. **Muted chart colours.** Softer versions of the same hues, told apart by end labels, thickness and dashes. Home keeps its own colours.
4. **No dark theme and no theme switch**, since the dashboard has none today. The brief's theme toggle is left out unless Nikhil asks for it.
5. **Same page width as Home (1320px).** The 1920 layout is the 1440 layout with more margin, as Home does. The wider 1920 grid below is no longer the plan.
6. Where this file still mentions dark mode, the theme toggle, city rows or a wider 1920 grid, version 2 replaces it.

## 0b. Changes after Nikhil's review (version 4, 18 Dec)

Nikhil saw net sales and AOV shown twice on the page and asked to cut that load. The rule now is that each number shows in one place.

1. **Top tiles drop to four**: GMV at MRP, Units sold, Discount and Weighted OSA. Net sales and AOV left the tiles because the tree shows them.
2. **The main net sales chart is the Net sales box's chart.** There is no separate net sales chart in Top line any more. The Net sales box is open when the page loads, so the chart is still the first thing you see under the tree. It keeps the 7-day average, each day, the previous 14 days dashed, high and low, and the hover tip.
3. **Headline cards keep the story, not the numbers.** "Net sales rose, mostly through bigger orders", "Discount held steady", "Stock slipped on Zepto". The numbers live in the tiles and the tree.
4. **Opened charts repeat nothing from their box.** No value, badge or unit line copied from the box, and no dates already in the period bar. Net sales and ASP show only the previous period's figure. Orders, AOV and ATQ show the average day, which the box doesn't have.
5. **Card subtitles lose repeats.** Platform mix no longer says Blinkit's share (its end label does). Availability no longer repeats the Zepto sentence from the headline card. Cities that moved no longer names the top riser and faller (the rows do). Discount keeps "12 Dec went above it" and the headline card drops it.
6. **The tree note is one line**: the orange path shows where most of the rise came from. The reason is in the headline card.

Layout order is now: filters, period bar, Top line (three headline cards, four tiles), Net sales tree (five boxes, Net sales chart open under them), Platform mix, discount and supply, Availability by platform, Cities that moved.

## 0a. Changes after Nikhil's review (version 3, 18 Dec)

Nikhil found the five-line net sales tree chart too much to read in one graph. Of three lighter options he liked the tree as boxes, and asked whether clicking a box shows that number's whole graph. It does.

1. **The tree is drawn as five boxes.** Net sales on top, Orders and AOV under it, ASP and ATQ under AOV, joined by lines with "×" between the pair. Each box is a KPI tile (value, unit, change badge, small line with the previous 14 days dashed). The lines to the boxes that moved net sales the most are orange.
2. **Click a box to open its full chart under the tree.** The chart shows every day of the picked dates, the previous period dashed, the unit, labels on the highest, lowest and last day, and a dot on each day. Only one is open at a time. Clicking the same box again, or Close, hides it. The open box gets the orange border.
3. **Orders, AOV and ATQ charts show an average day at the top, not the box figure.** The box counts each selling city once over the whole period, so AOV and ATQ in the box are about 14 times a single day. The day chart can't use that figure, so it shows the average day and its change, with a note.
4. **Platform mix moves down** next to discount, and supply goes full width under them. The tree needs the full width.
5. **On a phone** the boxes stack as Net sales, then Orders and AOV side by side, then ASP and ATQ side by side. The chart opens under the last row.
6. The five-line indexed chart and the drivers end labels are no longer the plan.

## 1. Audit of the current Trends page

Read on branch `trends-redesign` at commit 6f52072 (my Dec 15 version) and its base `trends-ui`.

### What it does

- Quick periods (7, 30, 90 days, this month, all), a Daily / Weekly / Monthly switch and a date label.
- Six summary cards with Home's numbers for the picked dates and a change against the same number of days before.
- Net sales by day as bars with a 7-day average line, and a ring of each platform's share of net sales.
- Clicking a card opens that metric by period as bars with value labels.
- The tree (net sales, orders, AOV, ASP, ATQ), discount, availability by platform and Zepto and Instamart supply as small line charts.
- Each chart has a table toggle and a Retry when it fails.
- Numbers come from the API (`/api/v1/trends/...` and `/api/v1/home/cards/sales`), worked out by the same formulas as Home.

### What it does badly

1. The page answers no question at the top. There is no sentence that says what happened.
2. Bars for a daily series of 30 to 90 days are thin and noisy. Nikhil called the earlier charts squeezed, static and childish.
3. The ring compares three shares badly and changes nothing about what anyone does next.
4. The tree is five separate small charts on five different scales. You can't see which driver moved net sales.
5. The previous period appears only as a percent on the cards. No chart shows it.
6. Availability is one line per platform. City level gaps, where the action is, don't show at all.
7. Supply shows ordered and received on separate charts, so the gap is hard to see.
8. No dark theme. No shared hover across charts. The text is too light and too small for a projector (`--text-3` is 3.4:1 on white, ticks are 11px).
9. Rubik comes from Google Fonts. On a PC or projector without internet, and in the single-file copy, it falls back to the system font. The brief also says no CDN.
10. `site/trends-tests.html` still checks the old SVG chart code (`TR.charts`, `.tchart-pt`), so it no longer tests the page.

### Every place that draws a bar or the ring (all go)

| File | What |
|---|---|
| `site/trends-view.js` line 15 | `Bar`, `Cell`, `LabelList` imported from Recharts |
| `site/trends-view.js` lines 121 to 140 | `BarPlot`, used by the main chart and the drill chart |
| `site/trends-view.js` line 196 | the card body that picks `BarPlot` |
| `site/trends-view.js` lines 260 to 318 | `Ring`, the platform share donut |
| `site/trends.js` | `ringProps`, `paintSummary` ring call, the `#trend-main-ring` element |
| `site/index.html` | `#trend-main-ring` and its CSS hooks |
| `site/styles.css` | `.ring*`, `.bar-label`, `.trend-main` two column grid |

Home's bar charts (`app.js` platform and region charts) are not on Trends and are out of scope.

### "Before" screenshots

The cloud machine here has no browser (the Chromium download is blocked), so the screenshots have to come from Nikhil's PC. With the server running (`python -m api.serve`) and signed in:

```
python -m playwright screenshot --viewport-size=1440,900 --full-page "http://127.0.0.1:8060/#trends" docs/review/before-1440.png
python -m playwright screenshot --viewport-size=1920,1080 --full-page "http://127.0.0.1:8060/#trends" docs/review/before-1920.png
python -m playwright screenshot --viewport-size=390,844 --full-page "http://127.0.0.1:8060/#trends" docs/review/before-390.png
```

These open a fresh browser with no sign-in, so if the page asks for a login the shots show the login page. In that case the simplest way is the browser's own tool: F12, Ctrl+Shift+M, set the width, then Ctrl+Shift+P and "Capture full size screenshot".

## 2. Where the brief and the code disagree

CLAUDE.md wins on conflicts, and so does the code as it is now on facts.

1. **Numbers come from the API now, not from `HUFT_METRICS` in the browser.** The brief and the Dec 11 spec both say the page computes in the browser with `metrics.js`. Commit f44ef50 moved Home and Trends to per-widget API calls, and `api/metrics.py` is the Python twin of `metrics.js`. The rule that matters still holds: a Trends period equals Home for the same dates. The plan keeps the API and keeps the equality tests.
2. **Some charts in the brief have no endpoint yet, and server changes are out of scope.** See section 6.
3. **The brief's skills.** UXKIN did not connect, so DESIGN.md is not based on UXKIN examples. The dataviz validator was run. The independent review agent at the end needs Nikhil's say-so, since I start agents only when he asks.

## 3. Design plan, first pass

### Palette (from DESIGN.md)

| Name | Hex | Role |
|---|---|---|
| Ink | `#151515` | Text and numbers |
| Page | `#f5f4f1` | Behind cards |
| Surface | `#ffffff` | Cards |
| HUFT orange | `#ff6d1f` | Picked controls, buttons |
| Chart orange | `#e0560e` | The one main line per chart |
| Ghost | `#8f8a83` | Previous period, dashed |

### Type

Rubik only, 400 / 500 / 600. Seven sizes from 12px to 40px (DESIGN.md section 3).

### Layout concept

The page reads top to bottom like the morning check: what happened (three sentences), how big (four tiles), why and its shape (the net sales tree with its chart open), then where (mix, discount, availability, supply, movers). Everything is left aligned. Charts sit on a 12 column grid.

### Principles

1. The answer comes before the chart. Every chart title is a plain question and the subtitle is the answer for the current filters, written by the rule engine.
2. One hero. The net sales chart is the only big, bold thing. Everything else is quiet and the same height.
3. The previous period is always on screen as a dashed ghost, so "is this good" is answered without a second click.
4. Every number has a unit and every estimate says so.

## 4. Review of the first pass against the brief

What read as a default, and what I changed:

1. **A row of six identical tiles above the hero is the SaaS card kit.** Changed: the tiles are flat, sit in one bordered strip with hairline dividers (not six floating cards with shadows), and the first tile, Net sales, is wider because it is the number the page is about.
2. **A big number with a small label and a coloured change is the default hero.** Changed: the hero is the chart itself. Its period total sits inside the chart's top left as part of the plot, with the change written as a sentence ("₹6.12 Cr, up 4.8% on the previous 14 days"), and the highest and lowest days are labelled on the line.
3. **Warm off-white page with an orange accent is close to a common generated look.** Kept, because the brief pins the HUFT look and Home already uses it. The difference is carried by the chart work and by keeping orange to one line per chart.
4. **Uppercase eyebrows above every chart.** Dropped. Titles are sentence case questions with no label above.

## 5. Layouts

### 1366 to 1440 px (main target)

Numbers in these sketches are placeholders. The sample boards use their own made-up numbers.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Sidebar rail │ dark header "Trends" (as today)                              │
├──────────────────────────────────────────────────────────────────────────────┤
│ Platform ▾ Region ▾ State ▾ City ▾ Brand ▾ Category ▾ Variant ▾              │
│ Daily Weekly Monthly │ Last 7 · Last 14 · Last 30 · Custom │ ◉ Compare  4–17 Dec│
├──────────────────────────────────────────────────────────────────────────────┤
│ Net sales rose, mostly through bigger orders · Discount held steady ·        │
│ Stock slipped on Zepto (Watch)                                               │
├───────────────────┬───────────────────┬───────────────────┬──────────────────┤
│ GMV at MRP        │ Units sold        │ Discount          │ Weighted OSA     │
│ ₹7.60 Cr ▲ ~~~    │ 3,21,450 ▲ ~~~    │ 19.4% ▼ ~~~       │ 91.2% ▼ ~~~      │
├──────────────────────────────────────────────────────────────────────────────┤
│ What drove net sales?   Net sales = Orders × AOV, AOV = ASP × ATQ             │
│                          ┌──────────────┐                                     │
│                          │ Net sales    │                                     │
│                          └──────┬───────┘                                     │
│            ┌────────────────────┴──────────────┐                              │
│      ┌─────┴──────┐        ×           ┌───────┴─────┐                        │
│      │ Orders est.│                    │ AOV est.    │ (orange path)          │
│      └────────────┘             ┌──────┴──────┬──────┴──────┐                 │
│                           ┌─────┴─────┐  ×  ┌─────┴─────┐                     │
│                           │ ASP       │     │ ATQ est.  │                     │
│                           └───────────┘     └───────────┘                     │
│ ┌── clicked box opens here ───────────────────────────────────── Close × ──┐ │
│ │ Net sales open by default: 7-day average, each day, previous dashed,     │ │
│ │ high and low, hover tip. Other boxes: that metric's line with dots       │ │
│ └──────────────────────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────┬────────────────────────────────────────┤
│ Which platform sold the most?       │ Was discount unusual?                  │
│ Share of units sold, %              │ combined thick, platforms thin,        │
│ 100% stacked area, end labels       │ usual range band, ● above-band days    │
├─────────────────────────────────────┴────────────────────────────────────────┤
│ Did we receive what we ordered?   Zepto · Instamart · Both                    │
│ ordered vs received, gap shaded, fill rate line under it                      │
├─────────────────────────────────────┴────────────────────────────────────────┤
│ Where was stock missing?            OSA · OOS · Listing  Platforms · Cities  │
│ heatmap, rows platforms or top 15 cities, columns days, sticky row labels    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Which cities moved the most?                          Cities · Products      │
│ risers dumbbell (8)                 │ fallers dumbbell (8), click to filter  │
└─────────────────────────────────────┴────────────────────────────────────────┘
```

### 1920 px

```
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│ header, filters, controls (one row)                                                        │
├──────────────────────────┬─────────────────────────────────────────────────────────────────┤
│ Three headline sentences │ Hero: how did net sales move day by day?                        │
│                          │ (8 columns wide, 420px tall)                                    │
│ KPI tiles, 2 by 3        │                                                                 │
│ (4 columns)              │                                                                 │
├──────────────────────────┴──────────────┬──────────────────────────────┬───────────────────┤
│ Drivers                                 │ Platform mix                 │ Discount          │
├─────────────────────────────────────────┴───────────┬──────────────────┴───────────────────┤
│ Availability heatmap (wider, 7 columns)             │ Supply (5 columns)                   │
├─────────────────────────────────────────────────────┴──────────────────────────────────────┤
│ Movers, risers and fallers side by side                                                   │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 390 px

```
┌──────────────────────────────┐
│ HUFT          ☰  Theme ◐     │
│ Filters (one button, sheet)  │
│ Daily Weekly Monthly         │
│ 7d 14d 30d Custom  ◉ Compare │
├──────────────────────────────┤
│ Three headline sentences     │
├──────────────┬───────────────┤
│ Net sales    │ GMV at MRP    │  tiles 2 by 3, 44px+ targets
│ Units        │ Discount      │
│ AOV est.     │ OSA           │
├──────────────┴───────────────┤
│ Hero, 260px tall, ticks      │
│ every 4th day, tap shows the │
│ value under the chart        │
├──────────────────────────────┤
│ Tree: Net sales, then Orders │
│ and AOV, then ASP and ATQ.   │
│ Tap a box, its chart opens   │
│ under the last row           │
├──────────────────────────────┤
│ Platform mix                 │
│ Discount                     │
│ Heatmap (sideways scroll,    │
│ sticky row labels)           │
│ Supply                       │
│ Movers (stacked, risers then │
│ fallers)                     │
└──────────────────────────────┘
```

Responsive rules: container queries on each chart card (a chart lays itself out from its own width, not the window), `clamp()` for type and gaps, a `useSize` hook (ResizeObserver) that gives each chart its pixel width. Checked at 320, 390, 768, 1024, 1366, 1440, 1920 and 2560 px and at 200% zoom.

## 6. Chart spec table

All numbers come from the existing API, which uses Home's formulas. Units on every axis and tooltip. "Ghost" means the same metric for the previous period of equal length, lined up by day number (day 1 under day 1).

| # | Chart | Question it answers | Form | Data source | Encoding | Hover | States |
|---|---|---|---|---|---|---|---|
| 1 | Headline sentences | What happened? | 3 sentences, no numbers that the tiles or tree already show | KPI values now and previous | Scored rules: size of change × importance of metric. Ties and small moves give "held steady, within 2%" | none | "Not enough data for a comparison yet" |
| 2 | KPI tiles (4: GMV at MRP, Units sold, Discount, Weighted OSA) | How big? | Tile with sparkline | `home/cards/sales` and `home/cards/availability` for both ranges, sparklines from `trends/sales/<metric>` | Value with unit, arrow and sign, change. Sparkline 2px with ghost | Tile shows the previous value | Skeleton, "–" for no value |
| 3 | Net sales chart (opens from the Net sales box, open by default) | What shape did it have? | Line | `trends/sales/net_sales` now and previous | Daily thin `--chart-main-soft` 2px, 7-day average `--chart-main` 3px, ghost dashed 2px, high and low marked | Crosshair, tooltip with day, value, average, previous day value, change | Weekly and monthly: no average, ghost kept. Monthly gate message |
| 4 | Net sales tree | Which driver moved net sales? | Five boxes joined as a tree, click opens one full line chart | `trends/sales/` net_sales, cities_where_sold, aov, asp, atq | Each box: value, unit, change, small line with ghost. Orange lines to the boxes that moved net sales most. Open chart: that metric only, every day, ghost dashed, unit, dots, labels on high, low and last day | Click a box opens its chart under the tree, one at a time. Same box again or Close hides it. Hover a day on the open chart shows that day | Estimate tags on Orders, AOV, ATQ. Orders, AOV and ATQ charts show an average day at the top, with a note on why it differs from the box |
| 5 | Platform mix | Which platform sold the most? | 100% stacked area | `trends/sales/platform_mix` (unit share, Home's rule) | Platform colours, end labels in ink, 2px surface gaps | Tooltip with each share and the units behind it | One platform picked: its share of all platforms as a line, as Home does |
| 6 | Discount | Was discount unusual? | Lines with a band | `trends/sales/discount_pct` (combined from totals, and per platform) | Combined 3px orange, platforms 2px, band p25 to p75 of the shown days, marker on days above the band | Tooltip with each platform and the band | Fewer than 7 periods: no band, a note says why |
| 7 | Availability | Where was stock missing? | Heatmap (plain SVG) | Platforms: `trends/availability/<metric>`. Cities: needs a decision (below) | One hue scale with a legend, sticky row labels, hatched "no data" cells, a screen reader table | Cell tooltip with value, unit, city, platform, day | Switch OSA / OOS / Listing. Listing keeps its estimate note |
| 8 | Supply | Did we receive what we ordered? | Two lines with a shaded gap, fill rate line under | `trends/supply/units_ordered`, `units_received`, `grn_fill_rate_pct` | Ordered `--ink` 2px, received orange 2px, gap `--chart-loss`. Fill rate on its own small chart below (never a second axis) | Tooltip with ordered, received, gap, fill rate | Switch Zepto / Instamart / Both. Blinkit note kept |
| 9 | Movers | Which cities moved the most? | Dumbbell (plain SVG) | `home/city-table` for now and previous | Dot previous (ghost), dot now (good or bad colour), line between, value and change at the end. Top 8 risers, top 8 fallers, minimum net sales `MOVER_MIN_NET_SALES` | Row hover with both values. Click sets the City filter | Products switch needs a decision (below) |

Shared: one hover day across all time charts, Table toggle on every chart, Copy data (tab separated, with units), legend items toggle series, skeleton loading, empty and error states, reduced motion.

## 7. Decisions for Nikhil

1. **Keep the API as the source.** The brief says browser `HUFT_METRICS`. The app moved to the API on purpose. I suggest keeping the API and keeping the Trends equals Home tests.
2. **City heatmap.** Settled in version 2: dropped. Platform rows only.
3. **Product movers.** No endpoint gives product rows for two ranges. I suggest cities only for now.
4. **Supply gap.** Units lost counts closed POs only. The gap between ordered and received also includes POs still open. I suggest the shaded gap is labelled "not received yet or lost" and the units lost number sits in the tooltip.
5. **Quick periods change** from the Dec 15 pick (7, 30, 90 days, this month, all) to the brief's Last 7, 14, 30 and Custom, default 14.
6. **Rubik.** It loads from Google Fonts today. I suggest adding the free Rubik font files to `site/vendor/fonts/` instead, so it works offline and fits the brief's no CDN rule. The font looks exactly the same. This adds files to the repo, not a new library.
7. **Fill rate target.** The rulebook has a low fill rate rule (`lowFillRatePct`) but no target line. The rule is 85%, and the samples show it as a "Low below 85%" line. Keep it?
8. **What the AOV and ATQ boxes count.** The box divides the whole period's sales by selling cities counted once, so it is about 14 times a single day. I suggest keeping Home's figure in the box and showing the average day in the opened chart, as the samples do.
9. **Independent review agent** at the end, as the brief asks. It needs his yes.

## 8. What cannot run in the cloud

Playwright, axe-core and the screenshot checks need a browser, and the Chromium download is blocked here. They will be written and committed, and he runs them on his PC with one command (`python -m pytest tests/ui`). Everything else (API tests, rule engine tests, tree tests, unit tests) runs here.
