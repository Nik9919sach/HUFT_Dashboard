# Page 1 speed report

Date: 30 Nov 2026. Branch: `test-v1`. Measured on Nikhil's laptop (Windows 11, Python 3.14, pandas 3.0), page served locally with `python -m http.server`.

To re-run: `python -m scripts.speed_test`, then open `/site/speed.html` with the local server running.

## 1. Real data, 1 Oct 2026 (534,113 raw rows, 68,535 HUFT rows)

### Building the summary files (median of 3 runs)

| Step | Time |
|---|---|
| Read and stack the four offtake files | 1.1 s |
| Plus HUFT filter | 1.1 s |
| Sales summary | 0.09 s |
| Supply lines (PO, GRN, indent and warehouse files) | 11.0 s |
| Supply summary | 0.02 s |
| **Full build** | **12.3 s** |

Almost all of the build time is reading the two Excel files for supply (the indent file and the warehouse map). The sales side takes about 1.2 s.

Files the page loads: `sales.json` 53 KB, `supply.json` 16 KB.

### The page in the browser

| What | Time |
|---|---|
| Page ready with every card and table drawn | 0.12 s |
| Redraw after a filter change (all cards, charts, tables) | 4 ms (worst of 20: 9 ms) |

## 2. Stress test: more days of data

Only 1 Oct is in the data, so the test copies the real day with shifted dates. Real days will differ a little (more or fewer cities and products), but the size is right.

### Pipeline

| Days | HUFT rows | Sales summary time | Peak memory | Reading the raw files (projected) | Page file size |
|---|---|---|---|---|---|
| 7 | 4.8 lakh | 0.4 s | 157 MB | 7 s | 344 KB |
| 30 | 20.6 lakh | 2.2 s | 632 MB | 32 s | 1.5 MB |
| 90 | 61.7 lakh | not run | – | 95 s | 4.4 MB |
| 365 | 2.5 crore | not run | – | 6.4 min | 17.7 MB |

### Page maths in the browser (median of 20 runs)

| Days | Summary rows | Load and read file | All platforms | One city | Two platforms | Date range | Full redraw |
|---|---|---|---|---|---|---|---|
| 1 (real) | 560 | 44 ms | 0.2 ms | 0.1 ms | 0.1 ms | 0.3 ms | 1.4 ms |
| 7 | 3,920 | 30 ms | 0.7 ms | 0.5 ms | 0.3 ms | 0.8 ms | 2.7 ms |
| 30 | 16,800 | 65 ms | 4.5 ms | 2.9 ms | 1.7 ms | 3.2 ms | 16 ms |
| 90 | 50,400 | 145 ms | 13 ms | 9 ms | 5 ms | 12 ms | 39 ms |
| 365 | 2,04,400 | 450 ms | 36 ms | 28 ms | 17 ms | 38 ms | 136 ms |

Anything under about 100 ms feels instant to a user. Up to 90 days the page stays well inside that. At a full year a filter change takes about 0.14 s, which is still usable but no longer instant.

## 3. What this means

1. **Today's data is fast.** The page is ready in about a tenth of a second and filters respond in a few milliseconds.
2. **Up to three months needs no change.** The page file stays under 5 MB and every filter responds in under 40 ms.
3. **For a full year, two changes are needed before we get there:**
   - Build one day at a time and add it to the summary, instead of re-reading every raw file on each build. Re-reading a year of raw files would take about 6 minutes and too much memory.
   - Split the page file by month and load only the months in the date filter. This keeps the download small and the filters instant.
4. **On a hosted server** the download adds network time. The 30 day file (1.5 MB) shrinks to a few hundred KB with the server's normal compression, which free hosts turn on by default.

## 4. Limits of this test

- The real multi-day Gobble Cube files are still pending (open question 7 in CLAUDE.md). This test uses copies of 1 Oct, so it checks size and speed, not real-world variety.
- Supply is not part of the stress test. Its file grows with the number of PO dates, not with sales rows, and is small today (16 KB for 47 days of POs).
- Timings are from one laptop. A slower office machine may take up to twice as long, which still keeps everything up to 90 days under 100 ms.

## 5. Product filter (added 9 Dec 2026)

The Brand, Category and Variant filters need the sales file at variant level, plus two new files (listing and category size). Browser timings, one full redraw (top line, three platform columns, city table, platform table), median of 5 runs, copies of 1 Oct:

| Days | Sales rows | Listing rows | Load (ms) | No product filter (ms) | One brand (ms) | Two variants (ms) |
|---|---|---|---|---|---|---|
| 1 | 3,922 | 10,765 | 22 | 23 | 18 | 4 |
| 30 | 1,17,660 | 3,22,950 | 301 | 485 | 487 | 113 |

