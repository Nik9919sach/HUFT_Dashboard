# RCA module design and build plan

Status is APPROVED by Nikhil, 23 Dec 2026. Steps 1 to 8, 10, 11 and the planted stories are built (alerts are switched off), see section 7. This replaces `docs/rca-module-plan.md`.

## 1. What we are building and why

When net sales move away from their usual path, the dashboard says where it happened, what moved and what to do about it. It drills from the total down to day, region, city, warehouse, brand, category and variant. The team gets a saved case and an Excel. Email comes later.

The module has worked if someone at HUFT can open a case and know which city and variant to act on, and who should act, without opening another file.

It has failed if it raises alarms nobody trusts, or if it names a cause the data does not prove.

**What was already agreed**

| Point | From |
|---|---|
| Two ways to start. The dashboard notices by itself, or a person presses Investigate | Nikhil |
| Cases page, visible steps, Excel. Email is parked for now | Nikhil, 23 Dec |
| Drill to day, region, city, warehouse, brand, category and variant | Nikhil, 23 Dec |
| Compare the new week with the last 4 weeks. No alert if it only continues the trend | Akash sir, 22 Dec (machine transcript) |
| Split price into MRP and discount. Every result must lead to an action | Akash sir, 22 Dec (machine transcript) |
| The button first, then automatic detection | Nikhil, 23 Dec |
| Cover the whole net sales tree, and name the why where the data allows it | Nikhil, 23 Dec |
| An event calendar for Diwali, sale days and promos | Nikhil, 23 Dec |
| Limits are set together with Kshitij | Nikhil, 23 Dec (my reading of "yes both together") |
| Test on the 90 days of made up data for now | Nikhil, 23 Dec |

## 2. What I measured, and what it changed

I tested the maths on `D:/HUFT_data/huft.db` (90 days, 1 Oct to 29 Dec). Only 1 Oct is real. The other days are generated, so these results prove the maths works. They do not prove the alert limits suit HUFT.

| # | What I found | What the plan does |
|---|---|---|
| 1 | Sales in the test data grow about 3% a week. The flat band I proposed earlier (median of 4 weeks) fired on 50% of normal weeks. Lowest to highest fired on every week | The band follows the trend line of the 4 weeks (section 4.2) |
| 2 | The trend band with a 5% floor raised 0 alerts in 8 checks on the total and 1 in 24 on platforms. It caught 100% and 96% of planted 10% drops | Used for automatic alerts. Small sample, so it is tested again in step 10 |
| 3 | The same rule fired on 31% of normal weeks for the top 20 cities | Cities are not watched automatically. The drill still covers them |
| 4 | A 20% drop in Blinkit Hyderabad for 3 days is only about 0.3% of total sales. No total level alert can see it | Every case also lists cities and variants that moved unusually, even when the total looks fine |
| 5 | A planted "one variant missing in South" was found exactly. South, then Bengaluru and Hyderabad, then that variant | The drill logic works |
| 6 | Units, mix, MRP and discount added up to the gap with no difference in all 14 runs | This is a hard test in step 2 |
| 7 | Sales files have no warehouse. Only 62% of net sales is in a city with a confirmed warehouse (Blinkit 59%, Zepto 73%, Instamart 75%). Delhi has none on Blinkit | Warehouse is a stock check on the city, not a split of sales (section 4.5) |
| 8 | PO lines join to HUFT products for 99% of lines on Blinkit, 79% on Zepto and 89% on Instamart | Variant level supply is possible. Lines that do not join are counted and shown |
| 9 | `huft.db` has no Blinkit supply at all. Zepto starts on 15 Dec, because each new PO dump replaces the last one | A new supply table that keeps history (step 5) |
| 10 | A variant with no sale on a day has no row in `huft.db`, so "out of stock" is invisible. The raw files do have it | `main` now has `fact_listed` for these rows, with listing only. We add availability to it (step 5) |
| 11 | The variant number in the database is given out again on every rebuild. A new product can shift all of them | Saved cases use platform and product ID, never the number |
| 12 | MRP never changes in the generated data | The MRP part can only be tested with planted changes until real history arrives |
| 13 | The full tree adds up to the gap on all 32 checks (8 weeks, total and 3 platforms) | One tree carries the whole case (section 4.3) |
| 14 | The dashboard counts Orders as cities where sold. For a full week the total is 334 cities every time I looked, so Orders barely moves | The tree shows Orders, but the drill does the real work |
| 15 | Alerting on every box of the tree gave 3 alerts in 8 normal weeks. Two were only average order quantity on one platform | Average order value and quantity are shown but never start an alert alone. That leaves 1 alert in 8 weeks |
| 16 | HUFT's dispatch file covers 16 to 29 Dec only. Zepto lines match a PO 93% of the time. Excel has rounded almost all Blinkit PO numbers, so only 10% match | Dispatch is compared by warehouse and product, not by PO (section 4.6) |

