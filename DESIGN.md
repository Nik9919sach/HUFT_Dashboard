# DESIGN.md: HUFT dashboard look

This file holds the look of the HUFT dashboard. Every page uses these tokens by name, never raw hex. It refines the look Home already has (Rubik, HUFT orange, near black ink, warm off-white page) and adds a dark theme and a set of chart tokens for the new Trends page.

Written 18 Dec 2026 for the Trends redesign. Status: proposal, waiting for Nikhil's approval. Nothing in `site/` uses the dark theme or the chart tokens yet.

## Where the direction comes from

- The brand: headsupfortails.com uses near black, white and an orange close to `#ff6d1f`, with Rubik. Home already follows it.
- The users: an ops person doing a morning check on a laptop, and a review on a shared screen or projector with Kshitij or Akash sir. So the page has to read fast, from far away, in a bright room.
- UXKIN (the library of real design systems) did not connect in this session, so this direction is not based on UXKIN examples. It is based on the brand, the current Home page and the rules below.

## 1. Colour

### Surfaces, ink and lines

| Token | Light | Dark | Role |
|---|---|---|---|
| `--page-bg` | `#f5f4f1` | `#121110` | Page behind the cards |
| `--surface` | `#ffffff` | `#1c1b19` | Cards, chart panels, menus |
| `--surface-2` | `#faf9f7` | `#24221f` | Table header, quiet panel inside a card, hover wash |
| `--ink` | `#151515` | `#f2f0ec` | Headings, numbers, body text |
| `--text-2` | `#5c5c5c` | `#a8a49c` | Subtitles, labels, legend text |
| `--text-3` | `#6f6b66` | `#8c877f` | Axis ticks, footnotes, small notes |
| `--line` | `#ebe9e5` | `#2c2a27` | Card borders, dividers, chart gridlines |
| `--line-strong` | `#d6d3cd` | `#4a4743` | Input borders, chart baseline and axis |
| `--focus` | `#151515` | `#f2f0ec` | 2px focus ring, with a 2px `--surface` gap |

`--text-3` changes from today's `#8a8a8a` to `#6f6b66`. The old grey is 3.4:1 on white, which fails small text. The new one is 5.3:1 on white and 4.8:1 on the page colour.

### Brand

| Token | Light | Dark | Role |
|---|---|---|---|
| `--orange` | `#ff6d1f` | `#ff7a33` | Primary buttons, the picked quick period, the active tab underline. Text on it is `--ink` (6.5:1) |
| `--orange-text` | `#c2460a` | `#ff8a4c` | Orange words and links on a surface (5.0:1 light, 7.3:1 dark) |
| `--orange-tint` | `#fff2ea` | `#2e1d12` | Picked row, highlighted chart card after a KPI click |

One brand colour only. There is no second accent.

### Status

| Token | Light | Dark | Role |
|---|---|---|---|
| `--good` | `#0b7a52` | `#4fc08f` | A change that is good (net sales up). Always with an arrow and a sign |
| `--bad` | `#c43a2f` | `#f2726a` | A change that is bad (OSA down). Always with an arrow and a sign |
| `--neutral-change` | `--text-2` | `--text-2` | Discount change and mix change, which are neither good nor bad |
| `--estimate` | `--text-3` on `--surface-2` | same | The "estimate" tag |

Status colours never carry meaning alone. A change always shows an arrow (up or down) and a sign (+ or −).

### Platform colours (kept from Home, dark steps added)

| Token | Light | Dark | Role |
|---|---|---|---|
| `--p-blinkit` | `#0f8a5f` | `#1f9a6c` | Blinkit in every chart and legend |
| `--p-zepto` | `#6b3fd4` | `#9a7bf0` | Zepto |
| `--p-instamart` | `#e5487f` | `#ec5c8e` | Instamart |
| `--p-all` | `#2b2b2b` | `#d8d4cc` | All platforms together, when it shows beside the three |

Colour follows the platform, never its rank. Picking only Zepto never repaints Zepto.

## 2. Chart tokens