Files for one day: sales.json 200 KB, listing.json 224 KB, sizes.json 31 KB, products.json 18 KB.

What this means: today's data responds at once. At 30 days a filter change takes about half a second, slower than the 40 ms in section 3, because the variant-level files are about 3 times bigger than the old city-level file. When the multi-day data arrives, the fix is the same as in section 3: load only the days in the date filter, and keep a city-level copy for views where no product is picked.

## 6. Drive engine run (added 10 Dec 2026)

One engine run on all 18 real report files for 1 Oct (178 MB), read from a local folder standing in for Google Drive, on this laptop:

| Run | Time |
|---|---|
| All 18 files new: recognise, copy, rebuild the numbers | 13.7 s |
| Of which, rebuilding the numbers | 8.7 s |
| Nothing new since the last run | 0.5 s |

Downloading from Google Drive adds the transfer time on top (about 180 MB for one day of files).

## 7. Trends with 30 days (added 11 Dec 2026)

Real data this time: all 30 days of Gobble Cube files, 1 to 30 Oct 2026, read from the shared Drive folder `HUFT_Generated_Data` by the engine. Home and Trends were opened in the browser through the dashboard service, which compresses the summary files.

### Loading the 30 days

| Step | Result |
|---|---|
| Files loaded in one engine run | 424 (2 and 3 Oct were already in, so they were skipped; no errors) |
| Whole run | 7 min 18 s, mostly copying the files from Drive |
| Of which, rebuilding the numbers | 42 s |
| Sales dates in the summary | 1 Oct to 30 Oct (30 days) |

### Summary files, plain and compressed

| File | Plain | Compressed (what the browser downloads) |
|---|---|---|
| sales.json | 9.8 MB | 3.1 MB |
| listing.json | 7.4 MB | 1.9 MB |
| sizes.json | 1.3 MB | 0.40 MB |
| supply.json | 38 KB | 7.7 KB |
| products.json | 18 KB | 3.3 KB |
| geo.json | 12 KB | 2.7 KB |
| Total | 18.5 MB | 5.4 MB |

The service sends them compressed (gzip), and the page loads its data that way.

### Speed in the browser (one laptop)

| What | Time |
|---|---|
| Home, first render | 2.7 to 5.6 s (3 loads) |
| Trends, first draw (Daily) | about 6 s before the speed fix; 0.59 to 0.66 s after it (see below) |
| Trends, switch to Weekly | 1.0 to 1.5 s |
| Trends, switch to Daily | 4.3 to 7.3 s |
| Trends, click one platform, Weekly | about 1 s |
| Home, click one platform | about 0.45 s (back to all: about 1 s) |

The browser pane was hidden during the runs, which can slow timings a little, so read these as rough.

What this means: Trends is slower than the rest of the page at 30 days. Almost all of the time goes in one step, working out the daily sales series from the 1.9 lakh sales rows (about 5.7 s of the Daily draw). Drawing the 20 charts takes about 0.04 s, and the supply series 0.002 s. The time grows with the number of points on the chart, so Weekly (5 points) is about a quarter of Daily (30 points). A fix is to group the rows by day once and reuse that, instead of scanning all rows for each day. Because of the delay, two page tests (trends-tests and nav-tests) failed on their built in wait times unless the wait was lengthened. The fix is now in: see "Trends speed fix" below.

### Trends speed fix (11 Dec 2026)

What changed:

- The sales rows (and the listing and category size rows) are grouped by date once, the first time Trends needs them, and that grouping is kept. Each day, week or month on the chart now works only on its own rows, not on all 1.9 lakh rows.
- The numbers still come from Home's own functions (topLine and the platform mix rule), so each point is exactly what Home shows for that date range and those filters. A test checks this to the last digit for a day, a part week and a whole week, with all platforms, one platform, one city and no platform picked.
- Periods already worked out are kept, so going back to a grain or filter seen before draws almost at once.
- The test pages now wait for the first draw to finish (up to 30 s) instead of a fixed short wait.

Timings on the same 30 days, same laptop, browser pane showing. "Before" was measured in the same way just before the fix, and is slower than the first table above because the laptop was busier that day.

| What | Before | After |
|---|---|---|
| Daily sales series (30 points) | 8.7 to 12.4 s | 0.29 to 0.33 s |
| Weekly sales series (5 points) | 1.9 to 2.8 s | 0.35 to 0.36 s |
| Trends, switch to Weekly (whole redraw, first time) | 1.0 to 1.5 s (first table) | about 0.38 s |
| Trends, switch back to Daily (seen before) | 4.3 to 7.3 s (first table) | about 0.07 s |
| Trends, switch back to Weekly (seen before) | 1.0 to 1.5 s (first table) | about 0.05 s |
| Home, first render (all 30 days, plain files) | 2.7 to 5.6 s (first table) | 3.5 to 5.6 s (6 loads) |
| Trends, first draw (Daily, 30 points), from opening Trends | about 6 s (first table) | 0.59 to 0.66 s (3 loads) |
| Trends, click one platform (Zepto off), until Trends has redrawn | about 1 s, Weekly (first table) | 1.0 to 1.6 s (6 clicks); of this the Trends redraw is 0.27 to 0.36 s and the rest is Home working out its own page again for all 30 days |

