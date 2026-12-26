# Dashboard service and Google Drive engine: how to run it

This is for whoever runs the dashboard on a server: Nikhil's PC for testing, HUFT's internal team after handover.

## What it does

One service does everything, from one address and one sign-in:

- Serves the dashboard pages (Home, Trends, Settings) and the numbers behind them.
- **Settings** page (redesigned 23 Dec 2026): the run on the left, four tabs on the right.
  - **Run card**: the five steps of a run (Finding files, Checking what is new, Copying new files, Rebuilding numbers, Filling the dashboard), a bar with the share done and the time left, the file being read now, **Run now** and **Stop after this file**.
  - **Status**: last finished run, next daily run, how many days the dashboard holds, the code version, and a red note when something needs you (a restart after new code, a problem in the last run). **Rebuild everything** reads every file again and rebuilds every day, for when a number looks wrong.
  - **This run**: every new or changed file as it loads, with what happened to it.
  - **Files**: every file, one group per day folder, with a search box and a Not loaded filter.
  - **Run history**: one row per run (when, started by, new, changed, skipped, failed, time). A row opens that run's files. **Download log as Excel** gives the same as a file (sheet Runs and sheet Files).
  - **Folders**: link a folder, **Test folder** first (how many files, how many day folders, how big), pause, unlink (asked inside the page).
- **The daily run** starts by itself at `run_time` (07:00 by default). It also catches up a day the computer was off, and tries again an hour after a run with a problem.
- Each run picks up only files that are new or changed since they were last seen, works out which report each file is from its column headers, rebuilds the numbers, and **fills the dashboard's database**. The open dashboard shows the new days on its next click. No restart, no extra command.
- When the service starts, it fills in any days the dashboard's database is missing.

## Why runs are fast now (23 Dec 2026)

- A file on this computer with the same size and modified time as last run is skipped without being opened. Only new or changed files are read to work out a checksum. Before this, every run read every file from start to end (5.7 GB for the 90 day folder), which is why a run looked stuck on the old file count. The first run after this update reads each file once more to note its size and time.
- The rebuild keeps the stacked sales table in `data_dir/cache/` and reads only the sales files added since the last build. If an older file changes, or the code changes, it reads them all again.
- Filling the dashboard's database writes only the days whose rows changed (each day's rows have a fingerprint in the `fill_days` table).
- The result is the same as rebuilding everything: this was checked on 30 days of generated data, every summary file byte for byte and every database table row for row.
- Stop ends a run after the file it is on. Files already copied stay loaded, and the next run does the rebuild.

Timings in the cloud on generated data: a run with nothing new, about 1 second. Adding 1 day to 30 days, about 33 seconds (copy 6 s, rebuild 19 s, fill 9 s). A first load of 30 days, about 3.5 minutes.

## Start it

1. Install Python 3.11 or newer, then, in this folder:

   ```
   pip install -r requirements.txt
   ```

2. Copy `config.example.toml` to `config.toml` and put a new key in `secret_key` under `[api]` (the file says how to make one).
3. Make the first admin. The same username and password open the dashboard and change Settings:

   ```
   python -m api.create_admin <username> config.toml
   ```

   Other people get their accounts from an admin. A viewer can see Settings only if the admin gives them the Settings page, and can never change it.

