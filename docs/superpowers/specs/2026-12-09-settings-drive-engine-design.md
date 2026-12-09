# Settings page and Google Drive upload engine: design

Status: draft for Nikhil's approval. Nothing is built yet.

## Intent and the why

Today the team drops report files into `data/` by hand and rebuilds. The client wants this to happen by itself. An admin links one or more Google Drive folders in Settings. On each run (for example 7 AM daily) the engine picks up only files that arrived after the last run, works out which report each file is from its column headers (for example the Blinkit sales dump), and loads it in the right place.

The project will be handed to HUFT's internal team, who will host it on their own server. So this must be portable and self-contained, and it must not depend on accounts owned by us.

## Goals

- Admin can add, remove and pause Drive folders in Settings.
- A run picks up only new or changed files, never the same file twice.
- Each file is recognised by its headers, with no reliance on the file name.
- Recognised files go to the right report and update the dashboard numbers.
- Settings shows: linked folders, last and next run, every file seen with what it was decided to be, and any file it could not recognise.
- "Run now" button for an admin.
- The scheduling logic (when is the next run, what counts as new, catch-up after a missed run) is written and tested. It is testable without Google Drive, using a local folder as a stand-in source.

## Non-goals

- Making a 7 AM run actually fire on Nikhil's home PC. HUFT will test scheduling on their own machine.
- Wiring the scheduler into the app. The scheduling logic and its tests are written as a standalone module, but nothing starts it. Nikhil will say when HUFT wants it connected. ("Run now" still works.)
- Single sign-on or company login. Handover item.
- Docker, cloud accounts, or any paid service.
- Pages 2 and 3 (forecasting, automated root-cause alerts). The report types they need are recognised and stored, but not used yet.

## Anti-goals (a failure even if it technically works)

- Guessing a file's type. An unrecognised or ambiguous file is set aside and shown in Settings, never loaded.
- Loading the same file twice, or a corrected re-upload doubling a day's numbers.
- Any change to the check numbers for 1 Oct 2026.
- Loading customer-level columns, or non-HUFT products (existing rules in `CLAUDE.md`).

## Constraints

- Zero spend. Plain Python on Windows (home PC for testing) and on HUFT's server later.
- Rules in `CLAUDE.md` still apply: tests first, never edit `tests/golden/`, discount is a percentage worked out from totals, keep `data/` out of Git.
- `CLAUDE.md` section 8 says no backend for page 1. The Settings page needs one. Nikhil to confirm with Akash sir before the build starts.
- Raw files stay in `data/` so everything can be rebuilt from scratch.

## Approaches considered

1. **One self-contained Python service (chosen).** Serves the dashboard and Settings, keeps state in a small SQLite file, runs the engine on its own timer, and takes all setup from one config file. Trades off: we write a little more ourselves, but handover is one folder plus one config file.
2. **Supabase plus GitHub scheduled jobs.** Free and quick, but it leaves HUFT's data in accounts we own and makes handover a migration. Rejected.
3. **Google Apps Script inside Drive.** Close to the files, but runs are capped at about 6 minutes, cannot handle these file sizes well, and would mean rewriting the formulas in JavaScript, risking drift from the checked numbers. Rejected.

## Design (as decided)

**Pieces**

- **Source.** Lists files in a folder with id, name, modified time and checksum, and downloads them. Two versions: Google Drive (a service account; the admin shares the folder with its email address) and a local folder, used for tests and for working without Drive.
- **Ledger.** SQLite table of every file seen: source, file id, checksum, recognised type, outcome, time. "New" means a file id and checksum not yet loaded. This catches late uploads and corrected re-uploads, which a "since last run" timestamp alone would miss.
- **Recogniser.** One header signature per report type (a set of required columns). Reads only the header row, from CSV or the first sheet of an Excel file. Exactly one match: accepted. No match or more than one: set aside as "not recognised".
- **Loader.** Moves an accepted file into `data/` under its report type, then runs the existing pipeline in `pipeline/` to rebuild the summaries. The formulas are not rewritten.
- **Runner.** `run_once(now)` does one full pass: list, filter against the ledger, recognise, load, record. The clock is passed in so tests control time.
- **Scheduler.** Computes the next run time from the configured time, and catches up at start if a run was missed. Tested with a fake clock.
- **Settings page.** Replaces the current "being built" placeholder. Admin password lives in the config file. After a folder is linked or a run finishes, the files are shown in two sections (Nikhil's decision): **loaded** files in green with one animation, and **not loaded** files (failed or not recognised, with the reason) in red with a different animation. The exact animations are decided later; the two-section logic is fixed.

**Report types** (from the 18 files in `data/`): sales (the four offtake files share columns and each row carries its platform, so they are one type), product master, category size, city and state master, the Blinkit, Zepto and Instamart PO, GRN and inventory dumps, the Blinkit fill-rate scorecards, and the B2B indent file.

## My calls (not yet agreed with Nikhil, correct freely)

- A corrected re-upload replaces rows with the same key (platform, date, city, category, product). It is not by platform and date, because a Blinkit day arrives in two files (dog and cat). Rows that vanish in a correction stay.
- Web framework: a lightweight Python one; the builder picks.
- Run time is a config value, default 07:00 local time.
- Failed run: the ledger marks the file as failed with the reason and retries it on the next run. Other files in the run are not blocked.
- Settings changes need the admin password. All other pages stay open on the internal network until HUFT adds their own login.

## Tests (written before code)

1. Recogniser against the header row of every real file in `data/`, plus a few made-up and ambiguous headers.
2. Ledger: same file twice is skipped; changed checksum is picked up; failed file retries.
3. Runner with the local-folder source: new files load, unrecognised files are set aside, a second run does nothing.
4. Scheduler with a fake clock: next run time, missed-run catch-up, daylight-saving not an issue (India has none).
5. End to end: drop the 1 Oct files into a local folder, run once, and the page matches the check numbers in `CLAUDE.md` section 7.

## Left to the builder

File layout, framework, table columns, how Excel headers are read, the exact wording on the Settings page, and what a failed Drive login looks like to the admin.
