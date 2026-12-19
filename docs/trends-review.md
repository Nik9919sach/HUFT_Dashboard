# Trends page: bug log

Each bug names the element, the size where it showed, what was wrong, the fix and the test that guards it.
Every guard test failed before its fix and passes after it.

Where the checks ran: a Node page harness in the cloud that runs the real page code against an API server
with made-up numbers (never client data), plus the Python and Node tests in the repo. Playwright and axe
need Chromium, which can't download in the cloud, so those run on Nikhil's PC.

## Found while building

| # | Element | Size | What was wrong | Fix | Guard |
|---|---|---|---|---|---|
| 0 | `tr-mix`, `tr-discount`, `tr-supply`, `tr-avail`, `tr-movers` | All | The slot in the page and the chart card inside it had the same id, so a test or a click could hit the wrong one | Slots renamed to `*-slot` | `tests/test_trends_page_static.py` (`test_every_slot_trends_draws_into_exists_once`, `test_no_duplicate_ids_in_trends_section`) |
| 1 | `tr-avail-cell` | 768 px and under (narrow cells) | A cell at 79.5% OSA, below the 80% line, read "80" after rounding, so it looked fine while outlined as low | `cellLabel` in `trends-calc.js`: narrow cells round down below the line and up above it, wide cells show one decimal | `site/trends-calc-tests.js` (5 checks), run by `tests/test_trends_calc.py` |
| 2 | `tr-avail-grid` | 320 px | The grid was 328 px wide on a 320 px phone, so the page scrolled sideways | `heatCellWidth` in `trends-calc.js` sizes cells to the space, thin cells get a smaller gap and corner, and the grid scrolls inside its card if it still can't fit | `site/trends-calc-tests.js` (5 checks) and `test_widths` in `tests/ui/test_trends_page.py` |
| 3 | `tr-supply-fill` (any chart) | All | When one answer came back late, the page mixed 14 old periods with 30 new values and the fill rate chart crashed | Answers for a draw are collected first and swapped in together. Old numbers stay on screen, faded, until then | `test_a_late_answer_never_mixes_old_and_new` in `tests/ui/test_trends_page.py` (one API route delayed 700 ms) |
| 4 | `site/trends-tests.html` | All | The test page used an inline script and an iframe. The API blocks both (its CSP and frame rules), so under `python -m api.serve` the page checks never ran | Script moved to `site/trends-tests.js`, the page check opens Trends in its own window | `tests/test_trends_page_static.py` (`test_test_pages_run_under_the_api_server`) |

## Found by the independent review

A separate review agent got only the element list, the brief and the page. It ran the real page code against
the made-up API and read the code. It reported 19 findings, 4 of them high. Numbers matched Home for every
day, week and metric it tried.