## 3. Approaches considered

| Way | For | Against |
|---|---|---|
| Layer by layer | Clean | Nothing to show until the end |
| **One thin slice first (picked)** | Working screen early. Later parts plug into the same case | The first version covers net sales only |
| Detection first | Alerts early | Limits cannot be tuned on real data yet, and an alert with nothing behind it is no use |

## 3b. What we took from the RCA course

| Course idea | Where it sits in the module |
|---|---|
| Quantify, then break the average, then look for the cause (sessions 1 and 4) | Steps 3, 4, 5 and 6, in that order |
| One source broke or all of them did (session 4, Meta against the form step) | "Follow this item" or "spread evenly" |
| List possible causes, and the data that proves or rejects each (session 3) | Every cause shows supported, ruled out or cannot check |
| 5 Whys (sessions 1 and 2) | The why ladder. It stops where the data stops |
| There can be more than one root cause, and thin evidence is a common mistake (session 2) | All supported causes are shown, not only the first |
| Look from more than one side (the coffee case) | Causes are grouped as HUFT side, platform side and market side |
| Corrective action plan, then check that it worked (sessions 1 and 2) | Fix now, stop it next time, owner, due date and a recheck |
| Use a split that adds up (retail framework deck) | Section 4.3 |

Two things from the course do not fit. We have no footfall or conversion data, so the tree starts at Orders. The cohort deck needs customer data, which we drop by rule.

## 4. How the RCA works

One case runs through seven steps. The case page shows the same seven, each with its numbers.

```
1 Trigger -> 2 Scope -> 3 Expected -> 4 What moved -> 5 Where -> 6 Why -> 7 Action
```

### 4.1 Trigger and scope

A scope is dates plus the same platform, city, brand, category and variant filters the dashboard already uses.

- **Manual, built first.** The Investigate button copies the filters on screen. Any range from 1 to 14 days. Pressing it on any box of the tree opens the same net sales case with that box marked.
- **Automatic, built later.** The last full Monday to Sunday week against the 4 weeks before it, as Akash sir described, for the total and for each platform. Net sales, Orders, ASP, MRP and discount can start an alert.

### 4.2 Expected value

1. Take the 4 earlier windows of the same length on the same weekdays. For a week, that is the 4 weeks before. For one Tuesday, it is the 4 Tuesdays before.
2. Skip a window that has missing days or a marked event such as Diwali, and take an older one. Go back 8 windows at most. With fewer than 3 usable windows the case stops and says how much more data it needs.
3. For each platform, draw a line through the windows. The slope is the median of all pairwise slopes, so one odd week does not bend it. Extend the line to the new window. Expected sales cannot go below 0.
4. Expected for the scope is the sum of its platforms.
5. The band below is for net sales and Orders. ASP and MRP use 3% in place of 5%, and discount uses 2 points. Band = expected, plus or minus the larger of 2 times the spread around the line and 5% of expected. Spread is `sqrt(sum of squared misses / (windows - 2))`.

Example. Weeks of 100, 103, 106 and 109 give an expected 112 and a band of 106.4 to 117.6. A week of 112 is normal even though it is a new high. A week of 100 triggers.

To get expected values for small pieces, take each piece's average over the windows and multiply by its platform's `expected / average`. The pieces then add up to the total exactly.

### 4.3 What moved, the net sales tree

The tree uses the same names and formulas as the Trends page.

```
Net sales
  Orders (cities where sold)
  Average order value
    Average order quantity (units per city)
    ASP
      MRP
      Discount
      Mix (people bought cheaper or dearer products)
```

Each box shows expected, actual and its effect on net sales. The effects at the ends of the tree add up to the gap. `C` is cities, `U` is units, `Q` is units per city, `P` is ASP. 0 is expected and 1 is actual.

| Box | Effect |
|---|---|
| Orders | `(C1 - C0) x Q0 x P0` |
| Average order quantity | `C1 x (Q1 - Q0) x P0` |
| ASP | `U1 x (P1 - P0)`, which is MRP plus discount plus mix |

MRP and discount are worked out for each platform, city and variant, then added up. `u` is units, `m` is MRP per unit, `r` is net sales over GMV.

| Box | Effect |
|---|---|
| MRP | `u1 x (m1 - m0) x r0` |
| Discount | `u1 x m1 x (r1 - r0)` |
| Mix | ASP effect minus MRP minus discount |

