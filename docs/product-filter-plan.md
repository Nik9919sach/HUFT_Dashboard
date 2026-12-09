# Product filter plan (for approval)

Branch: `test-v1`. Nothing below is built yet. Code starts only after Nikhil approves this plan, and the tests are written before the code.

Source: Kshitij's review on 6 Dec 2026. He wants to drill down by product: brand, category, and the variants inside each brand. Mock-up to look at: `site/mockups/product-filter.html`.

## 1. What the user sees

One change to the page: three new filters in the existing filter bar, plus one line of text that says what the page is showing. Everything else on the page stays as it is.

### Filters

A second row in the filter card, under Date, Platform, Region, State and City:

| Filter | Options | Default |
|---|---|---|
| Brand | Brands that sold in the loaded days | All brands |
| Category | Categories of the brands ticked above | All categories |
| Variant | Variants of the brands and categories ticked above | All variants |

- Each one is the same dropdown the page already uses for State and City: a small panel with a search box, Select all, Clear and tick boxes. No new kind of component, and no big panel over the page.
- They narrow each other the way Region, State and City do today. Untick a brand and its categories and variants leave the other two lists.
- A dropdown shows only a short label: "All brands", one name, or a count such as "3 categories". It never lists every tick.
- Pick at least one in each, or the page shows the same "Pick at least one..." message it shows today.
- Category names carry a small icon in the Category list only. The icon map lives in `site/category-icons.js`. The map itself is not shown anywhere on the dashboard.

### Info line

The line that already sits under the filters ("Showing ...") gets one plain sentence added, only when a product filter is narrowed:

- Brand narrowed only: "Showing data for brand KAGEN NATIT."
- Brand and category narrowed: "Showing data for brand KAGEN NATIT and categories Dog Treats and Dog Shampoos."
- Variants are mentioned only when variants are picked: "... and 3 variants."
- More than 3 names turn into a count ("5 categories"), the same rule the line uses for states and cities.
- Nothing narrowed: nothing is added.
- The same text goes into the small bar that appears when the page is scrolled.

Picked options do not appear as chips or tags anywhere.

### What does not change

No new cards, tables, charts, tabs or sections. The eight cards, availability cards, platform table, city table, charts, insights and pop-ups all recalculate for the product filter, as they do for City today. The only added text elsewhere is in Supply (section 2, rule 6).

## 2. How the numbers behave

1. A product is in the page when its brand, category and variant are all ticked and its platform is picked.
2. Every ratio is still worked out from totals after filtering (discount, ASP, ATQ, units without discount, OSA). Never averaged.
3. Cities where sold counts unique cities that sold at least 1 unit of the picked products. A city on two platforms counts once.
4. Share of HUFT units: picked units over all HUFT units on the same platforms and dates. The product filter does not change the base, just as the city filter does not today.
5. Contribution to category: net sales of the picked products over the category size (SP) of the categories those products sold in, for the same platform, city and date. For a single brand that reads as the brand's share of its categories. Cities above 100% are flagged as now. This is a new reading of the rule, so it needs a check against the rulebook (question 2 below).
6. Supply (PO to GRN) cannot follow the product filter. The PO and GRN files carry only the platform's own product code, and nothing in our files links that code to a brand or category. Supply keeps showing all products, and one line under the Supply heading says so while a product filter is narrowed. A product map from HUFT would fix this (page 2 needs it anyway).
7. Variants are per platform. Each platform gives the same pack its own product ID and no product name appears on two platforms, so a variant is one platform's listing. The Variant list shows the platform logo so two entries are not confused.
8. Zero-sale rows: a brand in the product master that sold nothing in the loaded days (today: Kivut Ruboti) does not appear in the Brand list.

Check numbers for 1 Oct stay as they are in CLAUDE.md section 7. With every product ticked the page must give exactly those numbers.

## 3. Data and files

### Why the summaries change

The summaries today have one row per date x platform x city, with no product. A product filter needs the product inside the summary. Sizes on 1 Oct 2026 (HUFT rows only):

| Grain | Rows per day | Used for |
|---|---|---|
| date x platform x city (today) | 354 | current page |
| date x platform x city x variant, sold rows only | 3,922 | sales, units, discount, OSA |
| date x platform x city x brand x category, every row with a listing value | 10,765 | dark store listing (see below) |

### Files the page loads

1. `sales.json`, rebuilt at the variant grain (sold rows only). Columns stay additive: GMV, net sales, units, units without discount, OSA x units, OSA units. Platform, city and variant are stored as numbers pointing into small lists so the file stays light. Brand and category are looked up from the variant, so brand and category totals are sums in the browser.
2. `products.json`, new: one row per variant with platform, product ID, brand, category, variant name and pack size. Built from `QC_Product_Master.csv`, HUFT products only. Variant name is the title with the brand name removed. The category comes from the offtake files, because the product master has none.
3. `listing.json`, new: dark store listing sums and counts at the brand x category grain, including rows where nothing sold (the Excel averages over every row, see `formulas.dark_store_listing`).
4. `category_size.json`, new: category size (SP) per date x platform x city x category. The page adds a size only for combinations where the picked products sold, which keeps the "only categories HUFT sold in" rule.