4. Start the service and open the address it prints (default http://127.0.0.1:8060):

   ```
   python -m api.serve
   ```

   `python -m server.app` starts the same service, for old notes. To let others on the same network open it, set `host = "0.0.0.0"` under `[api]`.

`config.toml`, `secrets/`, `data/` and the database files stay out of Git.

## After new code arrives

The service keeps running the code it started with. After you pull new code, restart it (stop it with Ctrl+C, then `python -m api.serve` again). Settings says so in red when the folder holds newer code than the service runs, and every run records the code version it ran on.

## Link a Google Drive folder

The service signs in to Drive with a **service account**: a robot Google account that can read only the folders you share with it. It is free.

1. In Google Cloud Console (console.cloud.google.com), create a project, then enable the **Google Drive API** for it.
2. Under *IAM and Admin, Service accounts*, create a service account. Open it, go to *Keys*, add a JSON key, and save the file as `secrets/google-credentials.json` in this folder.
3. In Google Drive, share the folder with the daily files with the service account's email address (ends in `iam.gserviceaccount.com`), as Viewer.
4. On the Settings page, sign in, choose *Google Drive folder*, paste the folder's link, and press **Link folder**, then **Run now**.

A folder on the same computer also works (*Folder on this computer*). A Google Drive for desktop folder such as `G:\My Drive\HUFT_Generated_Data` counts as one, and this is how the dashboard reads Drive today. The direct Drive link is parked for a later talk, so the Settings page shows it as later.

## Where the data is kept

The engine keeps its files outside the project folder, in the folder named by `data_dir` in
`config.toml` (for example `D:/HUFT_data`, or a data disk on HUFT's server). Its run history is
the `db_path` file, kept in the same place. The project folder holds only the code and the small
summary files the page reads (`site/summaries/`).

Start the data folder with the warehouse city map (our own file). With the client's set (Dec 2026)
that is all: the client's daily sales file carries the products, category sizes and states, so the
product master, category size file and city and state list are made from it. With the old layout,
add the product master, the city and state master and the 1 Oct offtake files. After that the engine
adds to it.

The full daily files stay in Google Drive, which is the archive. The engine stores only what the
dashboard uses. A day of sales is 54 MB as delivered and about 0.8 MB as stored: HUFT's
products (plus any product the product master does not know yet, so a new HUFT product is never
lost) and 11 columns, compressed. Customer level columns are never stored.

If a product is later added to the product master as HUFT's, its earlier rows were kept only if
the master did not list it at all. To pick up older rows for it, upload those days again.

## Reports it recognises

| Report | Where it goes |
|---|---|
| Sales (the four Gobble Cube offtake files) | added to `inbox/sales/`, day by day, slim and compressed (HUFT rows and the columns the page uses) |
| Category size | added to `inbox/category_size/`, day by day, compressed |
| Daily sales, all platforms (`QC Category Offtake & Share - All Platforms.csv`, the client's file from Dec 2026) | split on arrival: HUFT rows (rows with an Item ID) and the 11 sales columns to `inbox/sales/`, category sizes to `inbox/category_size/`, its products added to the product master and its cities to the city and state list. The full file (about 110 MB) stays in Drive |
| Product master, city and state list | replace the file in `data/` |
| Blinkit PO dump, Zepto and Instamart PO, GRN and inventory dumps, B2B indent | replace the file in `data/` (they are running snapshots) |
| Blinkit PO fill rate scorecards | kept under their own names in `data/` |

A replaced file is kept in `data/archive/`. A corrected re-upload of a sales or category size file replaces rows with the same platform, date, city, category and product. It never adds them twice. The warehouse to city map (`HUFT_Warehouse_City_Map*.xlsx`) is a set-up file: put it in `data/` once. The client can add a warehouse at any time. Every rebuild lists the warehouses in the supply files that the map lacks (Settings, Files tab, "Warehouses not in the city map", with the city the dashboard guesses for each now); `python -m scripts.check_warehouses --data-dir <data folder>` prints the same list. Add them to the map's Warehouse map sheet and press Run now.

## Files it does not load

| Shown as | Why | What to do |
|---|---|---|
| Not recognised | the columns match no known report, or the file is empty | check it is the right export |
| Matches two reports | the columns fit two reports equally | tell the dashboard team |
| Not a CSV or Excel file | a Google Docs or Sheets file | download it as CSV or Excel and upload that |
| Could not load | recognised, but has no rows or bad numbers | fix the file and upload it again |
| Will try again next run | Drive or the disk failed while copying | nothing, the next run retries it |

A file that was not loaded is looked at again only when its content changes. Files in folders inside a linked folder (for example one folder per day) are read too, and are shown with their folder, such as `2026-10-02/Zepto.csv`. Excel lock files (`~$…`) and hidden files and folders are ignored.

## The daily run

The service checks every 5 minutes whether a run is due (`engine/service.py`, `Scheduler`, using `engine/schedule.py`). The run time is `run_time` under `[engine]` in `config.toml`. The service must be running for the daily run to happen, so on a server start it with the machine (for example with Windows Task Scheduler, "At startup").

## Tests

```
python -m pytest
```

The engine's tests are in `tests/engine/`, the one-service tests in `tests/api/test_one_service.py`. The end-to-end test drops the real 1 Oct files into a folder, runs the engine, and checks the numbers against the frozen check numbers. Browser checks: `site/settings-tests.html` and `site/nav-tests.html`.
