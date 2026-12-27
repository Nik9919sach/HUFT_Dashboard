# CLAUDE.md: HUFT Quick Commerce Dashboard (Altera Live Project)

Read this file fully before you write any code. It explains what we are building, how to build it step by step, which data files to use, and where the full business rules live. It does not repeat every business rule. The rulebook doc is the source for those.

Last updated: 25 Dec 2026.

## 1. What we are building

Heads Up For Tails (HUFT) sells pet food on Blinkit, Zepto and Instamart. Each platform sends daily files. The team currently works in Excel. The client wants one live dashboard that replaces the Excel work and handles lakhs of daily rows without errors.

We build it in steps. Each step is one page. A page goes to Akash sir first, then to the client (Kshitij). The next page starts only after the current one is approved.

- Page 1 (now): HUFT brand view of quick commerce sales. Eight top line metrics, three filters, two tables.
- Page 2 (later): PO forecasting. Starts after page 1 is approved.
- Page 3 (later): automated RCA and alerts. Parked for now.

Project end: 30 Dec 2026.

## 2. People

- Nikhil Sachdeva: builder and owner of the dashboard inputs.
- Soham and Shubh: team members for review and testing.
- Akash sir: Altera mentor. Final sign off on the structure of each page.
- Kshitij: HUFT client. Approved the earlier Excel dashboard (22 Nov 2026).

## 3. Where the business rules live

The full business rules, formulas and the six-step Excel rulebook are in the project doc:

- Doc name: HUFT Page 1 Dashboard Inputs
- Link: https://claude.ai/artifact/GMEn7SBhdkrognPj3UbBb3

Read that doc before you write any calculation. If a rule in this file and the doc disagree, the doc wins. Tell Nikhil about the mismatch.

Also read the plan doc: HUFT Quick Commerce Dashboard Plan v2 (updated version, 30 Nov 2026). It holds the page order and the working rules.

## 4. Ground rules

1. Zero spend. Use free tools only.
2. The dashboard is internal, for up to 150 users.
3. Every number on page 1 must match the check numbers in section 7.
4. Discount is always a percentage. Never show discount value.
5. GMV is always at MRP.
6. Platform discount for all platforms comes from totals, never from averaging.
7. Drop customer level columns when loading data.
8. Keep HUFT products only. Use the product master to filter.
9. Do not edit the frozen test files in the tests folder.
10. Show a plan first, then build after Nikhil approves it. Write tests before code.

## 5. Page 1 in brief

### Filters (one bar at the top, applies to everything on the page)

- Date: one day for now (only 1 Oct 2026 is in the data). Becomes a date range later.
- City: all cities by default, or pick one or more.
- Platform: Blinkit, Zepto, Instamart. Multi select. One picked shows that platform. All picked shows the combined HUFT view.

### Layout (structure only, design comes later)

- Filter bar at the top.
- Eight metric cards.
- A platform table with one row per platform.
- A city table sorted by net sales.

### Metrics on page 1

| Metric | Unit |
|---|---|
| GMV at MRP | INR |
| Net sales | INR |
| Discount | % |
| Units sold | Units |
| Units sold without discount | Units |
| ASP | INR per unit |
| Cities where sold | Number of cities |
| Average transaction quantity | Units per selling city |

No metric carries an estimate tag: the client confirmed them (22 Dec 2026). The formulas for every metric are in the rulebook doc.

## 6. Files to use

Download these files from the HUFT Live Project in claude.ai and put them in a folder called `data/` inside your Claude Code project.

### The client's final format (25 Dec 2026)

The client sends 11 files a day (the scorecard once a week). Ten are the supply files below, unchanged.
The sales side is one file, `QC Category Offtake & Share - All Platforms.csv`: every platform and brand,
534,113 rows and about 110 MB on 1 Oct. It holds every column of the four old offtake files plus
Product Title, Grammage, Brand, Item ID (old product master), Est. Category Size and Est. Category Size (SP)
(old category size file) and State (old city and state list). A row with an Item ID is HUFT's own product.
The numbers keep full decimals (the old files were rounded to 2). Code: `pipeline/client_format.py`.
The engine splits it on arrival (`engine/loader.py`); a data folder holding it is read directly too.

The old layout below still works until testing ends (Nikhil, 25 Dec 2026), then it goes.

### Needed for page 1 (old layout)

