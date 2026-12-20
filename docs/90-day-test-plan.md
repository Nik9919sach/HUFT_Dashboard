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

## What the made-up data already shows (cloud, 4 cores)

These numbers come from random numbers shaped like the real data (about 4.4 lakh sales rows for 91 days). Your PC and the real data will differ, so read them as an early warning, not as the result.

| Click | All calls, ms | Slowest call, ms | Result |
|---|---|---|---|
| Home, latest day | 120 | 21 | PASS |
| Home, last 7 days | 196 | 36 | PASS |
| Home, last 30 days | 485 | 96 | PASS |
| Home, last 30 days, one brand | 673 | 478 | FAIL |
| Home, all dates | 1,345 | 291 | FAIL |
| Trends, weekly, last 90 days | 530 | 335 | FAIL |
| Trends, monthly, all dates | 966 | 654 | FAIL |

| Users | Typical click | Slowest 5% | Errors |
|---|---|---|---|
| 10 | 0.7 s | 11.3 s | 0 |
| 50 | 30.7 s | 33.8 s | 0 |

With waitress's default limit of 100 open connections (what `api.serve` uses today), 50 users also got 202 failed calls. Each browser keeps up to six connections open, so the limit is reached at about 17 people.

Why many users slow it down so much: the server adds up the numbers in Python, and Python runs one calculation at a time even with 16 threads. Each of the 14 Home widgets adds up the same rows again, so one Home click over 30 days costs about half a second of work. A second person clicking the same filter does all of it again.

## Fixes to consider (not built yet)

1. Keep each finished answer for its filter and data load, so a repeated click costs nothing.
2. Let the database do the adding up. SQLite does it in fast compiled code and can work on several requests at the same time.
3. Work out the totals once per click and let every widget read them, instead of each widget adding up again.
4. Raise the service's connection limit from 100 to about 1,000.
5. Send 3 or 4 calls per page instead of 29.
