# Settings Page and Google Drive Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An admin links Google Drive folders in Settings; a run picks up only new files, recognises each report from its column headers, loads it, and rebuilds the dashboard numbers.

**Architecture:** A new `engine/` package (source, ledger, recogniser, loader, runner, schedule logic) that reuses the existing `pipeline/`. A small Flask service in `server/` serves `site/` and a settings API. The Settings page in `site/` talks to that API. Scheduling logic is written and tested but never started.

**Tech Stack:** Python 3.14, pandas, openpyxl, SQLite (stdlib), Flask, google-api-python-client with google-auth, `unittest` (the project's runner), plain JS for the page.

**Spec:** `docs/superpowers/specs/2026-12-09-settings-drive-engine-design.md`

## Global Constraints

- Zero spend: free tools only. No Docker, no cloud accounts.
- Tests first. Never edit anything in `tests/golden/`. Check numbers for 1 Oct 2026 must not change (All platforms: GMV 53,83,751; net sales 43,11,630; units 22,586; discount 19.9%; cities 270).
- Discount is a percentage worked out from totals. HUFT products only. Customer-level columns dropped on load.
- Run tests with `python -m unittest discover -s tests -t .`. Every new test folder needs an `__init__.py`.
- `data/` stays out of Git. Also gitignore `config.toml`, `secrets/`, `engine/*.db`.
- The scheduler module is not started by anything. "Run now" is the only trigger.
- Plain words in anything a user reads. No internal target dates in user-facing text.
- Commit steps run only when Nikhil okays committing. Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

Inputs the spec implies but its main tests do not cover. Each has a test in the owning task.

1. Same file name uploaded again with different content: must reload and replace, not double the numbers (Tasks 1, 6).
2. Headers with a UTF-8 BOM, padded spaces, extra columns, or an empty or header-only file: recognise correctly or set aside with a reason, never crash (Task 2).
3. Google-native files (Docs, Sheets), subfolders, and Excel temp files (`~$name.xlsx`) in a folder: skipped or listed as not loaded, never loaded (Tasks 4, 6).
4. A build failure or crash mid-run, and "Run now" pressed twice: no loaded file lost, rebuild retried next run, second press refused with "already running" (Tasks 6, 8).
5. An unreachable or removed folder, a wrong password, and a settings change with no login: other folders still run, 401 returned, nothing leaked (Tasks 6, 8).

---

## File Structure

| File | Responsibility |
|---|---|
| `pipeline/build.py` (modify) | `build(data_dir, out_dir)` callable; `main()` keeps the old behaviour |
| `pipeline/load.py` (modify) | also read `data/inbox/sales/*.csv`; later rows replace earlier ones on the same key |
| `engine/signatures.py` | report types, their required columns, `recognise()` |
| `engine/headers.py` | `read_headers(path)` for CSV and Excel |
| `engine/ledger.py` | SQLite: folders, files seen, runs |
| `engine/sources.py` | `SourceFile`, `LocalFolderSource`, `DriveSource` |
| `engine/loader.py` | `install()` puts an accepted file where the pipeline reads it |
| `engine/runner.py` | `run_once()` |
| `engine/schedule.py` | `next_run_after()`, `latest_due_slot()`, `is_due()`; not wired |
| `engine/config.py` | read `config.toml` |
| `server/app.py` | Flask app: static `site/`, login, settings API, run-now |
| `site/settings.js`, `site/index.html`, `site/styles.css` (modify) | Settings page |
| `site/settings-tests.html` | browser checks for the Settings page |
| `docs/engine-handover.md` | how HUFT runs it and what is not wired |

---

### Task 1: Pipeline reads incoming sales files and can be called with folders

**Files:**
- Modify: `pipeline/build.py`, `pipeline/load.py`
- Test: `tests/test_inbox_sales.py`

**Interfaces:**
- Produces: `pipeline.build.build(data_dir: Path, out_dir: Path) -> None` (same work as today's `main()`, paths as arguments; `main()` calls it with the old constants). `pipeline.load.load_all_offtake(data_dir)` also reads `data_dir/"inbox"/"sales"/*.csv` in file-name order, after the four base files.

- [ ] **Step 1: Write failing tests** in `tests/test_inbox_sales.py`, using small frames written to a temp dir (base file plus inbox files with the same 18 headers as `QC_Offtake_Fact_Zepto.csv`):
  - `test_inbox_file_adds_new_date`: base has 1 Oct; inbox has 2 Oct; result has both dates.
  - `test_same_key_later_file_replaces_earlier`: base row for key (Platform, Date, City, Category, Product ID) has Offtake (Qty) 5; inbox row with the same key has 7; result has one row with 7, not two.
  - `test_blinkit_two_base_files_both_kept`: Blinkit rows in the dog and cat base files on the same date, different keys, all survive.
  - `test_empty_inbox_changes_nothing`: with no inbox folder, output equals the current behaviour.
  - `test_build_accepts_paths`: `build(tmp_data, tmp_out)` on generator output writes `sales.json` into `tmp_out`.
- [ ] **Step 2: Run** `python -m unittest tests.test_inbox_sales -v`. Expected: FAIL (no inbox reading, no `build`).
- [ ] **Step 3: Implement.** In `load_all_offtake`, concatenate base then inbox frames, then `drop_duplicates(subset=TEXT_COLUMNS, keep="last")`. In `build.py`, move the body of `main()` into `build(data_dir, out_dir)`, replacing the module constants inside.
- [ ] **Step 4: Run the whole suite.** Expected: PASS, including `test_check_numbers` unchanged. If the key drops any real base row, the check numbers fail: stop and report.
- [ ] **Step 5: Commit.**

---

### Task 2: Recogniser

**Files:**
- Create: `engine/__init__.py`, `engine/signatures.py`, `engine/headers.py`, `scripts/record_headers.py`, `tests/engine/__init__.py`, `tests/engine/headers.json`
- Test: `tests/engine/test_signatures.py`

**Interfaces:**
- Produces: `read_headers(path: Path) -> list[str]` (CSV: first row; `.xlsx`: first row of the first sheet; strips a BOM and surrounding spaces from each name; raises `ValueError("empty file")` if there is no header row). `REPORT_TYPES: dict[str, frozenset[str]]`. `CANONICAL: dict[str, str]` (type to the file name the pipeline reads, for the overwrite types). `recognise(columns: Iterable[str]) -> Recognition` where `Recognition` is a frozen dataclass `(status: Literal["ok","none","ambiguous"], report_type: str | None, candidates: tuple[str, ...])`.

Rule: a type matches when its required set is a subset of the file's columns. If several match, the one with the most required columns wins. If the top two have the same size, the result is `ambiguous`. No match is `none`.

| Type | Required columns |
|---|---|
| `sales` | the 11 in `pipeline.load.KEEP_COLUMNS` keys |
| `category_offtake_share` | the 11 above plus `Product Title`, `Grammage`, `Brand`, `Item ID`, `State`, `Est. Category Size` |
| `product_master` | `Platform`, `Product ID`, `Brand`, `Product Title`, `Grammage`, `Item ID`, `Own Brand SKU (has Item ID)` |
| `category_size` | `Platform`, `Date`, `City`, `Category`, `Est. Category Size`, `Est. Category Size (SP)` |
| `city_state_master` | `City`, `State` |
| `blinkit_po_dump` | `po_number`, `facility_name`, `po_state`, `item_id`, `units_ordered`, `total_grn_quantity`, `remaining_quantity`, `landing_rate` |
| `blinkit_scorecard` | `po_number`, `po_type`, `po_issue_date`, `facility_id`, `item_id`, `po_qty`, `grn_qty`, `grn_date`, `new_po_status` |
| `instamart_po` | `PoNumber`, `FacilityName`, `PoCreatedAt`, `SkuCode`, `OrderedQty`, `ReceivedQty`, `BalancedQty` |
| `instamart_grn` | `GrnNumber`, `PurchaseOrderNumber`, `SkuCode`, `ReceivedQty`, `InvoiceDate`, `CreatedAtDate` |
| `instamart_inventory` | `StorageType`, `FacilityName`, `SkuCode`, `DaysOnHand`, `OpenPoQuantity`, `WarehouseQtyAvailable` |
| `zepto_po` | `PO No.`, `PO Date`, `Del Location`, `Line No`, `SKU Code`, `Qty`, `Landing Cost` |
| `zepto_grn` | `PO Code`, `Batch ID`, `SKU ID`, `GRN Quantity`, `GRN Date`, `To Store Name` |
| `zepto_inventory` | `City`, `SKU Name`, `SKU Code`, `EAN`, `Units` |
| `b2b_indent` | `Indent Number`, `Invoice/Dispatch Date`, `Partner`, `SKU Code`, `Delivered Qty.`, `Indent Status` |

`CANONICAL` covers `product_master`, `category_size`, `city_state_master`, `category_offtake_share`, the three PO dumps, two GRN dumps, two inventory dumps and `b2b_indent`, using the current names in `data/` (for example `Zepto PO Dump.csv`). `sales` and `blinkit_scorecard` have no canonical name: sales go to the inbox, scorecards keep their own file name.

- [ ] **Step 1: Write `scripts/record_headers.py`.** It reads every CSV and the B2B xlsx in `data/` and writes `tests/engine/headers.json` as `{file_name: {"expected": type, "columns": [...]}}`. Expected types come from a small dict in the script. Run it once. Only column names are stored, no client data.
- [ ] **Step 2: Write failing tests** in `test_signatures.py`:
  - `test_every_recorded_real_header_maps_to_expected_type`: loops `headers.json`; all four offtake files give `sales`; the two scorecards give `blinkit_scorecard`; `QC Category Offtake & Share - All Platforms.csv` gives `category_offtake_share` (not `sales`).
  - `test_unknown_headers_give_none`: columns `["a","b"]` give status `none`.
  - `test_two_equal_matches_are_ambiguous`: a made-up pair of types of equal size (inject a custom `REPORT_TYPES` through an optional `types=` argument).
  - `test_bom_and_padding_stripped`: write a CSV whose first header is `"﻿Platform "`; `read_headers` returns `"Platform"`.
  - `test_extra_columns_still_match`: Zepto offtake headers plus `"New Col"` still gives `sales`.
  - `test_empty_and_header_only_files`: an empty file raises `ValueError`; a header-only file returns headers (recognised normally, the loader handles zero rows).
  - `test_xlsx_headers`: a small workbook written with openpyxl gives `b2b_indent` for the B2B headers.
- [ ] **Step 3: Run.** Expected: FAIL (module missing).
- [ ] **Step 4: Implement** `engine/headers.py` and `engine/signatures.py` as specified. Excel: open with `openpyxl.load_workbook(read_only=True)` and read only row 1.
- [ ] **Step 5: Run** `python -m unittest tests.engine.test_signatures -v`. Expected: PASS.
- [ ] **Step 6: Commit.**

---

### Task 3: Ledger

**Files:**
- Create: `engine/ledger.py`
- Test: `tests/engine/test_ledger.py`

**Interfaces:**
- Consumes: `SourceFile` from Task 4 is not needed here; the ledger takes plain values.
- Produces: class `Ledger(db_path: str | Path)` (`":memory:"` allowed) with:
  - `add_folder(kind: str, ref: str, label: str) -> int`; `folders() -> list[Folder]`; `set_paused(folder_id: int, paused: bool) -> None`; `remove_folder(folder_id: int) -> None`. `Folder` is a frozen dataclass `(id, kind, ref, label, paused)`, `kind` is `"drive"` or `"local"`.
  - `is_final(folder_id: int, file_id: str, checksum: str) -> bool`: true when the latest outcome for that exact file id and checksum is `loaded`, `not_recognised`, `ambiguous` or `unsupported`. `failed` or unseen is false.
  - `record(folder_id: int, file_id: str, name: str, checksum: str, outcome: str, report_type: str | None, reason: str, now: datetime) -> None`.
  - `start_run(now: datetime) -> int`; `finish_run(run_id: int, now: datetime, loaded: int, not_loaded: int, error: str) -> None`; `last_run() -> RunRecord | None`.
  - `files_view() -> dict[str, list[dict]]` with keys `"loaded"` and `"not_loaded"`: the latest row per (folder, file id), each dict `{name, report_type, outcome, reason, at, folder_label}`.
  - `get_flag(name: str) -> bool` and `set_flag(name: str, value: bool) -> None` (used for `needs_rebuild`).

- [ ] **Step 1: Write failing tests:** `test_unseen_file_is_not_final`; `test_loaded_file_is_final_for_same_checksum`; `test_changed_checksum_is_not_final`; `test_failed_file_is_retried` (not final); `test_not_recognised_stays_final_until_checksum_changes`; `test_view_splits_loaded_and_not_loaded`; `test_view_shows_latest_outcome_only` (failed then loaded shows once, under loaded); `test_removed_folder_keeps_history_hidden` (view excludes removed folders); `test_last_run_and_flag_roundtrip`; `test_state_survives_reopen` (file DB closed and reopened).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `sqlite3`, tables `folders`, `files` (append-only rows), `runs`, `flags`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 4: Sources (local folder and Google Drive)

**Files:**
- Create: `engine/sources.py`
- Test: `tests/engine/test_sources.py`

**Interfaces:**
- Produces: frozen dataclass `SourceFile(file_id: str, name: str, modified: str, checksum: str, size: int, supported: bool = True, note: str = "")`. Protocol `Source` with `list_files() -> list[SourceFile]` and `download(file: SourceFile, dest: Path) -> None`. `LocalFolderSource(path: Path)`; `DriveSource(folder_id: str, service_account_file: Path | None = None, service=None)` (the `service` argument lets tests inject a fake).
- Rules: only `.csv` and `.xlsx` files are listed as supported. Names starting with `~$` or `.` are not listed at all. Subfolders are not entered and not listed. Local checksum is SHA-256 of the content. Drive checksum is `md5Checksum`. A Google-native file (mime type starts `application/vnd.google-apps`) is listed with `supported=False`, `note="Google Docs and Sheets files are not supported. Upload the file as CSV or Excel."`. Drive paging follows `nextPageToken`. A missing or unreachable folder raises `SourceError(message)`.

- [ ] **Step 1: Write failing tests:** `test_local_lists_csv_and_xlsx_only`; `test_local_skips_temp_and_hidden_files`; `test_local_ignores_subfolders`; `test_local_checksum_changes_with_content`; `test_local_missing_folder_raises_source_error`; `test_download_copies_bytes`; `test_drive_lists_through_fake_service_with_paging` (fake returns two pages); `test_drive_google_native_file_marked_unsupported`; `test_drive_download_streams_to_dest` (fake `get_media` returning bytes); `test_drive_error_becomes_source_error` (fake raises).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Drive query: `"'<id>' in parents and trashed=false and mimeType != 'application/vnd.google-apps.folder'"`, fields `files(id,name,mimeType,modifiedTime,md5Checksum,size)`. Build the real service from the service-account file only when `service` is not given.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 5: Loader

**Files:**
- Create: `engine/loader.py`
- Test: `tests/engine/test_loader.py`

**Interfaces:**
- Consumes: `CANONICAL`, report type names (Task 2).
- Produces: `install(src: Path, report_type: str, original_name: str, data_dir: Path, now: datetime) -> Path`. Rules: `sales` go to `data_dir/"inbox"/"sales"/<sortable install stamp>__<original_name>` where the stamp sorts in install order even within one second; types in `CANONICAL` overwrite `data_dir/<canonical name>` after moving the old file to `data_dir/"archive"/<stamp>__<canonical name>`; `blinkit_scorecard` is copied to `data_dir/<original_name>`. A file with zero data rows raises `LoadError("The file has headers but no rows.")`. A sales file whose header row passes but whose numeric columns fail to parse raises `LoadError` naming the column.

- [ ] **Step 1: Write failing tests:** `test_sales_goes_to_inbox_in_install_order` (three installs in the same second sort in call order); `test_dump_overwrites_canonical_and_archives_old`; `test_scorecards_keep_own_names`; `test_zero_row_file_raises`; `test_bad_numbers_raise_with_column_name`; `test_failed_install_leaves_existing_file_untouched`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Write to a temp name in the target folder then `os.replace`, so a failure never leaves a half-written file.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 6: Runner

**Files:**
- Create: `engine/runner.py`
- Test: `tests/engine/test_runner.py`

**Interfaces:**
- Consumes: `Ledger` (3), `Source` / `SourceFile` / `SourceError` (4), `recognise`, `read_headers` (2), `install`, `LoadError` (5), `pipeline.build.build` (1).
- Produces: `run_once(*, now: datetime, ledger: Ledger, make_source: Callable[[Folder], Source], data_dir: Path, out_dir: Path, build_fn: Callable[[Path, Path], None] = pipeline.build.build) -> RunReport`. `RunReport` is a frozen dataclass `(loaded: int, not_loaded: int, errors: tuple[str, ...], rebuilt: bool)`.
- Flow: start a run; for each folder that is not paused, list files (a `SourceError` is added to `errors` and the next folder continues); for each file not final in the ledger: unsupported goes to `unsupported`; otherwise download to a temp dir, read headers, recognise (`none` goes to `not_recognised`, `ambiguous` to `ambiguous`, each with a plain reason), install, record `loaded`; any other exception records `failed` with its message. If anything loaded, set flag `needs_rebuild`. If the flag is set, call `build_fn`; on success clear the flag and set `rebuilt`; on failure add to `errors` and leave the flag set. Finish the run.

- [ ] **Step 1: Write failing tests** with a `LocalFolderSource` over temp folders and a fake `build_fn` that records calls:
  - `test_new_files_are_loaded_and_build_runs_once`
  - `test_second_run_does_nothing` (no loads, no build)
  - `test_unrecognised_file_set_aside_with_reason_and_not_loaded_into_data`
  - `test_ambiguous_file_set_aside`
  - `test_same_name_new_content_is_reloaded_and_replaces_rows`: two sales files with the same name; after the second run the inbox holds both and the loaded frame has one row for the shared key
  - `test_failed_file_retried_next_run`
  - `test_unreachable_folder_does_not_stop_other_folders`
  - `test_paused_folder_skipped`
  - `test_build_failure_keeps_loaded_files_and_retries_build_next_run`
  - `test_google_native_file_listed_as_not_loaded`
  - `test_temp_excel_file_ignored`
  - `test_clock_is_passed_in`: recorded times equal the `now` argument
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** as in Flow.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 7: Scheduling logic (standalone, not wired)

**Files:**
- Create: `engine/schedule.py`
- Test: `tests/engine/test_schedule.py`

**Interfaces:**
- Produces, all pure and taking datetimes in the same zone: `next_run_after(now: datetime, run_time: time) -> datetime` (the next slot strictly after `now`); `latest_due_slot(now: datetime, run_time: time) -> datetime` (the most recent slot at or before `now`); `is_due(now: datetime, last_run_at: datetime | None, run_time: time) -> bool` (true when the latest due slot is later than `last_run_at`, or when there has never been a run).
- Nothing imports this module except its test and the server's state endpoint (Task 8), which only reads `run_time`.

- [ ] **Step 1: Write failing tests** for run time 07:00: `test_next_run_today_if_before_slot` (06:00 gives 07:00 same day); `test_next_run_tomorrow_if_after_slot` (07:30 gives 07:00 next day); `test_exactly_on_slot_gives_next_day`; `test_latest_due_slot_before_slot_is_yesterday`; `test_is_due_when_never_run`; `test_not_due_after_todays_run` (last run 07:02, now 15:00); `test_due_after_missed_day` (last run two days ago, now 08:00); `test_month_and_year_rollover` (31 Dec 23:00 gives 1 Jan 07:00); `test_run_time_with_minutes` (07:30).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `datetime.combine`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 8: Config and Flask service

**Files:**
- Create: `engine/config.py`, `config.example.toml`, `server/__init__.py`, `server/app.py`, `server/set_password.py`
- Modify: `requirements.txt` (add `flask`, `google-api-python-client`, `google-auth`), `.gitignore` (add `config.toml`, `secrets/`, `engine/*.db`)
- Test: `tests/engine/test_server.py`

**Interfaces:**
- Consumes: Tasks 3, 4, 6, 7.
- Produces: `engine.config.load(path: Path) -> Config` (frozen dataclass with `admin_password_hash`, `secret_key`, `run_time: time` default 07:00, `data_dir`, `db_path`, `service_account_file`). `server.app.create_app(config: Config, *, build_fn=None, make_source=None) -> Flask` (the two optional arguments are test hooks). `python -m server.set_password` prints a hash to paste into `config.toml`.
- Routes: static files from `site/` at `/site/…`, `/` redirects to `/site/index.html`. `POST /api/login` `{password}` sets a session cookie (200) or returns 401 with a generic message. `GET /api/settings/state` (open to everyone on the network) returns `{admin: bool, running: bool, schedule: {run_time: "07:00", active: false}, last_run: {...}|null, folders: [...], files: {loaded: [...], not_loaded: [...]}}`. Admin only (401 otherwise): `POST /api/settings/folders` `{kind, ref, label}`, `POST /api/settings/folders/<id>/pause` `{paused}`, `DELETE /api/settings/folders/<id>`, `POST /api/settings/run-now`. Run-now starts `run_once` on a background thread guarded by a lock; if one is running it returns 409 `{"error": "A run is already in progress."}`.

- [ ] **Step 1: Write failing tests** with the Flask test client, `LocalFolderSource` and a fake `build_fn`:
  - `test_state_open_to_all_but_admin_false`
  - `test_wrong_password_401_and_no_cookie`
  - `test_right_password_sets_admin`
  - `test_change_routes_need_login` (each of the four returns 401 without a cookie)
  - `test_add_folder_then_run_now_loads_file_and_state_shows_it_under_loaded`
  - `test_unrecognised_file_shows_under_not_loaded_with_reason`
  - `test_run_now_twice_second_gets_409` (the fake build blocks on an event)
  - `test_state_marks_schedule_inactive`
  - `test_static_site_served_and_data_folder_not_reachable` (`/data/QC_Product_Master.csv` and `/../data/` give 404)
  - `test_secret_key_and_hash_never_in_any_response`
- [ ] **Step 2: Run.** Expected: FAIL (`pip install -r requirements.txt` first).
- [ ] **Step 3: Implement.** Use `werkzeug.security.check_password_hash`. The `GET` state endpoint never includes service-account paths.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 9: Settings page

**Files:**
- Create: `site/settings.js`, `site/settings-tests.html`
- Modify: `site/index.html` (replace the `#page-settings` placeholder; remove the Settings link's `side-dot` and "Being built" tag; add `settings.js` after `nav.js`), `site/styles.css`, `site/nav-tests.html` (Settings is no longer a "being built" page), `scripts/build_single_file.py` (add `settings.js`)

**Interfaces:**
- Consumes: the Task 8 API.
- Produces: `window.HUFT_SETTINGS = { load(): Promise<void>, render(state): void, showOffline(): void }`. `render` draws, from a state object only: login box (when `admin` is false), folder list with add form, pause and remove (when `admin` is true), a status line (last run, "Scheduled time 07:00, not switched on yet"), a Run now button, and two sections: **Loaded** (green, class `file-loaded`) and **Not loaded** (red, class `file-not-loaded`, shows the reason). Each section shows a count and a short empty message. `showOffline` shows "The engine is not running, so Settings is read-only. Start the service to link folders." The two sections appear only once at least one folder is linked. Green and red use different keyframe names; the exact animations are Nikhil's later call. Reduced motion turns both off.

- [ ] **Step 1: Write failing checks** in `settings-tests.html` (same style as `nav-tests.html`): `render` with a loaded and a failed file puts one row in each section with the right class; counts match; reason text is visible on the red row; the add form is absent when `admin` is false; no sections are shown with zero folders; `showOffline` text is shown; Run now is disabled while `running` is true.
- [ ] **Step 2: Open** `http://localhost:8000/site/settings-tests.html`. Expected: FAIL.
- [ ] **Step 3: Implement** the page. Fetch with `credentials: "same-origin"`. Any fetch failure calls `showOffline`.
- [ ] **Step 4: Update `nav-tests.html`:** Settings no longer has a dot or "being built" text; the other 30-odd checks stay. Run `nav-tests.html` and `tests.html`. Expected: all pass.
- [ ] **Step 5: Check by eye** at 1440 and phone width: nothing overflows; both sections readable.
- [ ] **Step 6: Commit.**

---

### Task 10: End to end on the check numbers, and handover notes

**Files:**
- Create: `tests/engine/test_end_to_end.py`, `docs/engine-handover.md`

- [ ] **Step 1: Write the test.** Follow the skip pattern in `tests/real_data.py`. Copy the real 1 Oct files from `data/` into a temp "Drive" folder (`LocalFolderSource`) and an empty temp `data_dir`/`out_dir`, run `run_once` with the real `build`, then compare the summary totals with `tests/golden/check_numbers_1oct2026.json` using the same comparison `test_check_numbers.py` uses. A second `run_once` loads nothing and leaves the output byte-identical.
- [ ] **Step 2: Run.** Expected: PASS. A second test uses the synthetic generator for a 3-day set, drops it in two batches (day 1 first, days 2 and 3 later) and checks the later run adds only the new days.
- [ ] **Step 3: Write `docs/engine-handover.md`:** how to start (`pip install -r requirements.txt`, copy `config.example.toml` to `config.toml`, `python -m server.set_password`, `python -m server.app`), how to link a Drive folder (create a service account, share the folder with its email, put the key under `secrets/`), the report types it recognises, what happens to files it cannot recognise, and, clearly, that the 7 AM scheduler logic is in `engine/schedule.py` with tests but is not started by anything.
- [ ] **Step 4: Speed.** Time one run on the full 1 Oct files and add one line to `docs/speed-report.md`.
- [ ] **Step 5: Real Drive check (manual, needs Nikhil's service account).** Link one real folder, run, confirm files show under Loaded or Not loaded. Not automated.
- [ ] **Step 6: Commit.**

---

## Self-review

- **Spec coverage:** folders (T3, T8, T9); only new files (T3, T6); recognition (T2); load into the right place (T1, T5); Settings with loaded and not loaded sections (T9); Run now (T8); scheduling logic tested but unwired (T7, T8's `active: false`); end to end on check numbers (T10); handover (T10).
- **One change from the spec:** a corrected re-upload replaces rows with the same key (platform, date, city, category, product), not a whole platform and date. A Blinkit day arrives in two files (dog, cat), so replacing by platform and date would drop one of them. Rows that vanish in a correction stay. The spec's "my calls" line should be updated to match.
- **Names checked across tasks:** `read_headers`, `recognise`, `REPORT_TYPES`, `CANONICAL`, `SourceFile`, `Source`, `SourceError`, `Folder`, `Ledger`, `install`, `LoadError`, `run_once`, `RunReport`, `build` are used with the same signatures in every task that consumes them.
- **Proportion:** tasks give signatures, test names and rules, not bodies.