| # | Element | What was wrong | Fix | Guard |
|---|---|---|---|---|
| R1 (high) | `tr-headline-2` | OSA up on two platforms and flat on one read "Stock held steady" | New case: "Stock improved on Blinkit and Instamart. Zepto held." | calc test "a rise on some platforms and none falling" |
| R2 (high) | `tr-custom`, `tr-range` | Dates past the data compared 8 days with 42 and showed GMV down 80%. Dates wholly outside showed ₹0 with no hint | Custom dates are kept inside the data and the range line says so. Wholly outside shows "No data in the picked dates" with the data's dates | calc tests for `clampToData`, `test_custom_dates_past_the_data_end_at_the_last_day` |
| R3 (high) | Every Recharts chart | No chart could take keyboard focus | Recharts keyboard layer on every time chart (Tab to the chart, arrow keys step through the days), focus ring | `test_every_time_chart_takes_focus_and_has_a_summary`, static check |
| R4 (high) | `tr-avail-cell` | Hover only, value never showed on keyboard focus. Cell text 11 px | One tab stop for the grid, arrow keys, Home and End move between cells and show the value. Text 12 px | `test_heat_cells_work_from_the_keyboard`, static check |
| R7 | `tr-headlines`, `tr-kpis`, `tr-tree-open` | When Home's numbers failed, headlines stayed as skeletons forever, tiles showed "–" with no word, and the open chart vanished though its own numbers loaded | Headlines show the error with Retry, tiles say so, the open chart stays | `test_cards_failure_shows_retry_and_keeps_the_open_chart` |
| R8 | Every chart's label | Screen readers heard a list of line names | One line summary: first, last, highest and lowest value. Dumbbells got a label too | calc tests for `lineSummary`, the focus test above |
| R9 | Buttons on phone | Table, Copy, legend, Close and switches were about 24 px tall, mover rows 36 px | 44 px on phones and touch screens | `test_touch_targets_on_a_phone` (320 and 390 px) |
| R10 | `tr-avail-grid` at 320 px | Cells shrank to 5 px and the row names scrolled away with the grid | Cells stay at least 12 px and the grid scrolls inside its card, row names stay put | calc test for `heatCellWidth`, the widths test |
| R12 | `tr-headline-0` | Sales up from zero read "held steady" | "Net sales started" and "No sales in either period" | two calc tests |
| R13 | `tr-discount` axis | Whole number % ticks could repeat (17%, 17%, 18%) | Axis shows one decimal when a tick is not whole | Seen on his PC only |
| R14 | Empty states | Said nothing about what to change | "Try a longer range, or all cities and products." | Read in the harness |
| R16 | `tr-tree-sentence` | Named "the fall" for a 0.2% move | Quiet when net sales held within 2%, as the headline says | calc tests for `treeNote` |
| R17 | Wording | "₹76,923 INR per order", OSA unit starting with "%", orders note always "a little above", supply table "PO date" by week, "All" against "All picked platforms" | Fixed each | Read in the harness |
| R18 | Small text and thin lines | Badges, units, tags and hints at 10 to 11 px; ghost spark, grey tree links and the 85% line at 1.5 px | 12 px and 2 px on Trends only, so Home looks the same | `test_no_text_under_12px_on_trends`, static check |

Left as they are, with the reason:

- R5, the monthly gate counts calendar months touched (31 Oct to 1 Dec passes). This is the rule in the agreed spec and the server applies it the same way. Tightening it needs a server change, which this redesign keeps out of scope.
- R6, weekly ghost lines line up week by week, so a part week can sit on a full week. The current part weeks are marked, the ghost's are not yet. A fair fix needs a decision on how to compare part weeks.
- R11, a filter change took 435 to 460 ms for the reviewer and 180 to 306 ms for me, on made-up data. Most of it is 29 API calls. Getting under 200 ms needs fewer, bigger API answers, a server change. To be measured on his PC by `test_filter_change_under_200ms_on_30_days`.
- R15, one headline card when Compare is off or there is no earlier data. Kept on purpose: there is nothing to compare.
- R19, the GMV at MRP tile opens the net sales chart, because GMV has no chart of its own on the page.
- The server's message for an unknown city has a typo ("citie"). It is in the API, outside this page.

## Self critique

- Removed one decoration: the moving shimmer on loading blocks. The brief allows motion only for the first draw and filter changes, so the blocks are now calm and still.
- The tiles lifted 2 px on hover while Home's cards lift 1 px. Now 1 px, the same as Home.

## Seen but not fixed (were there before this work)

- `site/nav-tests.html` and `site/settings-tests.html` likely have the same inline script and iframe problem as bug 4.
- `scripts/build_single_file.py` was already broken by the move to the API. It also leaves out the lazy loaded chart files.

## 19 Dec: Nikhil's picks after seeing the build

He pulled the build, didn't like Top line and Cities that moved, and picked options from new samples.

- Top line, option A. With nothing to compare, one quiet line replaces the headline card and the four "No earlier data" notes. Each tile's line is daily (its own daily answers on weekly or monthly), in its own muted colour, with the best and worst day named. Guard: calc tests for the note, `test_compare_off`, `test_tile_lines_are_daily_and_name_their_best_day`.
- Tiles open their full chart under the tiles, like the tree boxes, and close on a second click. Guard: `test_kpi_opens_its_chart`.
- Cities that moved, option A. One chart of the rupee change, biggest rise first and biggest fall last, with the change, % and before to now beside each dot. The old dumbbells put before and now on top of each other because a city's move is 1 to 9% of its sales. Guard: calc tests for `moverList` and `changeDomain`, `test_movers_and_click`.
- Cost: on weekly or monthly the tile lines add up to 8 small API calls.
