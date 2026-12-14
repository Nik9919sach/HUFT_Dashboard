# HUFT Dashboard: SQLite, widget APIs and sign-in layer (draft v2 for approval)

Status: DRAFT v2. Nothing is built. Start only after Nikhil approves.
Written: 14 Dec 2026. Based on the code on `test-v1` (commit 8642bf0).
v2 changes (from Nikhil's feedback): one API per widget and per chart, so one failure never blanks a page; a detailed endpoint list; a sign-in and permission layer.

## 1. Goal

Every number comes from the server. The page loads no data files, so it opens in under a second and stays fast as days pile up. Each card, table and chart asks for its own numbers, so a failure stays inside one widget.

Targets (30 days now; re-tested at 90 days and 1 year of generated data):
- Page shell and default view visible: under 1 s on this laptop, with network delay added.
- Each widget: its numbers back in under 150 ms on the server. A filter click redraws every widget in under 400 ms.
- Response sizes: each widget under 30 KB compressed; most under 5 KB.

Rules that do not change (CLAUDE.md): GMV at MRP; discount always a percentage worked out from totals, never averaged; HUFT products only; no customer columns; 1 Oct check numbers match to the rupee; `tests/golden/` is never edited; free tools only.

## 2. How the system fits together

```
Drive / local folder -> engine -> huft.db  (sales data, read-only for the API)
                                    ^
Browser -- /api/v1/... --> Flask (waitress) -- sign-in layer -- widget endpoints
                                    |
                                  auth.db  (users, sessions, audit; the only file the API writes)
```

- **Two database files.** `huft.db` holds business data and is opened read-only by the API. `auth.db` holds users, sessions and the audit log. A bug in a data call can never touch either user accounts or data.
- Both live outside the project, in `D:/HUFT_data/`. Neither goes to Git.
- The engine is the only writer of `huft.db`. It replaces one day's rows inside one transaction, so a day loaded twice never doubles, and a failed file leaves the data as it was.
- Run with `waitress` (free, works on Windows) with 16 threads, so many widget calls run at the same time.

## 3. Database (`huft.db`)

| Table | One row per | Columns |
|---|---|---|
| `fact_sales` | date x platform x city x variant (rows that sold) | gmv, net_sales, units, units_without_discount, osa_x_units, osa_units, listing_sum, listing_count |
| `fact_listing` | date x platform x city x brand x category | listing_sum, listing_count (includes rows where nothing sold, as in the Excel) |
| `fact_size` | date x platform x city x category | category_size_sp (only where HUFT sold at least 1 unit) |
| `fact_supply` | PO date x platform x warehouse city | pos_raised, po_lines, units_ordered, units_dispatched, units_received, closed_ordered, closed_received, units_lost, days_sum, days_lines |
| `dim_product` | platform x variant | variant number, brand, category, variant name, group |
| `dim_city` | city | state, region, latitude, longitude |
| `meta` | key | data_version, last_run_at, min_date, max_date, row counts |

Same grains as today's summary files (`pipeline/summaries.py`), so the data is already known to be right. Indexes: `fact_sales(date, platform, city)`, `fact_sales(platform, product, date)`, `fact_listing(date, platform, city, brand, category)`, `fact_size(date, platform, city, category)`, `fact_supply(po_date, platform, city)`.

Growth: a year is about 2.3 million sales rows, fine for SQLite. If a measured query is slow, a small `rollup_day` table (date x platform x city, no product) is added for the clicks with no product filter. It is built only if measurements ask for it.

## 4. The request every widget sends

One filter format, sent by every widget call:

```json
{ "from": "2026-10-30", "to": "2026-10-30",
  "platforms": ["Blinkit", "Zepto"], "cities": null,
  "brands": ["KAGEN NATIT"], "categories": null, "products": null }
```

- `null` means "no filter". An empty list means "nothing picked" and returns an empty result with a plain message (today's rule).
- Region and state picks are turned into a city list by the page, as now.
- All data calls are `POST` with a JSON body (a city list can hold 270 names). They only read data.
- The server checks every value against `dim_*`, rejects unknown values with 422, and caps list sizes (cities 400, products 2,000). SQL parameters are always bound, never pasted.

Every response uses one envelope:

```json
{ "ok": true, "request_id": "r_8f3a", "data_version": 42, "took_ms": 38, "data": { } }
```
```json
{ "ok": false, "request_id": "r_8f3b", "error": { "code": "BAD_FILTER", "message": "Unknown city: Dehli" } }
```

| Status | Meaning |
|---|---|
| 200 | Done |
| 401 | Not signed in or session ended |
| 403 | Signed in but no permission, or the anti-forgery header is missing |
| 422 | Filter is not valid |
| 429 | Too many calls; `Retry-After` says when to try again |
| 500 | Server problem inside this one widget |
| 503 | Database busy; the page retries once |

## 5. The endpoint list

Base path `/api/v1`. "Perm" is the permission the signed-in user needs (section 7).

### 5.1 Sign-in and account

| Call | Perm | What it does |
|---|---|---|
| `POST /auth/login` | public (rate limited) | Checks user and password, sets the sealed session cookie, returns name, role, allowed pages and the anti-forgery token |
| `POST /auth/logout` | signed in | Ends the session on the server |
| `GET /auth/me` | signed in | Who am I, which pages I may open, fresh anti-forgery token. The page calls this on open to know whether to show the login screen |
| `POST /auth/password` | signed in | Change own password |

### 5.2 Page set-up (each loads independently; a failure only disables its own control)

| Call | Perm | Returns |
|---|---|---|
| `GET /meta/version` | any | `data_version`, newest date, last run time. Tiny; the page polls it every 5 minutes and offers "New data is in, refresh" |
| `GET /meta/platforms` | any | Platforms in display order, which ones have supply data |
| `GET /meta/dates` | any | First, last and latest date; which dates have sales; which have supply |
| `GET /meta/locations` | any | Region > state > city tree with coordinates |
| `GET /meta/products` | any | Brand > category > variant tree |

The page keeps the last good copy of these in the browser (they hold no business numbers), so if one fails the page still opens with the saved options and a small "options may be out of date" mark.

### 5.3 Home (`page:home`)

| Call | Widget it feeds |
|---|---|
| `POST /home/cards/sales` | The 8 top-line cards: GMV at MRP, net sales, discount, units sold, units without discount (estimate), ASP, cities where sold, average transaction quantity |
| `POST /home/cards/market` | Share of HUFT units, contribution to category |
| `POST /home/cards/availability` | Weighted OSA, dark store listing, out-of-stock rate |
| `POST /home/cards/supply` | POs raised, units ordered, received rate, units lost, days dispatch to GRN |
| `POST /home/platform-table` | Platform table, one row per picked platform |
| `POST /home/platform-mix` | Platform mix headline and shares |
| `POST /home/city-table` | City table. Accepts `sort`, `limit`, `offset`; default all cities that sold, by net sales |
| `POST /home/charts/platforms` | Net sales by platform bars |
| `POST /home/charts/regions` | Net sales by region bars |
| `POST /home/charts/top-cities` | Top cities bars |
| `POST /home/availability/by-platform` | Availability tab, platform split |
| `POST /home/availability/by-region` | Availability tab, region split |
| `POST /home/availability/low-cities` | Availability tab, cities with the highest out-of-stock rate |
| `POST /home/supply/by-platform` | Supply tab, platform split |
| `POST /home/supply/by-warehouse` | Supply tab, warehouse city table |
| `POST /home/insights` | "What stands out" list (rules from `site/insights.js`, moved to the server) |
| `POST /home/detail/metric/{key}` | The detail window of a card, opened on click |
| `POST /home/detail/city/{city}` | The detail window of a city row, opened on click |

The exact widget list is checked against `app.js` in phase 0, and any card or table I missed gets its own endpoint the same way.

### 5.4 Trends (`page:trends`)

Request: the standard filter, plus `grain` (`day`, `week`, `month`) and Trends' own `from` and `to`. Every chart call returns the same `periods` list (label, start, end, `partial`) and its own series, so a chart can draw without any other chart.

| Group | Calls (one per chart) |
|---|---|
| Top-line metrics (8) | `POST /trends/sales/gmv_mrp`, `/net_sales`, `/discount_pct`, `/units_sold`, `/units_without_discount`, `/asp`, `/cities_where_sold`, `/atq` |
| Net sales tree (3 more) | `POST /trends/tree/aov`, `/orders`, `/units_per_order`. Net sales and ASP in the tree reuse the two calls above |
| Availability by platform (3) | `POST /trends/availability/osa`, `/listing`, `/out_of_stock` |
| Supply (3) | `POST /trends/supply/units_ordered`, `/received_rate`, `/units_lost`. Blinkit is left out, with the same note as Home |
| Coverage (1) | `POST /trends/coverage`: how many months of sales and supply exist, so Monthly can show "needs 3 months" without drawing |

That is 18 calls and 18 independent charts. If `/trends/sales/asp` fails, the other 17 still draw and ASP shows a small "Couldn't load, retry" card.

Orders still means selling cities (your Excel's rule). Every value comes from the same function as the matching Home call over the same date range, so Trends and Home cannot disagree.

### 5.5 Settings (`page:settings`, admin only)

The current admin calls move under `/api/v1/admin`, unchanged in behaviour:

| Call | What it does |
|---|---|
| `GET /admin/state` | Linked folders, last run, loaded and failed files |
| `POST /admin/folders` | Link a folder |
| `POST /admin/folders/{id}/pause`, `DELETE /admin/folders/{id}` | Pause or remove a folder |
| `POST /admin/run` | Run now |
| `GET /admin/users`, `POST /admin/users` | List users, add a user |
| `PATCH /admin/users/{id}` | Change role or allowed pages, disable, reset password |
| `GET /admin/audit` | Who signed in, failed attempts, admin actions (filter by date and user) |

### 5.6 Forecast (later)
`/api/v1/forecast/...` is reserved for page 2, and follows the same pattern: one call per widget.

## 6. Keeping one failure from breaking the page

This is the main reason for splitting the calls.

**In the page**
- Every widget is a small unit: its own call, its own loading state, its own error state. The page shell and filter bar never wait for a widget.
- The calls for a click go out together and are handled with `Promise.allSettled`, so each widget draws the moment its own answer arrives. One that fails does not stop the others.
- Widget states: **loading** (a skeleton, with the old numbers kept dimmed), **ready**, **couldn't load** (a small card with a Retry button and a short reason), **old numbers** (shown when a refresh fails after one success, tagged "last updated 10:42").
- One automatic retry after 400 ms for network errors and 503. No retry for 401, 403, 422. A 401 shows the sign-in screen without losing the filters.
- A 10 s timeout per widget. A click that is overtaken by a newer click is cancelled, so slow old answers never overwrite new ones.
- The page never needs `/meta/*` to be fresh to open. It falls back to the saved options.

**On the server**
- Each endpoint runs inside its own error guard, logs the problem with the `request_id`, and answers with the standard error. One broken query cannot stop another endpoint.
- Widgets in one click share work. The first call works out the totals for that filter and keeps them for a few seconds, so the other calls reuse them and the database is read once, not 18 times. The memory cache is keyed by `data_version` plus the request, and clears when new data arrives.
- Slow calls are logged by name, so the slow widget is easy to find.
- `GET /health` (public, no data) says whether the service and both database files are up. `GET /api/v1/admin/health` lists each endpoint's last result and timing.

**Honest limit.** Separate endpoints protect against a bug, a bad filter or a slow query in one widget. They do not help if the service itself is down, because then no call works. For that, HUFT's team should run the service under Windows Task Scheduler or a service wrapper that restarts it, and the handover notes will say how.

## 7. Sign-in and permission layer

**What it protects against:** someone who is not an HUFT user opening the dashboard, a signed-in user reaching a page they should not, stolen or forged login tokens, scripts that scrape every number, and one site forging requests in a user's name.

### 7.1 Who can sign in
- Users are created by an admin in Settings. There is no public sign-up. Up to 150 users.
- Roles: **viewer** (Home, Trends, and later Forecast) and **admin** (everything plus Settings and users). The admin can also limit a user to chosen pages.
- Passwords are stored only as scrypt hashes (comes with Flask, free). The first admin is created with the existing `server/set_password.py` step.
- A new user gets a one-time password and must change it at first sign-in. Password rule: at least 10 characters.
- Single sign-on with HUFT's own account system can replace this at handover. The layer is built so only the login step changes.

### 7.2 The sealed session token
- On login the server creates a session record (random id, user, expiry) in `auth.db`.
- It then **encrypts and signs** a small token holding the session id, user id, role and expiry, using AES with a server-only key (the free `cryptography` package, Fernet). The token is sent as a cookie that is `HttpOnly`, `Secure`, `SameSite=Strict`.
- What this gives:
  - The page's own scripts cannot read it. It is not in `localStorage`, `sessionStorage` or `document.cookie`, and it is not in any URL or request body. Injected script in the page cannot steal it either.
  - It looks like random text, so a user cannot read the role out of it, change the role or extend the expiry. Any change breaks the signature and the server refuses it.
  - It is checked against the server's session record on every call, so Logout, "disable user" and password reset end it at once.
- Sessions end after 30 minutes without use and after 12 hours in total. The key is stored in `config.toml` (kept out of Git) and can be changed to sign everyone out.
- Honest limit: the browser's developer tools can still show an `HttpOnly` cookie to the person who owns that browser. What they see is encrypted text that only the server can read, and it stops working at logout or expiry. Nothing sent to a browser can be completely hidden from the person using it. See 7.5.

### 7.3 Every call is checked
Each endpoint declares the permission it needs, and one shared guard runs before it:
1. Cookie present, decrypts, signature valid, not expired.
2. Session still active in `auth.db`, user not disabled.
3. The user's role and page list allow this endpoint (for example `page:trends`).
4. For `POST` calls: the anti-forgery header matches. The page gets this token from `/auth/me` and sends it as `X-HUFT-CSRF`. With `SameSite=Strict` and a required JSON content type, another website cannot make a user's browser send a valid call.
5. The rate limit passes.

A call that fails any step gets 401 or 403 and no data.

### 7.4 Brute force, scraping and tracking
- **Login:** after 5 wrong passwords in 15 minutes the user and the source address are locked out for 15 minutes. The error message is the same for a wrong user and a wrong password.
- **Rate limits** per user (default 300 calls a minute, 60 for the login group, adjustable in `config.toml`). Over the limit gets 429. A normal Home click is 18 calls, so there is a lot of room, while a script that downloads every filter combination is stopped.
- **Result caps:** lists have a maximum size, and there is no endpoint that returns raw rows. The most detailed answer is one row per city.
- **Audit log** in `auth.db`: sign-ins, failures, lockouts, user changes, folder changes, and a count of calls per user per day. Admins read it under Settings.
- **Response headers:** `Cache-Control: no-store` on data calls, `X-Content-Type-Options`, a strict content security policy for the page, and no wildcard cross-site access.
- **Security of the transport.** All of this assumes HTTPS. On the HUFT server the internal proxy provides it. For your own testing on the home PC, `localhost` over plain HTTP works (a setting turns the `Secure` flag off for local testing only), and a free local certificate tool can be used when the test is shared on a network.

### 7.5 Encrypting the answers themselves (your point about the inspect window)
The numbers must reach the browser as readable values, because the page draws them. So there are two different things to hide, and they get different treatment:

| What | Can it be hidden from a signed-in user? | What I would do |
|---|---|---|
| The sign-in token | Yes, mostly: sealed, HttpOnly, not readable by scripts, ends at logout | Built (7.2) |
| The numbers in the answers | No. The page has to decrypt them to draw them, so the key sits in the page, and anyone with the developer tools can read it | Protected from everyone who is **not** signed in, and limited by rate limits, caps and the audit log for those who are |

If the client still wants the Network tab to show unreadable bytes, I can add an optional "sealed answers" switch: at login the server and page agree a one-session key, the server encrypts each answer with AES-GCM, and the page decrypts it before drawing. It stops a casual look at the Network tab and a copy of the JSON from there. It does not stop someone with the Console, so it must not be sold as protection against a user. It costs about 1 to 3 ms per answer, makes the per-answer cache a little bigger, and adds a code path to test. My advice is to leave it off, and decide in phase 8 after the client sees the rest.

## 8. Where the formulas live

One new Python package, `api/`:

| File | Job |
|---|---|
| `api/db.py` | Opens `huft.db` read-only; creates tables; version steps with `PRAGMA user_version` |
| `api/filters.py` | Checks the filter and turns it into SQL conditions |
| `api/metrics.py` | Totals and every ratio: the only copy of the formulas. Includes the listing rule (whole brand x category picked: exact Excel rule; single variants picked: selling rows only, with `ds_listing_estimate` set) |
| `api/widgets/home_*.py`, `api/widgets/trends_*.py` | One small module per widget group |
| `api/insights.py` | The "what stands out" rules |
| `api/auth/` | Users, passwords, sealed token, guard, rate limit, audit |
| `api/routes.py` | Registers every endpoint with its permission |

`site/metrics.js`, `site/trends-core.js` and `pipeline/formulas.py` stop being formula sources. `site/metrics.js` is deleted after the switch.

## 9. Page changes
- `index.html` no longer loads data. `app.js` becomes a small widget runner: a list of widgets, each with its endpoint, its drawing function and its state. Drawing code for cards, tables, charts and windows is kept.
- A new login screen, a "Sign out" item in the sidebar, and a Users section on Settings. Nothing else changes visually: same layout, wording and colours.
- `trends.js` becomes 18 chart widgets using the same runner.
- Removed after the switch: `summaries/*.json`, `summaries/latest/`, the first-screen fast path, `scripts/build_single_file.py`, `site/metrics.js`, the in-browser caches.

## 10. Proof that the numbers are right
The current JavaScript is the reference until the API matches it everywhere.
1. A script run in the browser against today's page saves the JavaScript's answers for about 60 filter combinations (all platforms, each platform, a city, a region, a brand, a category, a single variant, a whole brand on one platform, nothing picked, one day, part week, whole week), for every Home widget and every Trends chart, into `tests/reference/`. (Node is not installed here, so the browser is the runner.)
2. The API tests run the same requests, endpoint by endpoint, and compare every field: exactly for counts and money, within a tiny rounding gap for percentages.
3. The 187 checks for 1 Oct run through the API. Section 7 of CLAUDE.md stays the final test.
4. Sign-in tests: wrong password, locked out, expired session, changed or forged token refused, role and page limits, missing anti-forgery header refused, rate limit, disabled user cut off at once, logout ends the session.
5. Failure tests in the browser: break one endpoint on purpose, and check the other widgets still draw and the broken one shows Retry.
6. Engine tests (124 today) stay green. New ones: a day loaded twice does not double; a failed file leaves the database as it was; `data_version` goes up.
7. Speed test at 30 days, 90 days and 1 year of generated data, added to `docs/speed-report.md`.

## 11. Build order (each phase ends with a stop for your OK)

| Phase | What | Done when |
|---|---|---|
| 0 | Reference answers saved; widget list checked against `app.js`; new branch cut from `test-v1` | Reference files exist; page still passes 187/187 |
| 1 | Database tables, loader, engine writes to it | Row counts match the summary files; a day loaded twice changes nothing |
| 2 | Sign-in layer: users, sealed token, guard, rate limit, audit, login screen, Users section | All sign-in tests pass; the existing Settings routes sit behind it |
| 3 | `api/metrics.py` and `api/filters.py` | Every reference case matches |
| 4 | Home and Trends endpoints, one at a time | Every endpoint matches its reference; timings in budget |
| 5 | Home page switches to the widget runner | 187/187 through the API; failure tests pass; first view under 1 s |
| 6 | Trends page switches to its 18 chart widgets | Trends equals Home for the same dates and filters |
| 7 | Clean-up and measuring | Old files removed; speed report and handover notes updated |
| 8 | Optional: sealed answers (7.5) | Only if you decide yes |

Each phase follows CLAUDE.md: tests first, `tests/golden/` untouched, one commit per phase.

## 12. Decisions I need from you
1. **Approve the design**, or tell me what to change.
2. **Users.** Is admin and viewer enough, with an admin picking pages per person? Or should HUFT's own login replace this at handover (I would build it so that swap is easy)?
3. **Sealed answers** (7.5): leave off for now and decide in phase 8? I recommend yes.
4. **Vercel demo.** A static page cannot call this API or sign anyone in. I recommend leaving the current Vercel demo as it is and showing the new version from your PC.
5. **Formulas move to Python**, and `site/metrics.js` is deleted at the end. Please confirm.
6. **Branch.** This worktree has only the first commit. I would cut a new branch from `test-v1` before phase 0.

## 13. Risks I can already see
- The listing rule (exact for whole groups, estimate for single variants) is the most intricate part of the current code and gets its own reference cases.
- Trends at a year of data needs grouped queries; `rollup_day` is the planned fix if they are slow.
- About 18 calls per Home click is a lot for the browser's six-connection limit. The shared per-click result keeps each call fast, and the plan measures it. If it is a problem, the same endpoints can be served over HTTP/2 from HUFT's proxy.
- A signed-in user can always read their own answers (7.5). That is a limit of every web dashboard, and the client should hear it plainly.
- A login layer means someone must own user management at HUFT after handover.