`supply.json` and `geo.json` do not change.

### Size and speed

Estimates, to be proved by the stress test before the page is approved:

| Days | `sales.json` rows | `sales.json` (estimate) | `listing.json` rows | `listing.json` (estimate) | Redraw after a filter change (estimate) |
|---|---|---|---|---|---|
| 1 | 3,922 | about 0.2 MB | 10,765 | about 0.3 MB | under 10 ms |
| 30 | about 1.2 lakh | about 5 MB | about 3.2 lakh | about 8 MB | under 100 ms |

File sizes are before compression. Hosting normally compresses JSON to a quarter of that or less, but this has not been measured yet.

Target: page ready in under 1 second on the 30 day file, redraw under 100 ms. If either is missed, the fallback is to load the listing file only when the Availability section is on screen, and to split the sales file into a brand x category file that always loads and a variant file that loads the first time someone opens the Variant dropdown. That costs more code, so it is only used if the numbers force it. The listing file is the heavy one, which is another reason for question 1.

## 4. Code changes

| File | Change |
|---|---|
| `pipeline/load.py` | Keep brand, product title and pack size from the product master for HUFT products. Customer level columns stay dropped. |
| `pipeline/products.py` (new) | Build the variant list and variant names. |
| `pipeline/summaries.py` | Sales summary at the variant grain, listing summary, category size summary. |
| `pipeline/build.py` | Write the four files above. |
| `pipeline/formulas.py` | Nothing new. Every ratio already works from totals. |
| `site/metrics.js` | `applyFilters` gets `variants` (a set of picked variants). Brand and category filters are turned into that set. Contribution to category and listing use the new files. |
| `site/app.js` | Three dropdowns built with the existing `buildMulti`, cascading like State and City. Info sentence added to `summaryParts` and the mini bar. Supply note. |
| `site/index.html` | Second row in the filter card, one block of markup per dropdown, using the existing `.multi` markup. |
| `site/styles.css` | Nothing, or a few lines for the Category icon in the list. |
| `site/category-icons.js` | Already written. Loaded by the page for the Category list only. |

## 5. Tests first

Written and failing before any code. The frozen files in `tests/golden/` are not touched.

1. `test_products.py`: the product master joins to the offtake rows on platform and product ID, with no row lost or doubled. Every sold HUFT row has a brand and a category. Variant names strip the brand name, including titles with no brand name in them.
2. `test_summaries.py`: the variant summary adds up to the 1 Oct check numbers (53,83,751 GMV, 43,11,630 net sales, 22,586 units, 17,942 units without discount). Summing variants by brand gives the brand totals from the raw rows. Same by category.
3. `test_filters.py`: for each brand, each category and a handful of variants, the page metrics equal the metrics worked out straight from the raw rows. A city on two platforms counts once. Discount for a mix of products is worked out from totals.
4. `test_check_numbers.py`: with all products ticked, all four platform rows of the check table still match to the rupee and to the unit.
5. Contribution and listing tests for the rules in section 2.
6. Dropdown behaviour test (cascade, Select all, Clear, search, label text, info sentence wording for 1, 2 and more than 3 names, no mention of variants unless picked).
7. Speed test on the 7 and 30 day stress files, added to `docs/speed-report.md`.

## 6. Build order

1. Write the tests in section 5 and see them fail.
2. Pipeline: product list, variant summary, listing file, category size file.
3. `metrics.js` filter and rules, until the metric tests pass.
4. Filter row and info sentence in the page.
5. Supply note.
6. Stress test and timings, reported to Nikhil.
7. Show the page to Nikhil. Akash sir, then Kshitij.

## 7. Questions to settle before building

1. Dark store listing when single variants are picked. The listing average includes rows where nothing sold, and that detail exists only down to brand x category in the file sizes above. Options: (a) for variant picks, average over the cities where the picked variants sold and tag the card "estimate" (my pick); (b) hide the listing card while variants are picked; (c) carry listing at variant level, which is about 55,000 rows a day and too heavy. A further option is to drop the listing file and use (a) for every product pick, which removes the heaviest file but makes listing an estimate everywhere.
2. Contribution to category for a brand or variant pick (rule 5). Is the brand's share of its categories the right reading, or should it show only for all products?
3. Category icons: are the small icons in the Category list wanted, or should the dashboard have no icons at all?
4. Supply note: one line under the Supply heading when a product filter is narrowed. Is that acceptable, or should Supply be greyed out?
5. Multi-day data is still pending from HUFT. The stress test copies 1 Oct with shifted dates, so the real variant counts per day may differ.

## 8. Not in this change

Availability at brand, category and variant level as separate views, the forecast rework, the Google Drive settings section, and any look and feel changes.
