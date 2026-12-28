# Putting the dashboard on Vercel: final plan

28 Dec 2026. One link that works at any time, with the laptop off. Free plans only.

## What will be online

| Part | Online |
|---|---|
| Home, Trends | All of it, Oct 2026 to May 2027 |
| RCA | All of it: start a case, run again, notes, real cause, status, owner, due date, recheck, Excel, alerts switch, marked events |
| Sign-ins | All of it: accounts, passwords, lockout, audit log |
| Settings | View only: days held, past runs, files, Excel log. Loading files stays on the main computer |
| Forecast | Not part of this phase (the "being built" page stays) |

## Where each kind of data lives

| Data | Place | Why |
|---|---|---|
| Sales, listing, supply, stock | A small copy of huft.db, made on the main computer, kept in private Vercel storage and packed into each deployment | Only ever read online. No value changes: the copy is checked against the original |
| RCA cases, notes, actions, rechecks, events, alerts | Supabase (Postgres), Mumbai | Vercel keeps no files, so anything people save needs a real database |
| Accounts, sessions, lockout, audit log | Supabase, same database | Same reason |
| Settings history | Goes with the sales copy | Read only online |

Nothing about sales goes to GitHub: the repository is public.

## Steps

1. **Small sales copy.** scripts/build_online_data.py. City, product and date names become numbers;
   views with the old table names keep every query as it is. The tables held in memory are saved
   ready made, so a start does not work them out again. Check: every row equals the original.
2. **Saved data on Supabase.** api/pg.py lets the same RCA and sign-in code run on SQLite (laptop) or
   Postgres (online). The same tests run on both.
3. **Existing data moves over.** scripts/copy_saved_data.py copies cases, notes, actions, events and
   accounts up, and a second command brings a backup back down.
4. **Settings view only.** One switch in the config hides Run now, Stop, Rebuild and folder changes,
   and the server refuses those calls too.
5. **Vercel wiring.** index entry point, vercel.json, a build step that fetches the sales copy.
6. **Private preview first.** Compare Home, Trends and RCA answers with the laptop. Time the first
   visit after a quiet spell. Save a case, redeploy, and check it is still there.
7. **Go live**, then the mentor account.

New daily files later: Run now on the main computer, then one publish command.

## Vercel's real limits, found on 28 Dec

- Our code and data together must stay under about 225 MB. Ours is 164 MB for eight months.
- Python packages are installed at each start, into the same small temporary disk (about 500 MB).
- So the sales copy is packed tightly (zstd) in two parts. The biggest table is held in memory, not on disk.
- The service sends the page itself. Vercel does not serve files made during the build.
- The build stops with a clear message above 200 MB.

## Keeping it safe

- Row level security is on for every Supabase table with no public access; only the server connects.
- Passwords and keys live only in Vercel's settings, typed there by Nikhil.
- A daily call keeps the free Supabase project from pausing. A backup command saves everything people typed.
- Automatic alerts stay off. The weekly check needs a data run, so it runs at publish time.

## If it does not work out

If the first visit is too slow or a free limit is hit, the same code and the same Supabase database
run on a Google Cloud server. Nothing is thrown away.
