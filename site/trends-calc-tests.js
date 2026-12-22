// Tests for site/trends-calc.js. Written before the code. They run in two places:
//   site/trends-tests.html (any browser), and
//   node tests/js/run-trends-calc-tests.js (no browser), which pytest runs in tests/test_trends_calc.py.
// run(C, check): C is HUFTTrendCalc, check(name, ok, detail) records one result.
(function (global) {
  "use strict";

  function run(C, check) {
    const near = (a, b, tol) => a != null && b != null && Math.abs(a - b) <= (tol || 1e-9) * Math.max(1, Math.abs(a), Math.abs(b));
    const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const days = (from, n) => Array.from({ length: n }, (_, i) => C.addDays(from, i));

    // ---------- dates and periods ----------
    check("addDays crosses a month", C.addDays("2026-11-30", 1) === "2026-12-01" && C.addDays("2026-12-01", -1) === "2026-11-30");
    check("dayCount counts both ends", C.dayCount("2026-12-04", "2026-12-17") === 14 && C.dayCount("2026-12-04", "2026-12-04") === 1);
    const sd = days("2026-10-01", 78);     // 1 Oct to 17 Dec
    check("Last 14 days ends on the last sales date", same(C.presetRange("14d", sd), { from: "2026-12-04", to: "2026-12-17" }), JSON.stringify(C.presetRange("14d", sd)));
    check("Last 7 and Last 30", same(C.presetRange("7d", sd), { from: "2026-12-11", to: "2026-12-17" }) && same(C.presetRange("30d", sd), { from: "2026-11-18", to: "2026-12-17" }));
    check("A preset never starts before the first sales date", same(C.presetRange("30d", days("2026-12-10", 8)), { from: "2026-12-10", to: "2026-12-17" }));
    check("No sales dates gives no range", C.presetRange("14d", []) === null);
    check("Last 90 days", same(C.presetRange("90d", days("2026-10-01", 90)), { from: "2026-10-01", to: "2026-12-29" }));
    check("All is every sales date", same(C.presetRange("all", days("2026-10-01", 90)), { from: "2026-10-01", to: "2026-12-29" }));
    check("Previous range has the same length, just before", same(C.previousRange("2026-12-04", "2026-12-17"), { from: "2026-11-20", to: "2026-12-03" }));
    check("Previous range of one day", same(C.previousRange("2026-10-02", "2026-10-02"), { from: "2026-10-01", to: "2026-10-01" }));
    check("hasPrevious: data reaches back", C.hasPrevious(sd, "2026-11-20") && !C.hasPrevious(sd, "2026-09-30") && !C.hasPrevious([], "2026-11-20"));

    // ---------- moving average ----------
    const ma = C.movingAverage([1, 2, 3, 4, 5, 6, 7, 8], 7);
    check("7-day average is null until 7 values", ma.slice(0, 6).every((v) => v === null) && near(ma[6], 4) && near(ma[7], 5), JSON.stringify(ma));
    const ma2 = C.movingAverage([10, 20], 3, [1, 2, 3]);
    check("Average uses the days before as a lead-in", near(ma2[0], (2 + 3 + 10) / 3) && near(ma2[1], (3 + 10 + 20) / 3), JSON.stringify(ma2));
    check("A missing day in the window gives no average", C.movingAverage([1, null, 3, 4], 2).join() === ",,,3.5");
    check("Window of 1 is the values themselves", C.movingAverage([5, 6], 1).join() === "5,6");

    // ---------- previous period, lined up ----------
    const cur = days("2026-12-04", 3).map((d) => ({ key: d }));
    const prev = ["2026-11-20", "2026-11-22"].map((d) => ({ key: d }));
    const al = C.alignPrevious(cur, prev, [100, 300], "day", 14);
    check("Daily: day 1 under day 1, a missing day stays empty", same(al, [100, null, 300]), JSON.stringify(al));
    const alw = C.alignPrevious([{ key: "a" }, { key: "b" }], [{ key: "x" }], [7], "week", 14);
    check("Weekly: lined up by position", same(alw, [7, null]), JSON.stringify(alw));
    check("No previous values gives all empty", same(C.alignPrevious(cur, [], [], "day", 14), [null, null, null]));
    // Part periods: per day. Current 1 to 29 Dec (29 days) against 1 to 30 Nov (30 days).
    const mc = [{ key: "2026-12", from: "2026-12-01", to: "2026-12-29", part: true }];
    const mp = [{ key: "2026-11", from: "2026-11-01", to: "2026-11-30", part: false }];
    check("Monthly sums: a 30-day month is scaled to 29 days", near(C.alignPrevious(mc, mp, [300], "month", 29, true)[0], 290));
    check("Monthly ratios are never scaled", C.alignPrevious(mc, mp, [12.5], "month", 29, false)[0] === 12.5);
    check("Same number of days: no scaling", C.alignPrevious([{ from: "2026-11-01", to: "2026-11-30" }], mp, [300], "month", 30, true)[0] === 300);
    check("Weekly part week scaled per day", near(C.alignPrevious([{ from: "2026-12-28", to: "2026-12-29" }], [{ from: "2026-12-21", to: "2026-12-27" }], [70], "week", 7, true)[0], 20));
    check("scaledAny spots a part period", C.scaledAny(mc, mp, "month") && !C.scaledAny(mp, mp, "month") && !C.scaledAny(mc, mp, "day"));
    check("Part month label names its days", C.partLabel({ label: "Dec 2026", from: "2026-12-01", to: "2026-12-29", part: true }, "month") === "Dec 2026, 1 to 29");
    check("Part month of one day", C.partLabel({ label: "Nov 2026", from: "2026-11-30", to: "2026-11-30", part: true }, "month") === "Nov 2026, 30");
    check("Part week label names its days", C.partLabel({ label: "Week of 28 Dec", from: "2026-12-28", to: "2026-12-29", part: true }, "week") === "Week of 28 Dec, 28 to 29 Dec");
    check("Part week across months", C.partLabel({ label: "Week of 28 Sep", from: "2026-09-30", to: "2026-10-04", part: true }, "week") === "Week of 28 Sep, 30 Sep to 4 Oct");
    check("Whole month row names its days", C.periodDates({ from: "2026-10-01", to: "2026-10-31", part: false }, "month") === "1 to 31 Oct");
    check("Whole week row across months", C.periodDates({ from: "2026-11-30", to: "2026-12-06", part: false }, "week") === "30 Nov to 6 Dec");
    check("Part periods and days need no dates", C.periodDates({ from: "2026-12-01", to: "2026-12-29", part: true }, "month") === "" && C.periodDates({ from: "2026-12-01", to: "2026-12-01" }, "day") === "");
    check("Show by fits the range", C.autoGrain(1) === "day" && C.autoGrain(31) === "day" && C.autoGrain(32) === "week" && C.autoGrain(89) === "week" && C.autoGrain(90) === "month");
    check("A full month keeps its label", C.partLabel({ label: "Nov 2026", from: "2026-11-01", to: "2026-11-30", part: false }, "month") === "Nov 2026");

    // ---------- percentile and the usual range ----------
    check("Percentile p25, p50, p75 (linear)", near(C.percentile([1, 2, 3, 4, 5], 0.25), 2) && near(C.percentile([1, 2, 3, 4], 0.5), 2.5) && near(C.percentile([4, 1, 3, 2], 0.75), 3.25));
    check("Percentile skips missing values", near(C.percentile([null, 10, 20, NaN], 0.5), 15));
    check("Percentile of nothing is null", C.percentile([], 0.5) === null);
    const vals = [18, 19, 20, 21, 22, 19, 20, 30, 20, 19];
    const band = C.usualBand(vals);
    check("Usual range is p25 to p75 of the shown days", band && near(band.lo, C.percentile(vals, 0.25)) && near(band.hi, C.percentile(vals, 0.75)), JSON.stringify(band));
    check("Fewer than 7 days: no usual range", C.usualBand([1, 2, 3, 4, 5, 6]) === null && C.usualBand([1, 2, 3, 4, 5, 6, null, null]) === null);
    check("Days above the usual range (p75 is 20.75 here)", same(C.aboveBand(vals, band), [3, 4, 7]), JSON.stringify(C.aboveBand(vals, band)));
    check("No range, no days above", same(C.aboveBand(vals, null), []));

    // ---------- movers ----------
    const now = [{ city: "Delhi", net_sales: 900000 }, { city: "Pune", net_sales: 150000 }, { city: "Goa", net_sales: 250000 },
      { city: "Agra", net_sales: 100000 }, { city: "Kochi", net_sales: 300000 }];
    const before = [{ city: "Delhi", net_sales: 700000 }, { city: "Pune", net_sales: 120000 }, { city: "Goa", net_sales: 400000 },
      { city: "Surat", net_sales: 260000 }, { city: "Kochi", net_sales: 100000 }];
    const mv = C.rankMovers(now, before, { min: 200000, n: 8 });
    check("Risers: biggest rise first", mv.risers.map((r) => r.city).join() === "Delhi,Kochi", mv.risers.map((r) => r.city).join());
    check("Fallers: biggest fall first, a city gone counts as zero now", mv.fallers.map((r) => r.city).join() === "Surat,Goa", mv.fallers.map((r) => r.city).join());
    check("Cities under the minimum in both periods are left out", !mv.risers.concat(mv.fallers).some((r) => r.city === "Pune" || r.city === "Agra"));
    check("Mover row has now, previous, change and % change", same(mv.risers[0], { city: "Delhi", now: 900000, prev: 700000, change: 200000, pct: 100 * 200000 / 700000 }));
    check("A city new this period has no % change", C.rankMovers([{ city: "X", net_sales: 300000 }], [], { min: 1, n: 8 }).risers[0].pct === null);
    const many = Array.from({ length: 12 }, (_, i) => ({ city: "C" + String(i).padStart(2, "0"), net_sales: 500000 + i * 1000 }));
    check("At most n rows on each side", C.rankMovers(many, [], { min: 1, n: 8 }).risers.length === 8);
    check("Ties break by city name", C.rankMovers([{ city: "B", net_sales: 5 }, { city: "A", net_sales: 5 }], [], { min: 1, n: 8 }).risers.map((r) => r.city).join() === "A,B");

    // ---------- heatmap scale ----------
    const hs = C.heatScale([82.4, 97.1, null, 90], 7);
    check("Heat scale rounds out to fives", hs.lo === 80 && hs.hi === 100, hs.lo + " " + hs.hi);
    check("Heat bins: lowest 0, highest last, missing -1", hs.bin(80) === 0 && hs.bin(100) === 6 && hs.bin(82.4) === 0 && hs.bin(null) === -1 && hs.bin(90) === 3, [hs.bin(80), hs.bin(100), hs.bin(90)].join());
    const flat = C.heatScale([90, 90], 7);
    check("One value: a scale 5 wide, no divide by zero", flat.hi - flat.lo === 5 && flat.bin(90) >= 0);
    check("No values: every bin -1", C.heatScale([null], 7).bin(50) === -1);

    // ---------- change badges ----------
    check("Money change in %", same(C.change({ fmt: "money" }, 110, 100), { text: "▲ 10.0%", tone: "good", diff: 10 }));
    check("Percent change in points, neutral for discount", same(C.change({ fmt: "pct", neutral: true }, 21.5, 20), { text: "▲ 1.5 pts", tone: "flat", diff: 1.5 }));
    check("Lower is better turns a rise red", C.change({ fmt: "pct", lowerBetter: true }, 12, 10).tone === "bad");
    const tiny = C.change({ fmt: "money" }, 100.01, 100);
    check("A tiny change says No change", tiny.text === "No change" && tiny.tone === "flat");
    check("No previous value, no badge", C.change({ fmt: "money" }, 5, null) === null && C.change({ fmt: "money" }, 5, 0) === null);

    // ---------- the tree ----------
    const tNow = { net_sales: 1200, cities_where_sold: 100, aov: 12, asp: 3, atq: 4 };
    const tPrev = { net_sales: 1000, cities_where_sold: 100, aov: 10, asp: 3, atq: 10 / 3 };
    check("Tree path follows the box that moved net sales most", same(C.treePath(tNow, tPrev), ["net", "aov", "atq"]), JSON.stringify(C.treePath(tNow, tPrev)));
    const tNow2 = { net_sales: 1100, cities_where_sold: 110, aov: 10, asp: 2.9, atq: 10 / 2.9 };
    check("Tree path stops at orders when orders moved it", same(C.treePath(tNow2, tPrev), ["net", "orders"]), JSON.stringify(C.treePath(tNow2, tPrev)));
    check("No previous period, no path", same(C.treePath(tNow, null), []));
    check("Tree holds: net = orders x AOV, AOV = ASP x ATQ", near(tNow.net_sales, tNow.cities_where_sold * tNow.aov) && near(tNow.aov, tNow.asp * tNow.atq));

    // ---------- average period ----------
    const s = { net_sales: [100, 300, null], units_sold: [10, 20, null], cities_where_sold: [4, 6, null] };
    check("Average orders: mean of the periods", near(C.averagePeriod("orders", s), 5));
    check("Average AOV from totals: net over cities", near(C.averagePeriod("aov", s), 400 / 10));
    check("Average ATQ from totals: units over cities", near(C.averagePeriod("atq", s), 30 / 10));
    check("Average ASP from totals: net over units", near(C.averagePeriod("asp", s), 400 / 30));
    check("Average net sales: mean of the periods", near(C.averagePeriod("net", s), 200));
    check("Nothing sold: no average", C.averagePeriod("aov", { net_sales: [null], units_sold: [null], cities_where_sold: [null] }) === null);

    // ---------- headlines ----------
    const base = { net_sales: 1000, cities_where_sold: 100, aov: 10, asp: 3, atq: 10 / 3, discount_pct: 20, weighted_osa_pct: 90 };
    const plats = (z) => [{ platform: "Blinkit", m: { discount_pct: 20, weighted_osa_pct: 92 } }, { platform: "Zepto", m: { discount_pct: 22, weighted_osa_pct: z } },
      { platform: "Instamart", m: { discount_pct: 10, weighted_osa_pct: 88 } }];
    const h = C.headlines({ now: Object.assign({}, base, tNow, { discount_pct: 20.2 }), prev: base, platformsNow: plats(84), platformsPrev: plats(90), days: 14 });
    check("Three headlines", h.length === 3, h.length);
    check("Net sales headline names the driver in words", h[0].title === "Net sales rose, mostly through bigger orders", h[0].title);
    check("Discount within half a point held steady", h[1].title === "Discount held steady", h[1].title);
    check("Stock slipped on the platform that fell most, marked Watch", h[2].title === "Stock slipped on Zepto" && h[2].tone === "watch", h[2].title);
    check("Headlines repeat no number from the tiles or tree", h.every((x) => !/\d/.test(x.title + x.text.replace(/\d+ days/g, ""))), h.map((x) => x.text).join(" | "));
    const steady = C.headlines({ now: Object.assign({}, base, { net_sales: 1010 }), prev: base, platformsNow: plats(90), platformsPrev: plats(90), days: 14 });
    check("A small move held steady, within 2%", steady[0].title === "Net sales held steady" && /2%/.test(steady[0].text), steady[0].title + " " + steady[0].text);
    check("Stock within a point held steady", steady[2].title === "Stock held steady" && steady[2].tone === "info");
    const down = C.headlines({ now: Object.assign({}, base, { net_sales: 800, cities_where_sold: 80, aov: 10, asp: 3, atq: 10 / 3, discount_pct: 23 }), prev: base,
      platformsNow: [{ platform: "Zepto", m: { discount_pct: 23, weighted_osa_pct: 95 } }], platformsPrev: [{ platform: "Zepto", m: { discount_pct: 20, weighted_osa_pct: 90 } }], days: 7 });
    check("Net sales fell through fewer orders", down[0].title === "Net sales fell, mostly through fewer orders", down[0].title);
    check("Discount went up", down[1].title === "Discount went up", down[1].title);
    check("Stock improved", down[2].title === "Stock improved on Zepto", down[2].title);
    const none = C.headlines({ now: base, prev: null, platformsNow: [], platformsPrev: [], days: 14 });
    check("No previous period: one headline says so", none.length === 1 && none[0].title === "Nothing to compare yet" && none[0].note === true);
    const off = C.headlines({ now: base, prev: null, off: true, platformsNow: [], platformsPrev: [], days: 14 });
    check("Compare off: one headline says so", off.length === 1 && off[0].title === "Compare is off");

    // ---------- sizes and labels ----------
    check("Size classes at the breakpoints", [319, 480, 767, 768, 1023, 1024, 1599, 1600, 2560].map(C.sizeClass).join() === "xs,sm,sm,md,md,lg,lg,xl,xl", [319, 480, 767, 768, 1023, 1024, 1599, 1600, 2560].map(C.sizeClass).join());
    check("Axis labels: every day when there is room", C.labelEvery(14, 1200) === 1);
    check("Axis labels: fewer on a phone", C.labelEvery(30, 300) === 6 && C.labelEvery(30, 0) >= 1, C.labelEvery(30, 300));
    check("High, low and last points", same(C.labelPoints([3, 9, null, 1, 5]), { hi: 1, lo: 3, last: 4 }));
    check("No values, no points", same(C.labelPoints([null]), { hi: -1, lo: -1, last: -1 }));
    const el = C.spreadLabels([100, 104, 200], 14, 0, 300);
    check("End labels pushed apart by at least the gap", el[1] - el[0] >= 14 && el[2] === 200, JSON.stringify(el));
    const el2 = C.spreadLabels([295, 298], 14, 0, 300);
    check("End labels stay inside the chart", Math.max.apply(null, el2) <= 300 && Math.abs(el2[1] - el2[0]) >= 14, JSON.stringify(el2));

    // ---------- number formats (Indian, with units) ----------
    check("Short money in lakh and crore", C.shortNum(4000000, true) === "₹40 L" && C.shortNum(12500000, true) === "₹1.25 Cr" && C.shortNum(150000, true) === "₹1.5 L", [C.shortNum(4000000, true), C.shortNum(12500000, true), C.shortNum(150000, true)].join());
    check("Short counts keep Indian grouping under a lakh", C.shortNum(45600, false) === "45,600" && C.shortNum(0, false) === "0");
    check("Short negative values", C.shortNum(-250000, true) === "-₹2.5 L", C.shortNum(-250000, true));

    // ---------- table and copy data ----------
    const periods = [{ key: "2026-12-04", label: "4 Dec" }, { key: "2026-12-05", label: "5 Dec", part: true }];
    const t = C.tableOf(periods, [{ name: "Net sales", unit: "₹", values: [1000, null] }, { name: "Zepto\tline", unit: "%", values: [1.5, 2] }], (v) => (v == null ? "–" : String(v)), "Day");
    check("Table header carries the units", same(t.header, ["Day", "Net sales (₹)", "Zepto line (%)"]), JSON.stringify(t.header));
    check("Table rows are the shown values", same(t.rows, [["4 Dec", "1000", "1.5"], ["5 Dec (part)", "–", "2"]]), JSON.stringify(t.rows));
    check("Copy data is tab separated, one line per row", C.tsv(t) === "Day\tNet sales (₹)\tZepto line (%)\n4 Dec\t1000\t1.5\n5 Dec (part)\t–\t2");

    // ---------- platform mix stack ----------
    const st = C.stackShares(["Blinkit", "Zepto"], { Blinkit: [60, 70], Zepto: [40, 30] });
    check("Stack: each band starts where the one before ends", same(st[1].map((b) => [b.name, b.y0, b.y1]), [["Blinkit", 0, 70], ["Zepto", 70, 100]]), JSON.stringify(st[1]));
    const solo = C.stackShares(["Zepto"], { Zepto: [12.5, null] });
    check("One platform: the rest is Other platforms", same(solo[0].map((b) => [b.name, b.y0, b.y1]), [["Zepto", 0, 12.5], ["Other platforms", 12.5, 100]]) && solo[1].length === 0, JSON.stringify(solo));

    // ---------- 7-day average by calendar day (a day with no sales file is a gap, not skipped) ----------
    const byDay = new Map([["2026-12-01", 1], ["2026-12-02", 2], ["2026-12-03", 3], ["2026-12-04", 4], ["2026-12-06", 6], ["2026-12-07", 7]]);
    const mad = C.movingAverageByDate(["2026-12-03", "2026-12-04", "2026-12-07"], byDay, 3);
    check("Average by date uses the calendar days before", near(mad[0], 2) && near(mad[1], 3), JSON.stringify(mad));
    check("Average by date is empty when a day in the window is missing", mad[2] === null, JSON.stringify(mad));
    check("Average by date of no keys", C.movingAverageByDate([], byDay, 7).length === 0);

    // ---------- range text ----------
    check("Range text in one month", C.rangeText("2026-12-04", "2026-12-17") === "4 to 17 Dec 2026", C.rangeText("2026-12-04", "2026-12-17"));
    check("Range text across months", C.rangeText("2026-11-20", "2026-12-03") === "20 Nov to 3 Dec 2026", C.rangeText("2026-11-20", "2026-12-03"));
    check("Range text across years", C.rangeText("2025-12-28", "2026-01-03") === "28 Dec 2025 to 3 Jan 2026", C.rangeText("2025-12-28", "2026-01-03"));
    check("Range text of one day", C.rangeText("2026-10-01", "2026-10-01") === "1 Oct 2026");
    check("Range text can leave out a year the reader already has", C.rangeText("2026-11-20", "2026-12-03", 2026) === "20 Nov to 3 Dec", C.rangeText("2026-11-20", "2026-12-03", 2026));
    check("Short day label", C.dayLabel("2026-12-04") === "4 Dec");

    // ---------- heatmap cell label (bug 1: 79.5 under an 80% line read "80") ----------
    check("Cell label keeps one decimal when the cell is wide", C.cellLabel(79.54, { below: 80 }, true) === "79.5", C.cellLabel(79.54, { below: 80 }, true));
    check("Narrow cell under a below line never rounds up to the line", C.cellLabel(79.6, { below: 80 }, false) === "79", C.cellLabel(79.6, { below: 80 }, false));
    check("Narrow cell over an above line never rounds down to the line", C.cellLabel(20.3, { above: 20 }, false) === "21", C.cellLabel(20.3, { above: 20 }, false));
    check("Narrow cell away from the line rounds as usual", C.cellLabel(84.6, { below: 80 }, false) === "85" && C.cellLabel(80.2, { below: 80 }, false) === "80");
    // ---------- heatmap cell width (bug 2: 14 days on a phone drew a grid wider than its card) ----------
    check("Heat cells shrink to fit a phone card", 76 + 14 * C.heatCellWidth(284, 76, 14) <= 284, String(C.heatCellWidth(284, 76, 14)));
    check("Heat cells keep a usable width when space is wide", C.heatCellWidth(1204, 100, 14) === 78);
    check("Heat cells of no periods", C.heatCellWidth(500, 76, 0) === 0);
    check("Cell label of a gap is empty", C.cellLabel(null, { below: 80 }, true) === "");

    // ---------- review findings (independent review, 18 Dec) ----------
    const plat = (rows) => rows.map((r) => ({ platform: r[0], m: { weighted_osa_pct: r[1] } }));
    const mixed = C.headlines({ now: { net_sales: 100, discount_pct: 10 }, prev: { net_sales: 100, discount_pct: 10 }, days: 14,
      platformsNow: plat([["Blinkit", 84.4], ["Instamart", 83], ["Zepto", 80.2]]), platformsPrev: plat([["Blinkit", 80], ["Instamart", 80], ["Zepto", 80]]) })[2];
    check("Stock: a rise on some platforms and none falling is not held steady", mixed.title === "Stock improved on Blinkit and Instamart" && mixed.text === "Zepto held.", JSON.stringify(mixed));
    const fromZero = C.headlines({ now: { net_sales: 500, discount_pct: 10 }, prev: { net_sales: 0, discount_pct: 10 }, days: 7, platformsNow: [], platformsPrev: [] })[0];
    check("Net sales up from nothing is not held steady", fromZero.title === "Net sales started" && /no sales in the previous 7 days/.test(fromZero.text), JSON.stringify(fromZero));
    const bothZero = C.headlines({ now: { net_sales: 0, discount_pct: 0 }, prev: { net_sales: 0, discount_pct: 0 }, days: 7, platformsNow: [], platformsPrev: [] })[0];
    check("No sales in either period says so", bothZero.title === "No sales in either period", JSON.stringify(bothZero));
    const dd = ["2026-10-19", "2026-10-20", "2026-12-16", "2026-12-17"];
    const cl = C.clampToData("2026-12-10", "2027-01-20", dd);
    check("Custom dates past the data end at the last day of data", cl.from === "2026-12-10" && cl.to === "2026-12-17" && cl.clamped && !cl.none, JSON.stringify(cl));
    const cl2 = C.clampToData("2026-09-01", "2026-10-25", dd);
    check("Custom dates before the data start at the first day of data", cl2.from === "2026-10-19" && cl2.to === "2026-10-25" && cl2.clamped, JSON.stringify(cl2));
    check("Custom dates wholly after the data have no data", C.clampToData("2027-02-01", "2027-02-10", dd).none === true);
    check("Custom dates inside the data stay as picked", same(C.clampToData("2026-10-20", "2026-12-16", dd), { from: "2026-10-20", to: "2026-12-16", clamped: false, none: false }));
    check("Tree path note stays quiet when net sales held steady", C.treeNote(3, 0.998) === null && C.treeNote(1, 1.2) === null, String(C.treeNote(3, 0.998)));
    check("Tree path note names a rise", C.treeNote(3, 1.08) === "The orange path shows where most of the rise came from.");
    check("Tree path note names a fall", C.treeNote(2, 0.9) === "The orange path shows where most of the fall came from.");
    const fmtT = (v) => "₹" + v;
    const sm = C.lineSummary("Net sales", ["4 Dec", "5 Dec", "6 Dec"], [1000, 3000, null], fmtT);
    check("Chart summary gives first, last, high and low", sm === "Net sales from ₹1000 on 4 Dec to ₹3000 on 5 Dec. Highest ₹3000 on 5 Dec, lowest ₹1000 on 4 Dec.", sm);
    check("Chart summary with no numbers says so", C.lineSummary("Net sales", ["4 Dec"], [null], fmtT) === "Net sales: no numbers in the picked dates.");

    // ---------- Top line option A and Cities option A (19 Dec) ----------
    const offH = C.headlines({ off: true, days: 14 });
    check("Compare off gives one note line, not a card", offH.length === 1 && offH[0].note === true && /Compare is off/.test(offH[0].text), JSON.stringify(offH));
    const noPrevH = C.headlines({ now: { net_sales: 1 }, prev: null, days: 30 });
    check("No earlier data gives one note line", noPrevH.length === 1 && noPrevH[0].note === true && /nothing earlier to compare/.test(noPrevH[0].text), JSON.stringify(noPrevH));
    check("Headlines with a comparison are cards, not a note", C.headlines({ now: { net_sales: 100, discount_pct: 10 }, prev: { net_sales: 100, discount_pct: 10 }, days: 7, platformsNow: [], platformsPrev: [] }).every((h) => !h.note));
    const ml = C.moverList([{ city: "A", change: 5 }, { city: "B", change: 2 }], [{ city: "C", change: -4 }, { city: "D", change: -1 }]);
    check("Movers in one list: biggest rise first, biggest fall last", ml.map((r) => r.city).join("") === "ABDC", ml.map((r) => r.city).join(""));
    const cd = C.changeDomain([310000, -120000, 50000]);
    check("Change scale holds zero and every change, on round steps", cd.lo === -200000 && cd.hi === 400000 && same(cd.ticks, [-200000, -100000, 0, 100000, 200000, 300000, 400000]), JSON.stringify(cd));
    const cdUp = C.changeDomain([12, 3]);
    check("Change scale with only rises starts at zero", cdUp.lo === 0 && cdUp.hi >= 12 && cdUp.ticks[0] === 0, JSON.stringify(cdUp));
    check("Change scale of nothing still has a zero line", same(C.changeDomain([]).ticks, [0]));
    check("Heat cells stay at least 12 px wide and scroll after that", C.heatCellWidth(284, 76, 30) === 12 && C.heatCellWidth(100, 76, 60) === 12);

  }

  global.HUFTTrendCalcTests = { run: run };
})(typeof window !== "undefined" ? window : globalThis);
