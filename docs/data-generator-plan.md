# HUFT synthetic data generator: plan (for approval)

Branch: `test-v1`. Nothing below is built yet. Code starts only after Nikhil approves this plan.

## 1. Why we are doing this

We only have 1 day of sales (1 Oct 2026). Multi day data is still pending from HUFT. We need a realistic multi day set to:

- show a monthly trend on the dashboard,
- test the uploader (pick up new daily files, spot the report type from headers),
- load test the engine,
- give the PO forecast work something linked to run on.

The data is masked already, so we reuse the same brands, categories, SKUs, cities and facilities from the real files. Any new SKU, city or facility must look like the brand's real business (see section 6).

The forecast model is being built elsewhere. This generator only has to produce data that is correct and linked. It does not forecast.

## 2. What we generate

Every file keeps the real column names, column order, date format and ID style of the file it copies.

### Sales side (Gobble Cube)

| Output | Copies | Grain |
|---|---|---|
| QC_Offtake_Fact_Blinkit_Dog, QC_Offtake_Fact_Blinkit_Cat_and_Other, QC_Offtake_Fact_Zepto, QC_Offtake_Fact_Instamart | the four real offtake files | one row per day, city, product |
| QC_Category_Size | real file | day, city, category |
| QC Category Offtake & Share - All Platforms | real file | only if the uploader needs it. Decide in step 1 |

Real facts that shape this (from the 1 Oct files):

- About 534,000 rows a day. Only about 13% are HUFT products. Most rows have blank Offtake and carry only availability (OSA %, DS listing %, discount, MRP, selling price). The generator must produce these availability only rows too, because the OSA and listing cards use them.
- Product ID style differs by platform: Blinkit whole numbers, Zepto UUIDs, Instamart short codes.
- City counts per platform: Blinkit 344, Zepto 78, Instamart 134.

### Supply side

| Platform | Outputs | Copies |
|---|---|---|
| Blinkit | PO dump, PO fill rate scorecard (weekly snapshot) | `Blinkit PO Dump`, `Blinkit PO Fill Rate Scorecard` (GRN sits inside both. There is no Blinkit GRN dump or inventory dump in our files) |
| Zepto | PO dump, GRN dump, inventory dump | the three real Zepto files |
| Instamart | PO dump, GRN dump, inventory dump | the three real Instamart files |
| All | B2B indent fill rate | `B2B Indent Fill Rate - All Platforms.xlsx`. Needs a look at its sheets first |

The inventory dumps are snapshots with no date column. We write one dump per day. The file name carries the date, as the real daily reports will.

Facility lists are copied from the real files: Blinkit about 50 feeder warehouses, Zepto about 23 delivery locations, Instamart about 24 facilities.

### Not generated yet

Blinkit facility wise back end and front end stock. Kshitij mentioned it on 6 Dec, but we have not seen its format. We will not invent a schema. Add it when the real file arrives.

## 3. How the engine works

One seeded engine produces everything from a single hidden demand model, so the files cannot disagree.

1. **Base.** Take the real 1 Oct rows as day 0. Each city, product and platform gets a base daily demand from its real 1 Oct units, with a floor so unsold lines can still sell on other days.
2. **Daily demand** = base x weekday factor x trend x season factor x promo factor x noise.
   - Weekday factor: small weekend lift for treats and toys.
   - Trend: a slow drift per platform, set in one config file.
   - Season: regional, from Kshitij. Summer products (dog ice cream) lean north. Shampoos lean west, strongest in the monsoon. Blinkit stronger in the north, weaker in the south and west.
   - Promo factor: one or two promo windows per month, with higher discount and higher units, so the trend page has something real to show.
   - Noise: small, Poisson style, so units stay whole numbers.
3. **Availability.** Each dark store line gets an OSA %. An occasional out of stock day drops OSA to 0 and units to 0 together.
4. **Price.** MRP follows the real MRP. Discount varies day to day around the real city level discount. GMV at MRP = units x MRP. Net sales = units x selling price.
5. **Stock and supply chain (the linked part).**
   - Inventory(t) = Inventory(t-1) + GRN(t) - Sales(t). It never goes below zero.
   - A PO is raised when days of cover falls below the target. Target cover is higher in the north for Blinkit.
   - PO placed on day d is received (GRN) after a lead time of a few days, as in the real data. Real example from the MoM: ordered 10 Nov, received 15 Nov, pushed to dark stores 21 Nov.
   - GRN quantity is never more than the PO quantity. Fill rate varies by facility around the real fill rate. Some POs expire unfilled, as in the real status mix (Blinkit: Scheduled, Unscheduled, Fulfilled, Expired, Partially Scheduled).
   - Status values per platform are copied from the real files (Zepto: PENDING_ACKNOWLEDGEMENT, PENDING_GRN, GRN_DONE, COMPLETED, CANCELLED. Instamart: CONFIRMED, COMPLETED, EXPIRED).
6. **Seed.** One fixed seed in config. Same seed gives byte-identical output.

## 4. Rules that must hold (these become the tests)

Written before any generator code, in `tests/generator/`.

**Format**
1. Every generated file has exactly the real file's column names and order.
2. Date formats match the real file for that platform.
3. ID styles match (Blinkit integer, Zepto UUID, Instamart code).
4. The uploader's header detection gives the right report type for every file. Blinkit Dog and Blinkit Cat and Other are told apart.

