# Trends page: design

Date: 11 Dec 2026. Status: draft for Nikhil's approval.

## 1. Why

Home answers "how did HUFT do in the dates I picked". Trends answers "how is it moving": did net
sales grow, and if so was it more selling cities or a bigger take per city; is discount creeping up;
is availability slipping on one platform; are platforms receiving what they order. It replaces the
"Being built" placeholder on the Trends page. The list of what to show comes from Akash sir's
review (Nikhil's notes of 11 Dec).

## 2. What the page shows

Same filters as Home, applied to every chart. One extra control: **Daily / Weekly / Monthly**.

1. **Top line trends.** One small line chart per Home sales card, in Home's order: GMV at MRP, Net
   sales, Units sold, Discount %, AOV (estimate), ATQ (estimate), Platform mix (share of units by
   platform, one line per platform), HUFT share of category sales (estimate).
   Platform mix follows Home exactly: with several platforms picked, shares are of the picked
   platforms; with one picked, that platform's share of HUFT units on all platforms. (Builder's
   call, from the review.)
2. **Net sales tree.** Three levels of linked line charts:
   - Net sales = AOV x Orders
   - AOV = ASP x ATQ (units per order)
   There are no order counts in the data (the approved SKU Journey Excel says so and asks Kshitij
   whether any report has them). As in that Excel, a selling city stands in for an order:
   Orders (estimate) = cities where sold, AOV = net sales per selling city, ATQ = units per
   selling city. With these definitions the tree holds exactly for every period. Orders and AOV
   are labelled as estimates. If real order counts arrive later, only Orders and the AOV/ATQ
   split change.
3. **Discount % trend.** Its own chart: all selected platforms combined, plus one line per platform.
   Always from totals (1 minus net sales over GMV), never an average of daily or platform values.
4. **Availability by platform.** Weighted OSA, out-of-stock rate and dark store listing, one line
   per platform. Out-of-stock rate keeps Home's definition (100% minus weighted OSA, from the
   summed OSA columns); counting days out of stock is a later change to Home and Trends together.
   (Builder's call, from the review.)
5. **Supply trend.** Units ordered, received rate (GRN fill rate: received over ordered, closed POs
   only) and units lost (ordered minus received, closed POs only), by PO date, Zepto and Instamart.
   Blinkit is left out, with a note like Home's: Blinkit's PO to GRN view needs the fill rate
   scorecards joined to HUFT's indent file, which is not built yet. Recent periods have POs that
   are still open, so the note also says fill rate and units lost cover closed POs only.

Hovering a period on any chart shows that period's value on every chart (one shared marker).

## 3. Periods

- **Daily:** one point per date in the date range.
- **Weekly:** Monday to Sunday. A week cut by the date range or by the data is drawn as a part week
  (hollow point, "part week" in the tooltip).
- **Monthly:** calendar months, part months marked the same way. Monthly needs at least 3 months
  of sales data. Until then the toggle still works but shows "Monthly needs at least 3 months of
  data. The data covers N so far." and no chart. Only 1 month exists today, so this is logic only.

**Supply periods.** Supply uses the same Monday weeks and calendar months, drawn over the dates
where supply has PO data inside the date range (PO dates start before sales, on 19 Aug). The
3-month rule is checked per chart on that chart's own data, so supply can go monthly before
sales can. (Builder's call, from the review.)

**The key rule:** a period's value is exactly what Home shows with that period as its date range
and the same other filters. So for a week, cities where sold is the number of distinct cities that
sold in that week (Home's rule), and AOV and ATQ follow from it. Weekly AOV is therefore not on the
same scale as daily AOV; the chart says "per selling city in the week".

## 4. Approaches considered

- **A. Compute in the browser from Home's files (picked).** Trends reuses `metrics.js` on the
  `sales.json`, `listing.json`, `sizes.json` and `supply.json` Home already loads, grouped by
  period. One set of formulas, so Home and Trends always agree, and every filter works the same.
  Cost: the files grow with each day (sales is about 0.29 MB a day, so about 9 MB for 30 days). The
  service sends them compressed, which makes JSON about ten times smaller.
- **B. Pipeline writes a ready-made trends file.** Small and fast, but it cannot hold every filter
  combination, so either the city and state filters go or the formulas live twice and can drift.
- **C. Ask the server per chart.** Right for years of data, but needs a query layer, makes every
  filter click wait on the server, and does not work in the single-file copy. The upgrade path if
  data grows to years.

## 5. How it is built (decided)

- **Data for now:** the 30 fabricated days (1 to 30 Oct 2026) in `HUFT_Generated_Data`, loaded
  through the engine into `D:/HUFT_data`.
- **Formulas:** no new metric formulas. A period's numbers come from `HUFT_METRICS` with the date
  range set to that period. New code only splits dates into periods and calls the existing functions.
- **Filters:** Home and Trends share platform, region, state, city, brand, category and variant,
  so moving between the pages keeps them. The date range is Trends' own: it opens on every sales
  date (1 to 30 Oct today), because Home often sits on one day and one point is not a trend.
  Changing dates on Trends does not change Home. (Builder's call, from the review.)
- **Charts:** drawn with the page's own SVG code. No chart library: free, nothing to install, and it
  works in the single-file copy.
- **Compression:** the dashboard service sends the summary files gzip-compressed when the browser
  accepts it.
- **Labels:** estimates carry the same "estimate" tag as on Home. Plain words throughout.

## 6. Goals, non-goals, anti-goals

Goals: every chart above, for any filter Home supports; daily and weekly working on 30 days;
monthly logic tested; Trends numbers match Home for the same filters and dates.

Non-goals: real order counts; Blinkit supply; forecasts; any metric not listed above; visual polish
(structure first, polish after Akash sir approves the structure).

Anti-goals (a failure even if it works): a Trends number that differs from Home for the same
filters and dates; an estimate shown without its label; discount averaged instead of from totals;
the page becoming slow on Home because of Trends.

## 7. Checks

- For each metric and a few filter sets, the value for one period equals Home's value for that
  date range (same functions, compared in the browser tests).
- Week split: Monday start, part weeks flagged at both ends of a range.
- Monthly gate: under 3 months shows the message; 3 months or more draws the chart.
- Tree: Net sales equals AOV x Orders, and AOV equals ASP x ATQ, for every period.
- Discount for all platforms equals 1 minus total net over total GMV for the period.
- Supply excludes Blinkit and shows the note.
- Server sends compressed summaries when asked, plain when not.
- The 1 Oct check numbers (CLAUDE.md section 7) still pass.
- Load time with 30 days reported to Nikhil.

## 8. Left to the builder

Chart sizes, axes and tooltip layout; how the tree is laid out on screen; which part of the code
holds the period split; how the shared filter state is passed between the pages.
