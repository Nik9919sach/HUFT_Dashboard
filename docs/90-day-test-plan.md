# Testing the dashboard on 90 days of data

Written 21 Dec 2026. Branch `scale-test`, cut from `trends-redesign`.

The 90 days of generated data (1 Oct to 29 Dec 2026) are complete in the Drive folder HUFT_Generated_Data. Every day folder has its files, 1,273 files and about 5.7 GB in all. For now we test 3 months only. 6 and 12 months come later.

## How to run it on your PC

Run these from the project folder, in this order. None of them changes your live `huft.db`. They work on a test copy called `huft_90d.db`.

1. **Load.** Press Run now in Settings first, so the engine copies the 90 folders from Drive. Note the time Settings shows. Then

   ```
   python -m scripts.load_90_days --data-dir D:/HUFT_data --db D:/HUFT_data/huft_90d.db
   ```

   It rebuilds the numbers, fills the test database, fills it again and checks that nothing changed. It prints the time and the memory used.

2. **Maths.** Point it at the day folders on your Drive and the test database.

   ```
   python -m scripts.check_90_days --days-dir "G:/My Drive/HUFT_Generated_Data" --db D:/HUFT_data/huft_90d.db --out D:/HUFT_data/test_results
   ```

   It adds up GMV, net sales, units and cities straight from the raw files, with its own code, and compares them with the dashboard for every day, week and month, each platform, the top 3 cities and the biggest brand. It also checks that Trends equals Home, that Kshitij's 1 Oct numbers still come out, and the rules (net sales within GMV, whole units, a city on two platforms counted once). Any mismatch goes to a CSV in the `--out` folder.

3. **Speed on the server.**

   ```
   python -m scripts.scale_test --source D:/HUFT_data/huft_90d.db --out D:/HUFT_data/test_results
   ```

   It times every call that Home and Trends send for 11 typical clicks. A click passes when its slowest call is under 150 ms.

4. **Speed in the browser.** Start the dashboard on the test database (set `data_db` in `config.toml` to the test file, then `python -m api.serve`) and run

   ```
   python scripts/check_trends.py
   ```

   The browser check `test_filter_change_under_200ms_on_30_days` times a filter change.

5. **Many users.**

   ```
   python -m scripts.load_test --db D:/HUFT_data/huft_90d.db --users 10 50 150
   python -m scripts.load_test --db D:/HUFT_data/huft_90d.db --users 50 --with-reload
   ```

   It starts its own copy of the service on port 8099 with throwaway users, so your accounts are not touched. Each pretend user clicks a filter every 3 to 8 seconds. A level passes when 95% of clicks finish within 1 second and nothing fails. The second line also reloads the latest day while people click.

## What the made-up data shows (cloud, 4 cores)

These numbers come from random numbers shaped like the real data (about 4.4 lakh sales rows for 91 days). Your PC and the real data will differ, so read them as an early warning, not as the result.

### One click, server only (first time that filter is clicked)

| Click | Before the fix, ms | After, ms | Slowest call after, ms |
|---|---|---|---|
| Home, latest day | 120 | 54 | 9 |
| Home, last 7 days | 196 | 58 | 12 |
| Home, last 30 days | 485 | 88 | 22 |
| Home, last 30 days, Zepto | 376 | 58 | 15 |
| Home, last 30 days, top city | 375 | 52 | 16 |
| Home, last 30 days, one brand | 673 | 365 | 319 (over the 150 ms target) |
| Home, all dates | 1,345 | 185 | 53 |
| Trends, daily, last 30 days | 258 | 62 | 21 |
| Trends, weekly, last 90 days | 530 | 156 | 86 |
| Trends, daily, all dates | 507 | 103 | 50 |
| Trends, monthly, all dates | 966 | 114 | 66 |

Reading the 90 days into memory after a data load takes about 0.3 s, once.

### Many users (each clicks a filter every 3 to 8 seconds, without a break)

| Users | Typical click, at the start | Typical click, after the first fix | Typical click, now (one batch per click) | Slowest 5% now | Slowest 5% after the first 10 s | Errors |
|---|---|---|---|---|---|---|
| 10 | 0.7 s | 0.06 s | 0.02 s | 0.14 s | | 0 |
| 50 | 30.7 s | 0.6 s | 0.02 s | 0.6 s | | 0 |
| 150 | did not finish | 1.5 s | 0.02 s | 1.8 s | 0.05 s | 0 |

10 and 50 users pass. With 150 users the slow end is the first 10 seconds only, when 150 people start within 3 seconds and nothing is worked out yet. After that 95% of clicks finish within 0.05 s.

With the data reloaded every 5 seconds while 20 people click (much more often than the real daily load), no click mixed answers from two loads, because one batch reads one snapshot of the data.

## What changed in the code (branch `scale-test`)

Every Home and Trends answer was checked against the code before the change, for 274 calls over 16 filters. All 274 came out byte for byte the same. All 313 Python tests pass.

1. **Adding up with numpy.** The rows are added up in the same order as before, so every total is the same number to the last digit, just much faster.
2. **Groups worked out once.** Region, day, week and month are worked out once per city or date, not once per row.
3. **Answers kept per data load.** The 14 Home widgets of one click share their totals, and the next person who clicks the same filter gets them at once. New data clears them.
4. **Day totals held in memory.** The service reads the day totals once after each data load, and every date range is then a slice of them. A click over 3 months costs about the same as over 30 days.
5. **Connection limit 1,000.** Waitress allowed 100 open connections, full at about 17 people. `api.serve` now allows 1,000.
6. **Fewer writes per call.** The sign-in check now writes "last used" at most every 15 seconds instead of on every call, and the data version is read on the call's own connection.
7. **One call per click.** The page (`site/api.js`) now sends the widget calls of one click together as one `POST /api/v1/batch`. Each widget still gets its own answer or its own error, and keeps its Retry. Page permissions and the rate limit are checked per widget. If the batch itself fails, or the server is older, each widget is sent on its own as before. Every answer of a batch reads one snapshot of the data. 162 batched answers were checked against the old single calls, all the same.
8. **Browser tests.** The three checks that fail or slow one widget on purpose (`tests/ui/test_trends_page.py`) now do it inside the batch too, through `fail_calls` and `slow_calls` in `tests/ui/conftest.py`. They need your PC to run.

## Still open

1. **Brand filter, first click.** About 0.3 to 0.45 s on the first click of a brand, because it reads the product rows from disk. Cached after that.
2. **Browser checks on your PC.** `python scripts/check_trends.py` (the page code changed, so these need a run).