A variant that sold in only one of the two periods has no price to compare, so it sits in units and mix.

Example with one product. Expected is 10 cities, 100 units, MRP 200 and 20% off, so 16,000. Actual is 9 cities, 90 units, MRP 210 and 25% off, so 14,175. The gap of -1,825 is Orders -1,600, order quantity 0, MRP +720, discount -945 and mix 0.

Akash sir's point was that Orders and ASP alone give the team nothing to do. So the tree says what kind of problem it is, and sections 4.4 to 4.7 say where and what to do.

The discount box shows its effect as a % of expected sales, not in INR, to respect ground rule 4. In the example it is -5.9%.

### 4.4 Where it happened

Two branches run side by side, then cross.

```
Place    platform -> region -> city -> warehouse check
Product  brand -> category -> variant
Day      each day against its own expected value
Cross    worst cities x worst variants = the short list to act on
```

At each level every item gets four numbers.

| Number | Meaning |
|---|---|
| Gap in INR | Actual minus expected |
| Own change | Gap as % of its own expected sales |
| Share of the fall | Its gap over all the gaps in the same direction. Always 0 to 100% |
| Weight | Share of the fall over its share of expected sales. 1 means it fell as much as its size suggests |

The drill follows an item when its share is at least 20%, its weight is at least 1.5, its own change is at least 5%, and it is expected to sell at least 30 units. Every level is judged across the whole scope, so a problem in one city still shows when its region looks fine.

What the case says when no item passes depends on the gap.

- Gap outside the band says "spread evenly". The short list then shows the 10 biggest losses, marked as biggest, not as the reason.
- Gap inside the band says "within the normal range". The case shows hidden movers only.
- A level with a single item, such as platform when only Blinkit is picked, is skipped.

I ran these limits on five planted problems. A Blinkit fall of about 20% everywhere came out as spread evenly at every level. One variant missing in South was followed to South (97% of the fall, weight 3.8), Bengaluru, the right brand and the right variant (62%, weight 10.5). Cheaper Zepto prices pointed to discount. Hyderabad down for 3 days was invisible at Blinkit level and showed as 8% under when Hyderabad was picked.

Single days are noisy. One normal week had a day 2.9 lakh over and the next 2.3 lakh under. So a day is marked only when it is outside its own band.

A person can open any level by hand, whatever path the drill took. Every table also lists what went up, because rises can hide falls.

**Hidden movers.** Up to 10 cities and 10 variants outside their own band, ranked by INR. This part runs even when the total is normal.

### 4.5 Warehouse

We cannot say how much of a city's sales came from which warehouse. We can say whether the warehouses tagged to that city received less of that variant than usual.

For each city and variant on the short list, look at units ordered and received in the 14 days up to the end of the scope, against the average of the two 14 day blocks before.

| Result | Shown as |
|---|---|
| Received under 70% of usual | Short supply, with the warehouse, PO numbers and fill rate |
| Received 70% or more | Supply looks normal |
| Two or more warehouses tagged | All are listed. We do not guess which one served the city |
| No confirmed warehouse | "No confirmed warehouse for this city" |
| Product not joined, or no PO data for the dates | "No supply data", with the reason |

### 4.6 Why

Each item on the short list is checked against every cause below, in the same windows. Each cause gets one of three marks. **Supported** and **ruled out** both show the numbers. **Cannot check** says which data is missing.

| Side | Possible cause | Supported when | Data |
|---|---|---|---|
| HUFT | We did not dispatch enough | Under 70% of the asked quantity was delivered | Indent file, by warehouse and product |
| HUFT | Not enough was ordered or received | Received under 70% of usual | New `fact_supply_line` |
| HUFT | Offer ended or got smaller | Units down, discount lighter by 2 points or more | Section 4.3 |
| HUFT | Deeper discount did not pay back | Discount is the biggest part of the fall | Section 4.3 |
| HUFT | MRP changed | MRP is the biggest part of the fall, or units fell after a rise of 2% or more | Section 4.3 |
| Platform | Out of stock in dark stores | Availability down 10 points or more | `fact_sales` and `fact_listed` |
| Platform | Listed in fewer dark stores | Listing down 10 points or more | `fact_sales` and `fact_listed` |
| Platform | Stock reached the warehouse but not the stores | Availability down, received is normal | Both of the above |
| Market | The whole category fell | Category sales on the platform fell by a similar % | `fact_size` |
| Market | Competitor offer, ads or search rank | Never. Always "needs your input" | No data |

More than one cause can be supported. They are listed with the strongest evidence first.

**The why ladder.** When availability is down, the case keeps asking why until the data ends.