**Anchor**
5. The generated 1 Oct sales rows are identical to the real 1 Oct files. The frozen check numbers in `tests/golden/` still pass unchanged.
6. Only HUFT products are used for HUFT rows. Non HUFT rows keep the same brand and category mix.

**Linked numbers**
7. GRN quantity <= PO quantity on every line.
8. GRN date >= PO date. PO expiry >= PO date.
9. Inventory never negative.
10. Units sold in a day <= stock available that day, per facility.
11. Inventory(t) = Inventory(t-1) + GRN(t) - Sales(t) for every facility and SKU where all three are present.
12. Discount is between 0 and 100 %. Net sales <= GMV at MRP. Units are whole numbers.
13. A city selling on two platforms counts once in the All platforms city count.

**Realism**
14. Daily totals per platform stay within a set band of the real 1 Oct level, apart from promo days.
15. Weekday factor, regional season and out of stock days show up in the output (a test checks the shape, not exact values).
16. Same seed gives the same output twice.

## 5. Stages

Each stage ends with the tests above passing, then a look at the dashboard on that data, then Nikhil's go ahead.

| Stage | What | Window (proposed) |
|---|---|---|
| 0 | Profile the real files. Record the numbers the engine copies (units per SKU and city, discount, OSA, PO to sales ratio, lead time, fill rate by facility). Read the indent xlsx. | no data written |
| 1 | Write the tests in section 4. They fail. | none |
| 2 | Build the engine and write 7 days. Run the tests. Open the dashboard on it. Check trend, availability and supply cards by eye and against the tests. | 1 to 7 Oct 2026 |
| 3 | Fix what stage 2 shows. Extend to 30 days. | 1 to 30 Oct 2026 |
| 4 | Optional: 60 days, only if 30 days looks right. | 1 Oct to 29 Nov 2026 |
| 5 | Load test. Time the upload and the filters on the full 30 day set (and 60 if built). Write the numbers into `docs/speed-report.md`. | |

Why October: the real PO and GRN dumps already run from 9 Sep to 25 Oct and the Blinkit scorecards are dated 19 and 26 Oct. October lets us compare generated supply against real supply on the overlapping days.

## 6. Adding anything new (rules)

Only if a gap shows up, for example a facility with no history for a city that now sells.

- New SKU: same brand and category as an existing real SKU. MRP and pack size inside the range the brand already uses for that category. Launch date after 1 Oct, with a ramp (low units first, then settling).
- New city or facility: only in a state where the platform already runs. Starts small and grows. Nothing outside the real city list in `QC_City_State_Master.csv`.
- New brand: not allowed. HUFT's own brands stay as they are in the product master.
- Every addition is written to `data/generated/additions.csv` so it can be reviewed.

## 7. Where things go

```
pipeline/generator/        engine, config.yaml, writers per platform
scripts/generate_data.py   command: --days 7 --start 2026-10-01 --seed 42
tests/generator/           the tests from section 4
data/generated/<date>/     daily files, one folder per day (ignored by Git)
G:\My Drive\HUFT_Generated_Data\   Google Drive (Altera account) copy of the daily files, synced by Drive for desktop
docs/data-generator-plan.md   this file
```

- Output is daily files named like the real daily reports. Each day folder also carries a copy of `QC_Product_Master.csv`, so the loader can read a day folder on its own.
- PO, GRN and inventory files in a day folder are snapshots up to that day, as in the real dumps. Offtake files hold that day only.
- Free tools only: Python and pandas, already installed.
- Size: about 100 MB per day of full sales files, so about 3 GB for 30 days and about 6 GB for 60. The free Google Drive is 15 GB, so both fit. Zero spend holds.
- `data/` stays out of Git. Generated files do not leave HUFT's own folders. The data is masked, but it is still HUFT sales.

## 8. Open questions

1. Window: is 1 to 7 Oct, then 1 to 30 Oct, fine? Or do you want it to end near today instead?
2. Full brand files (all 534k rows a day) or HUFT only? Full tests the uploader's HUFT filter. HUFT only is about 8x smaller. Proposed: full for 7 and 30 days.
3. Should the generated set include a few deliberate bad files for the uploader (duplicate day, missing column, empty file, out of order date)? Proposed: yes, in a separate `bad_files/` folder so they never mix with good data.
4. The "HUFT intents" file: is this the B2B Indent Fill Rate file? Proposed: yes.
5. Who tells us when the Blinkit facility stock file format is available, so we add it?

## 9. Status (9 Dec 2026)

- Stages 0 to 3 done. 30 days (1 to 30 Oct 2026) generated into `data/generated/`: 1.87 GB, 424 files, about 10 minutes.
- Files per day: the four offtake files, category size, product master, Blinkit PO dump, Zepto PO, GRN and inventory, Instamart PO, GRN and inventory, and HUFT's B2B indent (xlsx). On Mondays, also the Blinkit fill rate scorecard.
- Blinkit lines are all or nothing, as in the real file (about 79% full, 20% zero).
- Regional seasons in `pipeline/generator/config.py`: monsoon grooming in the west tapers through October, and warm products in the north rise into winter.
- 153 tests pass (the 85 dashboard tests plus 68 generator tests).
- Not loaded into the dashboard. That waits for the uploader and settings engine.
- Still open: the Blinkit front end and back end stock file (format not seen yet), the bad-files folder for uploader tests, and a second promo window (today only days 5 and 6 carry a promo).
