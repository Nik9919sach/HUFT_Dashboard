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

See the section at the end, added after the review.

## Seen but not fixed (were there before this work)

- `site/nav-tests.html` and `site/settings-tests.html` likely have the same inline script and iframe problem as bug 4.
- `scripts/build_single_file.py` was already broken by the move to the API. It also leaves out the lazy loaded chart files.