```
Why did sales fall?          Fewer units per city in Bengaluru
Why fewer units?             Availability fell from 92% to 61%
Why was it out of stock?     The warehouse received 45% of its usual units
Why did it receive less?     HUFT delivered 40% of what was asked
Why did HUFT deliver less?   The indent says "Out of Stock"
                             and "31 qty available at sister location"
Next why?                    Needs your input
```

Those numbers are an example. The last remarks are real text from the file. An action follows from the deepest answered row.

The ladder is weaker where data is missing. HUFT dispatch covers 14 days, so it can show how much was delivered but not compare with usual. Mapped warehouses cover 62% of sales. In those cases the ladder stops early and says so.

The page says "likely" and shows the evidence. It never says "caused by", and never blames a person.

### 4.7 Action

| Deepest supported cause | Fix now | Stop it next time |
|---|---|---|
| HUFT did not dispatch enough | Move stock from the sister location if the file shows some | Raise the safety stock for that variant |
| Not enough ordered or received | Chase the named PO or raise a new one | Bring the PO date forward |
| Stock is not reaching the stores | Ask the platform to move stock to that city | Track availability for that city weekly |
| Listed in fewer stores | Ask the platform to relist | Check listing after each range change |
| Offer ended or got smaller | Review the offer for that variant | Put offer end dates in the event calendar |
| Deeper discount did not pay back | Review the discount depth | Try new depths in a few cities first |
| MRP changed | Check the price list with the platform | Put MRP changes in the event calendar |
| Whole category fell | Watch it. No HUFT action yet | None |
| Nothing supported | The team types the cause | None |

The team adds an owner and a due date. When a full week has passed after the due date, a person can press Recheck. It runs the same scope on the new week and says "back in range" or "still out". Rises use the same steps, with the wording turned around and no action pushed.

## 5. How it fits the code

```
huft.db (read only) --> api/rca/ --> rca.db (cases)
                                 --> Excel
engine run finishes --> api/rca/detect.py
site/rca.js <--> /api/v1/rca/...
```

| File | Job |
|---|---|
| `api/rca/scope.py` | Check the scope, list the comparison windows |
| `api/rca/expected.py` | Trend line, band, platform factors |
| `api/rca/tree.py` | The net sales tree and its effects |
| `api/rca/drill.py` | Levels, path, short list, hidden movers |
| `api/rca/evidence.py` | Checks each cause, and the warehouse check |
| `api/rca/explain.py` | Why ladder, sentences, actions |
| `api/rca/run.py` | Runs the seven steps and returns one result |
| `api/rca/store.py` | `rca.db` |
| `api/rca/excel.py`, `detect.py`, `routes.py` | One job each |
| `site/rca.js` | Cases list and case page |

The existing formulas in `api/metrics.py` stay the only source for dashboard numbers. A test checks that a case's actual net sales equals the Home card for the same filters.

**Tables added to `huft.db`**

- `dim_product` gets `product_id` and `item_id`.
- `fact_listed` (already on `main`) gets availability for days when a listed variant did not sell.
- `fact_dispatch` has platform, warehouse, item_id, indent_date, PO number, asked, delivered, status, stock status and remark, from the B2B indent file.
- `fact_supply_line` has platform, po_number, warehouse, item_id, po_date, grn_date, ordered, received and status. The city comes from `dim_warehouse`, so a fix in the map also fixes old lines.
- `dim_warehouse` has platform, warehouse and city, from the warehouse city map.

**Tables in the new `rca.db`**

- `cases` has id, how it started, who started it, metric, scope, status (open, in review, closed), muted, created and closed times.
- `case_runs` has case id, run number, data version, rule limits used, the full result, and an error if it failed. A finished run is never changed. Running again adds a new one.
- `case_notes` has the real cause, useful or wrong, who and when.
- `case_actions` has the action, owner, due date, done or not, and the recheck result.
- `settings` has limits and event dates.

**API calls**, all behind the existing sign in with a new `rca` page permission.

| Call | Job |
|---|---|
| `POST /rca/cases` | Start a case and run it |
| `GET /rca/cases`, `GET /rca/cases/<id>` | List, and one case |
| `POST /rca/cases/<id>/drill` | One level for a picked item |
| `POST /rca/cases/<id>/rerun`, `/status`, `/notes`, `/actions`, `/recheck` | Run again, change status, add the real cause, set the action, check if it worked |
| `GET /rca/cases/<id>/excel` | Download |
| `GET /rca/unread` | Number for the badge |
| `GET` and `PUT /rca/settings` | Limits and events (admin only) |

## 6. What the user sees