| File | Purpose |
|---|---|
| QC_Offtake_Fact_Blinkit_Dog.csv | Blinkit sales, dog food |
| QC_Offtake_Fact_Blinkit_Cat_and_Other.csv | Blinkit sales, cat and other |
| QC_Offtake_Fact_Zepto.csv | Zepto sales |
| QC_Offtake_Fact_Instamart.csv | Instamart sales |
| QC_Product_Master.csv | Tells us which products are HUFT's own |

The four offtake files have the same columns. They stack into one table. Today they hold 534,113 rows, of which 68,535 are HUFT products.

### Needed to check the numbers

| File | Purpose |
|---|---|
| HUFT_Data_Pack.xlsx | Likely holds the approved totals. Confirm which sheet has the HUFT totals before you use it as the reference |
| HUFT_SKUJurney_Dashboard.xlsx | The 5 SKU dashboard. Use it to check how the approved Excel handled cities and platforms. Confirm with Nikhil first |

### Needed for later pages (do not load for page 1)

| File | Purpose | Page |
|---|---|---|
| QC_City_State_Master.csv | State and city lookup | Later (state filter) |
| QC_Category_Size.csv | Category size for brand share | Later |
| QC_Offtake_Fact_Blinkit_Dog and other offtake files | Already used above | Page 1 |
| Zepto PO Dump, Instamart PO Dump, Blinkit PO Dump | PO data | Page 2 |
| Zepto GRN Dump, Instamart GRN Dump | Received stock | Page 2 and 3 |
| Zepto Inventory Dump, Instamart Inventory Dump | Stock on hand | Page 2 and 3 |
| Blinkit PO Fill Rate Scorecard (19 Oct, 26 Oct) | Fill rate | Page 2 and 3 |
| B2B Indent Fill Rate - All Platforms.xlsx | Indent and fill rate | Page 2 and 3 |
| HUFT_Warehouse_City_Map.xlsx | Warehouse to city map | Page 2 |
| HUFT_Product_Journey_QComm_v1.xlsx | Product journey from PO to sale | Page 2 and 3 |
| HUFT_Two_SKU_Final.xlsx, HUFT_Data_Understanding_Pack.xlsx, HUFT_Data_Understanding_Pack 1.xlsx | Background for the data mapping | Reference only |
| Blinkit_PO_Forecast_Pilot_v2.xlsx, Blinkit_PO_Forecast_Ghaziabad_Confirmed.xlsx | Blinkit forecast pilot | Page 2 |
| Blinkit_PO_Forecasting_OnePage_Flow_and_Brief.docx | One page brief for the forecast | Page 2 |

### Reference only (read, do not load into the app)

- Huft_lp_problemstatement.pdf: the client's original brief.
- HUFT Quick Commerce Dashboard Plan v2 (the updated version from 30 Nov).
- Meeting notes (in the project): MoM with Akash sir (8 Oct, 16 Nov, 30 Nov) and MoM with Kshitij (22 Nov). Read these for context.

Also keep the meeting notes and decks as reference files in `docs/`.

### Important about file size

The Gobble Cube offtake files are large (about 100 MB in total for one day). Keep them out of Git. Add `data/` to `.gitignore`.

## 7. Check numbers for 1 Oct 2026 (all cities, all platforms)

Every card must match these numbers. The tests use this table.

| Platform | GMV at MRP (INR) | Net sales (INR) | Discount (%) | Units sold | Units without discount | ASP (INR per unit) | Cities where sold | ATQ (units per city) |
|---|---|---|---|---|---|---|---|---|
| Blinkit | 43,55,961 | 34,68,249 | 20.4 | 18,315 | 14,394 | 189 | 267 | 68.6 |
| Zepto | 6,68,883 | 5,20,313 | 22.2 | 2,978 | 2,365 | 175 | 39 | 76.4 |
| Instamart | 3,58,907 | 3,23,068 | 10.0 | 1,293 | 1,183 | 250 | 48 | 26.9 |
| All platforms | 53,83,751 | 43,11,630 | 19.9 | 22,586 | 17,942 | 191 | 270 | 83.7 |

Notes:
- Zepto net sales is 5,20,313 on the client's final file (full decimals, Nikhil's pick on 25 Dec 2026). The old four offtake files, rounded to 2 decimals, give 5,20,314.
- Zepto and Instamart units and net sales match the HUFT totals sheet in the approved Excel.
- All platforms city count is 270, not the sum of the three. A city selling on two platforms counts once.
- All platforms discount is worked out from totals, not averaged.