| Token | Light | Dark | Role |
|---|---|---|---|
| `--chart-main` | `#e0560e` | `#f06a24` | The one main series: the 7-day average, combined discount, net sales in the drivers chart. 3.8:1 light, 5.6:1 dark |
| `--chart-main-soft` | `#f4a27a` | `#9c4a22` | The thin daily line under the average. It is context, so it may sit under 3:1. The thick average line carries the reading |
| `--chart-ghost` | `#8f8a83` | `#6e6a64` | The previous period, dashed 2px. 3.4:1 light, 3.2:1 dark |
| `--chart-band` | `#e0560e` at 10% | `#f06a24` at 16% | The "usual range" band on the discount chart |
| `--chart-loss` | `#c43a2f` at 14% | `#f2726a` at 20% | The shaded gap between ordered and received |
| `--chart-grid` | `--line` | `--line` | Gridlines, hairline 1px, horizontal only |
| `--chart-axis` | `--line-strong` | `--line-strong` | Baseline and the reference line at 100 |
| `--chart-tick` | `--text-3` | `--text-3` | Axis tick text, 12px |
| `--chart-highlight` | `--orange-tint` | `--orange-tint` | Card wash for two seconds after a KPI tile click |
| `--chart-cross` | `--ink` at 35% | `--ink` at 35% | The shared hover line across charts |

### Drivers chart series (indexed to 100)

| Token | Light | Dark | Series |
|---|---|---|---|
| `--d-net` | `#e0560e` | `#f06a24` | Net sales (the result, drawn 3px) |
| `--d-orders` | `#2f6fdb` | `#5b93f0` | Orders (estimate) |
| `--d-aov` | `#008f8a` | `#1fb0ad` | AOV (estimate) |
| `--d-asp` | `#b07c0a` | `#c08c12` | ASP |
| `--d-atq` | `#7a5af0` | `#9a85f2` | ATQ (estimate) |

ATQ violet sits near Zepto violet. They never share a chart, and every driver line carries its name at the line end, so the name, not the colour, tells them apart.

### Heatmap scale (one hue, light to dark)

Higher value is darker. The legend says what higher means for each metric (OSA higher is better, OOS higher is worse), so the scale stays one hue and never turns into a rainbow.

| Step | Light | Dark |
|---|---|---|
| 1 (lowest) | `#e6f0fd` | `#1b2635` |
| 2 | `#b6d5f8` | `#1f3a5e` |
| 3 | `#84b9f3` | `#1f5291` |
| 4 | `#519ced` | `#2f6fd0` |
| 5 | `#257de0` | `#4f8fe6` |
| 6 | `#1b64be` | `#7aaef0` |
| 7 (highest) | `#0e3d7e` | `#b2d2f8` |
| No data | `--surface-2` with a 45° hatch | same |

Blue is used so the heatmap never reads as "HUFT orange means good". Cell text uses `--ink` on steps 1 to 3 and `#ffffff` on 4 to 7 in light. In dark it is `#f2f0ec` on 1 to 4 and `#121110` on 5 to 7.

### Checks that were run

Run with the dataviz validator (`validate_palette.js`), 18 Dec 2026.

| Set | Mode and surface | Result |
|---|---|---|
| Platforms, all pairs | light on `#ffffff` | All pass. Worst colour-blind gap 8.7 (Instamart and Blinkit), worst normal gap 27.6. All 3:1 or more |
| Platforms, adjacent (stacked area order) | dark on `#1c1b19` | All pass. Worst colour-blind gap 15.1 |
| Platforms, all pairs | dark on `#1c1b19` | Pass with a warning. Instamart and Blinkit gap 7.3 for red-green colour blindness. That is allowed only with a second cue, so every platform line and area carries its name |
| Drivers, adjacent | light on `#ffffff` | All pass. Worst colour-blind gap 13.1, worst normal gap 17.4, all 3:1 or more |
| Drivers, adjacent | dark on `#1c1b19` | All pass |

Contrast of single colours (WCAG ratio): ghost 3.4 light and 3.2 dark, main line 3.8 light and 5.6 dark, axis ticks 5.3 light and 4.8 dark, `--good` 5.4 light and 7.6 dark, `--bad` 5.3 light and 6.1 dark.

## 3. Type

One family: Rubik, weights 400, 500 and 600. Figures in tables and on axes use `font-variant-numeric: tabular-nums`. Big standalone numbers keep proportional figures.

Today Rubik loads from Google Fonts, so a PC without internet and the single-file copy fall back to the system font. The plan is to add the Rubik woff2 files (free, Open Font License) to `site/vendor/fonts/` with an `@font-face`, so the look is the same everywhere and no CDN is used.