```
CASES                                             [Open 2] [In review 1] [Closed]
! Blinkit net sales 19% under expected     21 to 27 Dec   Automatic   Open
  Bengaluru net sales                      24 Dec         Nikhil      In review

CASE  Blinkit net sales, 21 to 27 Dec                 [Excel] [Run again]
 (1)Trigger (2)Scope (3)Expected (4)What moved (5)Where (6)Why (7)Action
 Expected 339.7 L   Actual 334.0 L   Gap -5.7 L (-1.7%)   Normal range 322 to 357 L
 What moved   Net sales tree: Orders 0 | Order quantity -4.1 L | MRP 0 | Discount 0% | Mix -1.6 L
 Where        [Day] [Region] [City] [Warehouse] [Brand] [Category] [Variant]
              South   -5.7 L   own -7%    97% of the fall    > open
 Act on       City       Variant         Gap       Likely           Do this
              Bengaluru  Product 8F6M46  -3.1 L    Short supply     Chase PO ...
 Why          Supported 2   Ruled out 5   Cannot check 3          > open the ladder
 Action       Owner [______]   Due [______]                       [Recheck]
 Your input   Real cause [__________]   [Useful] [Wrong]
```

Numbers in this sketch are only examples. It uses the dashboard's current look. Structure first, polish after approval.

## 7. Build steps

Each step starts with its tests and ends with something that can be checked. The order matters.

### Slice A. A working case from start to finish

**Step 0. Get ready**
- Bring in the 3 newer commits on `main`. They touch `site/app.js`, `site/trends.js` and `site/index.html`, which step 4 also changes, and add `fact_listed`, which step 5 extends. The database needs a rebuild after them.
- Run the full test suite to get a clean starting point.
- *Done when* all existing tests pass and the 1 Oct check numbers match.
- **Result 23 Dec.** The 1 Oct numbers match. `main` already had 11 failing Trends page tests and a failing deploy folder script, before any RCA code. These need fixing before step 4, which changes the same pages.

**Step 1. Scope and expected value** (`scope.py`, `expected.py`)
- *Works by* sections 4.1 and 4.2. `windows(scope, days_with_data, events)` returns the comparison windows. `expected(windows)` returns the value, band and factor for each platform.
- *Tests first.* The 100 to 112 example. One odd week does not bend the line. One day compares with the same weekday. Missing days and event weeks are skipped. Under 3 windows gives a plain message. A platform with no past sales does not crash.
- *Done when* the pieces add up to the total to the rupee.
- **Built 23 Dec.** 40 weekly cases on the 90 days add up and match Home, at about half a second each. A platform filter made SQLite read a whole platform (46 seconds), so `build_where` got a `by_date` option (under 1 second).
- A window step is a whole number of weeks. A scope of 8 to 14 days steps back 2 weeks at a time, so windows never overlap.

**Step 2. The net sales tree** (`tree.py`)
- *Works by* section 4.3 on one table of platform, city and variant, read once per case.
- *Tests first.* The 16,000 to 14,175 example. A mix only example (10 units at 100 and 10 at 200 become 15 and 5, so units 0 and mix -500). New and gone variants. Zero GMV. Every box uses the Trends page formula. The parts equal the gap on every full week in the database.
- *Done when* the difference is under 1 rupee everywhere and actual sales match the Home card.
- **Built 23 Dec.** The effects add up to the gap in 32 weekly cases on the 90 days, and actual values match Home. Planted MRP, discount, quantity and city problems each showed up in the right box. When many small cities stop selling, Orders falls a lot and order quantity rises to offset it, because the cities left are bigger than average. The case page must show the two together.

**Step 3. Where it happened** (`drill.py`)
- *Works by* section 4.4. `level(table, by, within)` returns one table for any level. `path(table)` follows the rules. `short_list(table)` crosses cities with variants.
- *Tests first, with planted problems.* A box outside its band is marked on the tree. One variant missing in South must be named. A 20% fall across Blinkit must say "spread evenly". Zepto 10% cheaper must point to discount. Hyderabad down 20% for 3 days must show when the scope is Hyderabad, and those 3 days must be lower than in the untouched data. A normal week must say "within the normal range". Shares stay within 0 to 100% when rises and falls cancel out.
- *Done when* all planted problems are found. If a limit in 4.4 fails a test, tune it and write the new number here.
- **Built 24 Dec.** Every level adds up to the gap in 40 weekly cases on the 90 days. The limits in 4.4 did not need to change. A new variant that makes the rise is also followed, although nothing was expected of it.
- **Changed.** The first version of hidden movers marked about 60 cities in every normal week, because four windows cannot show how much one city usually swings. Its own swing is now blended with the typical swing for its size, and the range is 4 spreads. A normal week now shows 0 to 3 cities and 0 to 5 variants. Check this again on real history.
- **Known limit.** A big problem in one city can still leave the total within its normal range. Bengaluru down 60% on Blinkit is about 4.6% of all sales, so the case says "within the normal range" and shows Bengaluru first in the hidden movers. The case page must put hidden movers near the top.

