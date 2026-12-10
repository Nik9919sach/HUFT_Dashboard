# Dashboard service and Google Drive engine: how to run it

This is for whoever runs the dashboard on a server: Nikhil's PC for testing, HUFT's internal team after handover.

## What it does

- Serves the dashboard pages.
- **Settings** page: an admin links one or more Google Drive folders and presses **Run now**.
- Each run picks up only files that are new or changed since they were last seen, works out which report each file is from its column headers, puts it where the dashboard reads it, and updates the numbers once at the end.
- The Settings page shows every file in two lists: **Loaded** (green) and **Not loaded** (red, with the reason).

## Start it

1. Install Python 3.11 or newer, then, in this folder:

   ```
   pip install -r requirements.txt
   ```

2. Copy `config.example.toml` to `config.toml`.
3. Make the admin password and paste the two printed lines into `config.toml` under `[admin]`:

   ```
   python -m server.set_password
   ```

4. Start the service and open the address it prints (default http://127.0.0.1:8050):

   ```
   python -m server.app
   ```

   To let others on the same network open it, set `host = "0.0.0.0"` under `[server]`.

`config.toml`, `secrets/`, `data/` and the engine's state file (`engine/state.db`) stay out of Git.

## Link a Google Drive folder

The service signs in to Drive with a **service account**: a robot Google account that can read only the folders you share with it. It is free.

1. In Google Cloud Console (console.cloud.google.com), create a project, then enable the **Google Drive API** for it.
2. Under *IAM and Admin, Service accounts*, create a service account. Open it, go to *Keys*, add a JSON key, and save the file as `secrets/google-credentials.json` in this folder.
3. In Google Drive, share the folder with the daily files with the service account's email address (ends in `iam.gserviceaccount.com`), as Viewer.
4. On the Settings page, sign in, choose *Google Drive folder*, paste the folder's link, and press **Link folder**, then **Run now**.

A folder on the same computer also works (*Folder on this computer*), which is handy for testing without Drive.

## Where the data is kept

The engine keeps its files outside the project folder, in the folder named by `data_dir` in
`config.toml` (for example `D:/HUFT_data`, or a data disk on HUFT's server). Its run history is
the `db_path` file, kept in the same place. The project folder holds only the code and the small
summary files the page reads (`site/summaries/`).

Start the data folder with the base files the pipeline reads: the product master, the city and
state master, the PO, GRN and inventory dumps, the B2B indent file, the warehouse city map and
the 1 Oct offtake files. After that the engine adds to it.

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
| Category offtake and share | added to `inbox/category_offtake_share/`, compressed (not used by the page yet) |
| Product master, city and state list | replace the file in `data/` |
| Blinkit PO dump, Zepto and Instamart PO, GRN and inventory dumps, B2B indent | replace the file in `data/` (they are running snapshots) |
| Blinkit PO fill rate scorecards | kept under their own names in `data/` |

A replaced file is kept in `data/archive/`. A corrected re-upload of a sales or category size file replaces rows with the same platform, date, city, category and product. It never adds them twice. The warehouse to city map (`HUFT_Warehouse_City_Map*.xlsx`) is a set-up file: put it in `data/` once.

## Files it does not load

| Shown as | Why | What to do |
|---|---|---|
| Not recognised | the columns match no known report, or the file is empty | check it is the right export |
| Matches two reports | the columns fit two reports equally | tell the dashboard team |
| Not a CSV or Excel file | a Google Docs or Sheets file | download it as CSV or Excel and upload that |
| Could not load | recognised, but has no rows or bad numbers | fix the file and upload it again |
| Will try again next run | Drive or the disk failed while copying | nothing, the next run retries it |

A file that was not loaded is looked at again only when its content changes. Files in folders inside a linked folder (for example one folder per day) are read too, and are shown with their folder, such as `2026-10-02/Zepto.csv`. Excel lock files (`~$…`) and hidden files and folders are ignored.

## The 7 AM daily run: written, not switched on

`engine/schedule.py` holds the timing logic, with tests in `tests/engine/test_schedule.py`:

- `next_run_after(now, run_time)` gives the next run time.
- `is_due(now, last_run_at, run_time)` is true when a run should happen now, including catching up after the machine was off.

Nothing in the app calls it yet; **Run now** is the only trigger. To switch it on, either call `engine.runner.run_once` at `run_time` from the server's own scheduler (for example Windows Task Scheduler or cron), or have the service check `is_due` every few minutes. The run time is `run_time` in `config.toml`.

## Tests

```
python -m unittest discover -s tests -t .
```

The engine's tests are in `tests/engine/`. The end-to-end test drops the real 1 Oct files into a folder, runs the engine, and checks the numbers against the frozen check numbers. Browser checks: `site/settings-tests.html` and `site/nav-tests.html`.