| Token | Size / line height | Weight | Use |
|---|---|---|---|
| `--t-hero` | `clamp(28px, 2.2vw + 12px, 40px)` / 1.1 | 600 | Hero chart's period total |
| `--t-kpi` | `clamp(22px, 1.2vw + 12px, 28px)` / 1.15 | 600 | KPI tile value |
| `--t-h1` | 22px / 1.25 | 600 | Page title |
| `--t-h2` | 17px / 1.3 | 600 | Chart card title |
| `--t-body` | 14px / 1.45 | 400 | Headline sentences, subtitles, table text |
| `--t-small` | 13px / 1.4 | 400 | Legends, tooltips, tile labels |
| `--t-tick` | 12px / 1.3 | 400 | Axis ticks, footnotes. The smallest size on the page, for the projector |

Words in sentence case. No all caps labels.

## 4. Spacing, shape and depth

- Spacing scale (4 based): 4, 8, 12, 16, 24, 32, 48.
- Gap between chart cards: 16px. Card padding: 20px (16px under 600px wide).
- Content width: fluid, max 1760px. Side margin `clamp(12px, 2vw, 32px)`.
- Radius: `--radius-s` 6px (buttons, chips, inputs), `--radius` 10px (cards), `--radius-pill` 999px (segmented controls).
- Shadow: `--shadow` for cards at rest, `--shadow-lift` for menus and the tooltip only. Light values are today's. In dark both shadows are off and cards use a 1px `--line` border instead.

## 5. Chart marks

- Lines 2px. The main series 3px. Nothing under 2px, so lines read on a projector.
- Markers 8px with a 2px `--surface` ring. Shown only on hover, on the highest and lowest day, and on discount days above the usual range.
- Gridlines horizontal only, hairline. No vertical gridlines.
- Direct labels at line ends when there are four lines or fewer. A legend as well when there are two or more series, and each legend item turns its series on and off.
- Numbers on the chart only for the highest day, the lowest day and the latest value. Never on every point.
- One y axis per chart. Never two.
- No bars of any kind. No donut or pie. Dumbbells are allowed.
- Motion: a line draws once on first load (300ms). Nothing moves after that except on hover or click. `prefers-reduced-motion` turns the draw off.

## 6. Components

- **Segmented control** (grain, quick periods, theme, metric switch): `--surface` track with a 1px `--line` border, the picked item `--orange` with `--ink` text, 36px tall (44px on touch), keyboard arrows move the pick.
- **Switch** (compare with previous period): 36 by 20, on is `--orange`.
- **KPI tile**: label (`--t-small`, `--text-2`), value (`--t-kpi`), change line (arrow, sign, percent, "vs previous 14 days"), sparkline 2px in `--chart-main` with the ghost behind it. The whole tile is a button with a visible focus ring.
- **Chart card**: title (`--t-h2`), one line subtitle that says what to look at, tools at the top right (Table, Copy data), plot, legend under the plot, footnote. States: skeleton (grey blocks the shape of the chart, no spinner), empty ("No sales for these filters. Try more cities or a longer period."), error ("This chart didn't load. Retry").
- **Tooltip**: `--surface`, `--shadow-lift`, 13px, the date first, then one row per series with its colour key and value with unit, then the change against the ghost.
- **Estimate tag**: small pill, `--t-tick`, `--text-3` on `--surface-2`, the word "estimate". Kept on Orders, AOV, ATQ, HUFT category share and units sold without discount.
- **Buttons**: primary (`--orange`, `--ink` text), secondary (`--surface`, `--line-strong` border), quiet (text only, `--orange-text`). Hover darkens by one step, focus shows the ring, disabled is 40% opacity with no hover.

## 7. Icons and images

The line icon set Home already uses (stroke 1.75px, `currentColor`). Platform logos stay as Home has them. No photos or illustrations on Trends.

## 8. Dark theme

- Picked with a toggle in the page header: Light, Dark, System. Saved in `localStorage` key `huft-theme` inside try and catch. System follows `prefers-color-scheme`.
- Set as `data-theme="light"` or `"dark"` on `<html>`. The dark values sit under both the media query and the attribute, so the toggle wins both ways.
- Every token above has its own dark step. Nothing is an automatic flip.
- Home gets the dark theme only from the shared tokens. Its layout does not change.

## 9. Mapping to code (plan only, not built yet)

All tokens become CSS variables in `site/styles.css` `:root`, with a `[data-theme="dark"]` block and a matching `@media (prefers-color-scheme: dark)` block. Today's names (`--orange`, `--ink`, `--line`, `--page-bg`) keep their names, so Home keeps working. React chart code reads colours with `getComputedStyle` once per theme change, so no hex lives in JavaScript.