**Step 4. Save it and show it** (`run.py`, `store.py`, `routes.py`, `site/rca.js`)
- *Works by* running steps 1 to 3 in one call and saving the result. The page draws from the saved result. Opening another level calls `/drill`.
- Adds the RCA link in the sidebar, the `rca` permission (existing users need it switched on by an admin), an address for each case (`#rca/12`), and an Investigate button on the Home net sales card and on the Trends net sales tree.
- *Tests first.* No sign in, no access. A bad filter gives a clear message. A failed run is saved as failed with a reason. An old case shows the same numbers after new data loads. A page test in the browser from button to case.
- *Done when* a case opens in under 3 seconds on 90 days of data.
- **Built 25 Dec.** RCA page with the list of cases and one case, saved in `rca.db` next to `auth.db`. On the 90 days a case for all platforms opens in under 3 seconds and takes about 200 KB to save. Opening a level inside an item takes about half a second.
- **Rules added.** A level is opened only on the same data the case ran on. After new data loads the page asks for Run again, so old and new numbers never mix. Variants are saved by platform, name and size, because their numbers can change in a rebuild.
- **Short list changed.** Crossing the places with the products could leave a sliver of the gap (10% for Instamart, 21 to 27 Dec). When the cross explains under half of it, the side that explains more is used alone. The page says how much of the gap the list covers.
- The Investigate button on the Trends net sales tree came on 28 Dec, after the fixes to that page.

**Step 5. Stock, supply, dispatch and product IDs in the database** (`pipeline/`, `api/build_db.py`, `api/db.py`)
- *Works by* writing the new tables in the same rebuild the daily run already does. PO lines are added or updated by PO, warehouse and product, and never dropped when a newer file no longer has them. The Blinkit scorecards repeat about two thirds of their lines from week to week, so the newest file wins. A Blinkit line that sits at two warehouses is left out, as in the warehouse map.
- *Tests first.* The same file loaded twice does not double. An old PO survives a new dump. A new product does not break a saved case. Home and Trends numbers do not change.
- *Done when* the counts match the raw files, and the added rebuild time and database size are measured and reported.
- **Built 26 Dec** (`pipeline/supply_history.py`, `api/build_supply.py`). The counts, units ordered and units received match the raw files on the real October files (13,846 PO lines) and on the 90 days (72,483). Home and Trends tables are the same as before.
- **Time and size.** The 90 days add about 21 MB. The first load of all history takes about 50 seconds. A daily run takes about 11 seconds more, because a file that has not changed is not read again.
- **Join to variants that sold.** Blinkit 99%, Instamart 83%, Zepto 77% of PO lines on the 90 days. Every dispatch line finds its warehouse.
- **Gap to fill with the planted stories.** Only three older dumps were archived, so on the 90 days dispatch and Zepto POs have holes (mainly early October and November to mid December).

**Before step 6. Planted stories** (agreed by Nikhil, 24 Dec)
- The generator picks out of stock days at random, whatever was dispatched or received. Add a few linked stories with known answers. HUFT runs short of a variant, stock stays at the warehouse, an offer ends, and a platform delists a variant.
- Join the daily dispatch files, which each hold 14 days, into one history. Check that the joined lines match.
- Keep all of it apart from the real 1 Oct files, and label it as test data on the page.
- **Built 26 Dec** (`pipeline/generator/stories.py`, `scripts/plant_stories.py`). Four stories in one week, 21 to 27 Dec, laid over copies of the day folders. They load into `data/stories/huft.db`, never the live database. The answers are in `days/.answers/planted_stories.csv`. The case page and the Excel say "Test data with planted stories".

| Story | Where | What the files show |
|---|---|---|
| HUFT runs short | Blinkit, Mumbai, one variant | Dispatched, received, availability and units all at about a quarter |
| Stock stays at the warehouse | Blinkit, Bengaluru, one variant | Received as usual, availability and units at about 30% |
| An offer ends | Instamart, one variant | Discount from 35% to 23%, units down 42% |
| Zepto delists a variant | Zepto, one variant | Listing from 90% to 18%, availability normal |

