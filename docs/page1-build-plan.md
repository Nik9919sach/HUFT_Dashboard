# HUFT Page 1 build plan (for approval)

Branch: `test-v1`. Nothing below is built yet. Code starts only after Nikhil approves this plan.

## 1. What page 1 shows

One screen, top to bottom:

1. Header: HUFT logo, "HUFT quick commerce dashboard", short line under it.
2. Filter bar: From date, To date, Platform (multi select), City (multi select).
3. Top line, 8 cards: GMV at MRP, Net sales, Units sold, Discount %, AOV (estimate), ATQ (estimate), Share of HUFT units, Contribution to category.
4. Platform table: one row per platform (net sales, units, discount, ASP, share of units, category contribution).
5. City table, sorted by net sales (net sales, units, discount, units without discount, share of net sales).
6. Availability: weighted OSA, dark store listing.
7. Supply flow, PO to GRN: POs raised, units ordered, units dispatched, units received (GRN), GRN fill rate on closed POs, units lost, average days dispatch to GRN.

Every card and table reacts to every filter. Plain words only. Estimates are labelled.

Look and feel (from headsupfortails.com): orange `#FF6D1F` accent, `#FD8542` secondary, near black `#151515` text, white and `#F3F3F3` backgrounds, Rubik font, square corners, HUFT logo.

## 2. How it is built (free tools only)

- Python 3 with pandas (already installed) reads the raw files once and writes small summary files (JSON). No server, no database, no Docker.
- The page is plain HTML, CSS and JavaScript, plus Chart.js saved locally. It loads the small summary files and recalculates when a filter changes. It never loads the 100 MB of raw data.
- Summary grain: date x platform x city, with only additive columns (GMV, net sales, units, units without discount, OSA weight, listing, category size). Ratios are always worked out from totals after filtering, never averaged. This is rule 6 and it is how the 270 unique city count and the 19.9% discount come out right.
- Supply summary grain: date x platform x warehouse city, built from the PO and GRN files (plus the indent file for dispatch), HUFT products only.

Folder layout:

```
data/                 raw files (ignored by Git)
docs/                 plan, meeting notes, decks
pipeline/             build_summaries.py, formulas.py
site/                 index.html, app.js, styles.css, summaries/*.json
tests/golden/         frozen check numbers (never edited after approval)
tests/                unit tests, check test, filter tests, speed test
```

## 3. Metric rules (from the rulebook and the final Excel)

| Metric | Rule |
|---|---|
| GMV at MRP | Sum of Offtake (MRP) |
| Net sales | Sum of Offtake (SP) |
| Discount % | 1 minus net sales over GMV, from totals |
| Units sold | Sum of Offtake (Qty) |
| Units without discount (estimate, in tables) | Sum of units x (1 minus row discount) |
| ASP (in tables) | Net sales over units |
| Cities where sold | Count of unique cities with at least 1 unit. A city on two platforms counts once |
| ATQ (estimate) | Units over cities where sold |
| AOV (estimate) | Net sales over cities where sold |
| Share of HUFT units | Units in the filter over all HUFT units on the same platforms (all cities). Platform table: each platform's share of the total |
| Contribution to category | HUFT net sales over Gobble Cube category size (SP), same platform, city and date. Cities above 100% are flagged |
| Weighted OSA | Gobble Cube OSA weighted by units sold |
| Dark store listing | Average across selling cities, as in the Excel |
| POs raised, units ordered, dispatched, GRN | Counts and sums on PO, indent and GRN files, HUFT products only |
| GRN fill rate | Units received over units dispatched on closed POs |
| Days dispatch to GRN | GRN date minus invoice date, average |

The exact OSA, listing and supply formulas are copied from the cell formulas in `HUFT_SKUJurney_Dashboard_Final.xlsx` in the first build step, so the page follows the Excel.

## 4. Tests first

Written before the code they test:

1. One unit test per formula in section 3, on tiny hand-made tables.
2. Check test: the 1 Oct numbers for Blinkit, Zepto, Instamart and all platforms (units, net sales, cities from the Excel totals sheet, plus GMV, discount, ASP, ATQ, units without discount from CLAUDE.md section 7), matched to the rupee and the unit.
3. Filter tests: one platform, two platforms, one city, many cities, all cities. All platforms city count stays 270. Discount is not an average.
4. Data rule tests: only HUFT products remain (68,535 rows of 534,113), and no customer level column reaches the summary files.
5. Speed test on the full day: build time, page load time, filter response time. Timings go to Nikhil.

Frozen in `tests/golden/`: the section 7 table now. The new metrics (AOV, share, contribution, OSA, listing, supply) have no approved numbers yet. The pipeline will compute them, Nikhil checks them against the Excel logic, and only then are they frozen.

## 5. Build order

1. Set up folders, move raw files into `data/`, add `.gitignore` entries. Commit.
2. Write the tests and golden file for the top line. They fail.
3. Write the loader (stack four offtake files, HUFT filter, drop customer columns) and the formulas until the tests pass.
4. Build the summary files and the page shell with filters, cards and both tables.
5. Add availability and supply flow, with their tests.
6. Apply the HUFT brand look.
7. Run the speed test and report the timings.
8. Nikhil reviews the structure. Fix structure first, polish second. Then Akash sir, then Kshitij.

## 6. Decisions I made, change any you disagree with

- All three platforms for supply. If Blinkit supply data fails a check, Zepto and Instamart ship first.
- Share of HUFT units is per platform and per city, as in the table above.
- Supply flow follows the PO date. Sales follow the offtake date, which is 1 Oct only. The page says so.
- Gobble Cube category share above 100% is flagged, not capped silently.
- Files are masked, so HUFT rows in the PO and GRN files are picked by vendor and product match. I will confirm the match with Nikhil before using it.
- ASP, units without discount and cities where sold move from cards into the tables.
- The rulebook doc and CLAUDE.md still list the old eight cards. I will update them after approval, as you said it is not urgent.

## 7. Not in this plan

SKU level view, PO forecasting (page 2), alerts (page 3), trend graphs over time (blocked until two or more weeks of data arrive), user login.