## 8. How to build page 1 (step by step)

1. Set up the project. Create a single-page web app with a static front end. No backend, no database server, no Docker for this stage.
2. Write the plan. Claude Code shows Nikhil a plan for the page before it writes code.
3. Load the five data files from `data/`. Stack the four offtake files into one table. Filter to HUFT products using the product master. Drop customer level columns.
4. Write the calculations for the eight metrics using the rulebook doc. Write one unit test per formula first.
5. Write the check test. It compares every card with section 7 to the rupee and to the unit. Freeze the 1 Oct files and these numbers in a `tests/golden/` folder. Claude Code must not change them.
6. Build the filter bar, the eight cards, the platform table and the city table. Every card and table updates when a filter changes.
7. Test speed on the full daily data. Report the timings to Nikhil.
8. Show the page to Nikhil. Fix the structure first, and polish the look after the structure is approved.
9. Only after Akash sir and Kshitij approve page 1, start page 2 with the same steps.

## 9. Open questions (resolve during the build)

1. Akash sir's list has EMA. We have not matched it to any field. What does it stand for?
2. Akash sir's list has unit sell quantity. Is it units sold, or HUFT's share of category units?
3. Akash sir's list has SP. Is it covered by net sales at SP, or should we show the average listed selling price?
4. Who owns the rulebook and the dashboard inputs?
5. Who requests the Blinkit dark store mapping and promo data from HUFT?
6. Blinkit promo debit report is pending from Kshitij. Until it arrives, units without discount is an estimate for Blinkit too.
7. Gobble Cube data: only 1 Oct is in the data. Two or more weeks were requested and are still pending. The scale test is blocked until then.

## 9b. Rules checked against the Excel (22 Dec 2026)

Checked on the real 1 Oct files against HUFT_SKUJurney_Dashboard.xlsx, 5 SKUs, Zepto and Instamart. Nikhil picked the Excel way for these:

- Share of HUFT units: picked units over all HUFT units on the same platforms, dates and cities (all products).
- Contribution to category: category size of every city and category where the picked products are listed, sold or not.
- Dark store listing for picked single SKUs: the SKU's own listing in every listed city, sold or not. fact_sales keeps a row for every listed city for this.
- Days dispatch to GRN: averaged over every PO line that has both dates, 0 days too.
- Units without discount keeps the dashboard rule (a blank weighted discount uses the row's own discount), because the approved check numbers in section 7 use it.

## 9c. Blinkit supply and stock (27 Dec 2026)

Nikhil's picks on the Blinkit supply plan: 1b 2a 3a 4a.

- Blinkit joins the PO to GRN flow (pipeline/supply.py). Ordered, received and PO state from the Blinkit PO dump, dispatch and invoice date from the B2B indent file, GRN date and city from the weekly fill rate scorecards. A Blinkit line on no scorecard has no GRN date and stays out of days to GRN (pick 2a). Closed means Fulfilled or Expired. A PO number at two warehouses is left out, as in the warehouse map's Logic tab.
- Stock in hand for all three platforms (pick 1b, pipeline/stock.py, table fact_stock). The engine keeps one copy of every stock file per day in data/inbox/stock/<type>/, dated from the day folder. Home shows each platform's stock on its last stock day on or before the end date, days of cover (stock over units sold a day in the 7 days to that day, same platform, stock cities), out-of-stock lines and units on open POs.
- Blinkit sends no stock file yet. We assume one at warehouse level like Instamart's (pick 3a): facility_id, facility_name, city, item_id, upc, item_name, sellable_quantity, open_po_quantity. The test data maker writes it every day; --blinkit-stock-only adds it to day folders made before (pick 4a).
- Data version 4: the database is rebuilt once. Use Rebuild everything once, so the old Zepto and Instamart stock files get their daily copies.

## 10. Conventions

- Excel is the reference. If the code and the Excel disagree, the Excel is right until the client agrees otherwise.
- Keep every raw file so the data can be rebuilt from scratch.
- Use plain words in anything a user reads.
- Do not mention internal target dates to the client. The client end date is 30 Dec 2026.
- One page at a time. Structure before design.