- **Other test events.** `main` now has data to 31 May 2027 with its own events and answer file (`pipeline/generator/events.py`): sale days, an MRP rise, a delisted SKU, a SKU out of stock and data problems. Step 6 uses them too. They are not linked, so an out of stock SKU there has no supply reason.
- **Fixed on the way.** Zepto's PO file holds 14 days, so a PO that landed later stayed at 0 received (24% of its lines). The quantity now comes from the GRN file. `python -m api.build_supply <data> <huft.db> <day folders>` fills the holes in dispatch and Zepto POs from the day folders.
- **Know this.** In the generated files HUFT's dispatch names a random warehouse. The real files are right (98 to 100%). The stories fix it in their copies. The 243 days in Drive still have it, so the dispatch check there cannot be trusted.
- **For step 6.** On Blinkit and Zepto the total stays normal, so the short list is empty and the stories only show under Moved unusually. The why must be worked out for those rows too.

**Step 6. Warehouse, reasons and actions** (`evidence.py`, `explain.py`)
- *Works by* sections 4.5 to 4.7 for the short list only, so it stays fast.
- *Tests first.* One small example per cause, for supported, ruled out and cannot check. Two causes can both be supported. The ladder stops at the first missing data and says which. A sentence never says "caused by". Every item on the short list has either an action or "Needs your input".
- *Done when* each planted problem gets the right cause.
- **Built 26 Dec.** All four planted stories get the right reason. So do the out of stock, MRP rise and delisted SKUs in the `main` test data (sales side only, that database has no supply lines). The page has a "Why it happened, and what to do" card, and the Excel has Why and Warehouse sheets.
- **Wider than planned.** Pairs behind Moved unusually get a reason too, at most 15 items a case.
- **Extra rules.** Short supply is ruled out when the dark stores still had stock. A short dispatch is ruled out when the warehouses got their usual units. Availability and listing come first only when they moved enough to explain half of the fall. Supply files that end up to 6 days early are compared over full 14 day blocks. Dispatch is added up over 21 days, and orders not sent yet are left out.
- **Not proof of the limits.** They are checked on made-up data only. Step 10 sets them with real weeks.

**Step 7. Excel** (`excel.py`)
- *Works by* writing the saved run, so the file always equals the page.
- Sheets are Summary, What moved, Day, Region, City, Warehouse, Brand, Category, Variant, Act on, Why, and How it was worked out. The last one has the comparison dates, limits and data version. Uses `openpyxl`, which is already installed.
- *Tests first.* Each sheet's gap total equals the Summary. A product name that starts with `=` is written as text, not as a formula.
- *Done when* the file opens in Excel and the totals match the page.
- **Built 25 Dec.** Download Excel button on the case page. Checked in Excel itself on two 90 day cases, every level's total equals the Summary. Adds Platform and Moved unusually sheets.

**This is the version to show the client.** If there is less time, steps 0 to 4 and 7 already make a full demo, without the warehouse and reasons parts.

### Slice B. Cases as a team tool

**Step 8. Status, notes, actions and badge**
- *Works by* open, in review and closed, plus the real cause, useful or wrong, the owner, the due date and Recheck. The sidebar badge counts open cases that are not muted.
- *Tests first.* Two people changing a case do not lose each other's notes. The badge drops when a case closes. Recheck before a full week has passed gives a clear message.
- *Done when* a case can go from open to closed with a real cause saved.
- **Built 28 Dec.** A case needs a real cause before it can be closed. Notes are only ever added. If someone else changed the status first, the page says so.
- Recheck looks at the 7 days after the due date, with the same filters. The days from the start of the case to the due date are not compared with, or a fall that lasted would look normal. An automatic case is still out while any part that started it is still out.
- The badge counts open cases that are not muted. A case in review is not counted.
- The Excel has the status, the real cause and a Follow up sheet. These are as they are now, the rest is from the saved run.
- The page waits up to 60 seconds for a case, because one can take over 10 seconds on 90 days.

**Step 9. Email.** Parked, as Nikhil asked. The Excel can be attached to a mail by hand until then. Nothing else depends on it.

### Slice C. Automatic detection

**Step 10. Test the alert limits**
- *Works by* `scripts/check_rca_limits.py`. It plants drops and rises of 5%, 10% and 20% in every full week, for the total and each platform, and compares the band versions, including lowest to highest. It plants price and discount changes too, because those boxes can also start an alert.
- *Done when* there is a table to show Akash sir. The target is to catch at least 90% of 10% drops, with at most 1 false alert in 8 weeks across the four checks. If no version passes, automatic alerts stay off.
- **Built 27 Dec.** Run on the 29 full weeks in the test data that have enough history (26 Oct 2026 to 30 May 2027). 6 have a marked sale and are not counted, so 23 weeks, 92 checks.

