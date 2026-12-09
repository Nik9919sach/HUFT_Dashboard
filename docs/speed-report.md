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