The last three rows were measured after the final review fixes (Home now reuses the numbers it already has for the platform mix, which saves about 0.2 s of each Home render at 30 days). They were taken through the plain static server on port 8000, not the dashboard service, so the page downloads the files uncompressed (18.5 MB); the browser pane was showing. Home's first render is mostly downloading and reading the files. The platform click is now mostly Home: every filter change also works out Home's cards, charts and city table for all 30 days (about 1.1 to 1.3 s), even while Trends is showing.

Weekly is no longer faster than Daily: the time now follows the number of rows in the picked dates, not the number of points, and both cover the same 30 days.

| Check after the fix | Result |
|---|---|
| trends-tests.html | 126/126 (99 old checks plus 27 new equality checks); 140/140 after the final review fixes (product filter equality checks and the no platform check) |
| nav-tests.html | 36/36 |
| settings-tests.html | 28/28 |
| tests.html on the real 1 Oct files (summaries rebuilt, then the 30 days put back) | 187/187 after the final review fixes |
| tests.html (1 Oct numbers) | 39/187, the same checks fail as before the fix (it compares with the 1 Oct check numbers) |

### What the page shows with 30 days

- Daily: 30 points per chart.
- Weekly: 5 weeks (28 Sep, 5, 12, 19 and 26 Oct). The first and last are drawn hollow, as part weeks.
- Monthly: the sales charts show the message that Monthly needs at least 3 months. With All dates, supply (POs from 15 Sep to 30 Oct) covers 2 months, so it shows the same message and does not draw monthly.
- At 375 px wide the charts fit the screen with no sideways scrolling, and labels, buttons and legends stay readable. At desktop width the filter card and the 8 top line charts read well.

### Checks on the 30 day data

| Check | Result |
|---|---|
| Engine tests (tests/engine) | 124 tests, OK |
| Fast suite (11 test files) | 115 tests, OK |
| trends-tests.html | 54/55 as is (its 8 s wait runs out); 99/99 with a 40 s wait |
| nav-tests.html | 35/36 as is (its 6 s wait runs out); 36/36 with a 40 s wait |
| settings-tests.html | 28/28 |
| tests.html (1 Oct numbers) | fails, as expected: it compares with the 1 Oct check numbers and the data now has 30 days |

## 8. First open: latest day first (added 12 Dec 2026)

Home used to download every day of data (5.2 MB compressed, 18 MB plain) and work it all out before it showed anything. Now the build also writes `summaries/latest/`: the sales, listing and size files cut to the latest sales day (657 KB plain, about 200 KB compressed). Home opens on the latest day, draws from those small files, and loads the full files in the background. Until they arrive, the date field is locked to the latest day with the note "Loading other dates…"; every other filter already works. Home also no longer works out its own numbers while another page is open (it does so when you come back).

The first screen uses the same code and the same formulas as before, so its numbers are the full data's numbers for that day. nav-tests checks this: the latest-day files give exactly the same top line, platform table and city table as the full files, for all platforms, one platform, one city and one variant.

Measured through the dashboard service (compressed files) on this laptop, 30 days loaded:

| Step | Before | After |
|---|---|---|
| Data downloaded before Home shows | 5.2 MB | about 200 KB |
| Home first screen | 3.9 s | 0.57 to 0.59 s |
| All dates usable (date field unlocks) | 3.9 s | 2.6 to 2.8 s |
| Trends opened first, first draw | about 4.5 s (estimate: 3.9 s, then the draw) | 3.2 s (it waits for all dates) |
| One platform click on Trends | 1.0 to 1.6 s | about 0.2 s |

Where the old 3.9 s went: page and scripts 0.4 s, download 0.8 s, reading the files 0.5 s, preparing the rows 0.8 s, building the filters and drawing Home with all 30 days 1.3 s.

On a slower network the gain is larger, because the first screen needs about 200 KB instead of 5.2 MB. Opening Trends first still waits for every day; the planned API work removes that.

| Check | Result |
|---|---|
| tests.html on the real 1 Oct files | 187/187 |
| nav-tests.html | 52/52 on 1 Oct and on 30 days (16 new checks) |
| trends-tests.html | 140/140 on 30 days |
| settings-tests.html | 28/28 |
| Python tests (11 files, outside tests/engine) | 118 tests, OK |