| Version | 10% falls caught | False alerts in 8 weeks | Passes |
|---|---|---|---|
| Lowest to highest of the 4 weeks | 72.8% | 28.5 | No |
| Flat, 5% | 62.0% | 14.3 | No |
| Trend line, 3% | 97.8% | 5.6 | No |
| Trend line, 5% (in use) | 97.8% | 1.4 | No |
| **Trend line, 6%** | **97.8%** | **0.7** | **Yes** |
| Trend line, 7% | 90.2% | 0.7 | Yes, only just |
| Trend line, 8% | 84.8% | 0.7 | No |

- Every 20% fall is caught by all the trend versions in this table. 5% falls are caught about a third of the time at 6%, so small slow falls need a person to look.
- MRP moves of 5% and discount moves of 3 points are caught at least 97% of the time.
- One alert was the planted Instamart MRP rise of 1 April, so it is not counted as false. If it is counted, 6% and 7% give 1.04 and just miss.
- 6% was added after the first run showed 5% fires too often and 7% misses more. It is picked on the same weeks it is tested on, so it needs a fresh test on real weeks.
- All the false alerts are on Instamart. It is the smallest platform, so its weeks swing most.
- **The event calendar is needed.** With no marked events the rule in use fired on 26 checks in 29 weeks, against 5 in 23 weeks with them.
- **Real weeks may swing more.** The test data is calm. If each platform's week moves by a further 1%, 6% gives about 1.9 false alerts in 8 weeks and catches 89%. At 2% it gives 4.5 and catches 81%. No version passes in either case.
- Using 6 or 8 weeks of history in place of 4 changed little, so the 4 weeks stay.
- The limit in use is still 5%. Nikhil, Akash sir and Kshitij decide. Weekly net sales per platform for 8 or more real weeks is enough to run a first real test of the net sales limit.

**Step 11. Switch it on** (`detect.py`)
- *Works by* running after a successful data load, for the newest week that has all 7 days on all platforms. It checks the total and each platform. A problem on a platform and in the total makes one case, on the platform. If two or more platforms are out, it makes one case on the total. The same week never makes two cases. A week with a marked event makes a muted case with no badge.
- If the RCA fails, the daily run still finishes and the numbers still load.
- *Tests first.* A partial week does nothing. Running twice makes one case. A late file for an old week does not raise a new alert by itself.
- *Done when* a planted week makes one correct case through a full run.
- **Built 27 Dec, and switched off.** An admin turns it on from the RCA page, under Automatic alerts. Keep it off until real weeks confirm the limit (step 10).
- It uses the 6% range. Cases started by hand still use 5%.
- It runs at the end of every data run, Run now too. It waits if the new numbers did not load. A week is checked once.
- Marked events are kept in `rca.db` and added by an admin on the same card. Every case, by hand or automatic, skips earlier periods with a marked event. A case keeps the events it ran with.
- A platform with too little history is skipped, the others are still checked.
- If two or more platforms are out, the case is on the total, which can itself be normal. The case lists every part that was outside its range.
- On all 29 weeks of step 10 it finds exactly the same alerts as the step 10 script. A week takes 0.2 seconds to check, and 5 to 11 seconds when a case is made on the 90 days of test data.
- An automatic case adds to the badge in the sidebar (step 8), unless its week has a marked event.

## 8. Rules for every step

- Never edit `tests/golden/`. Free tools only. HUFT products only. No customer columns.
- Discount always comes from totals, never from averages.
- Plain words in anything a user reads.
- Run the existing tests and the new ones at the end of each step.
- Show each slice to Nikhil before the next one starts. Commit only when he says so.

## 9. Not in version 1

- Alerts on single cities or variants. They fire too often (finding 3).
- Splitting a city's sales between warehouses. No file supports it.
- Guessing a warehouse for unmapped cities such as Delhi.
- Investigating metrics outside the net sales tree, such as fill rate or category share.
- Footfall, conversion and customer cohorts. We have no such data.
- Comparing with the forecast. When the forecast is final it replaces step 1's expected value and nothing else changes.
- Email, and competitor or outside data.

## 10. To confirm with others

| Question | Who | Until then |
|---|---|---|
| Is a band around the trend line fine in place of lowest and highest of 4 weeks | Akash sir | Trend band. In step 10 lowest to highest gave 28.5 false alerts in 8 weeks, the 6% trend band 0.7 |
| Which warehouse serves Delhi and the other unmapped cities | Kshitij | "No confirmed warehouse" |
| Are the limits right for HUFT (5% band, 70% supply, 10 points availability) | Kshitij | These numbers, editable in Settings |
| Real sales history | Kshitij | Results count as a test of the maths only |
| A dispatch file with full Blinkit PO numbers, and more than 14 days of it | Kshitij | Dispatch is compared by warehouse and product |
