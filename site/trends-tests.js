// Trends tests. The first part needs no data and runs on load. The second part opens the dashboard
// in its own window (sign in there first) and checks the Trends page against Home's numbers.
"use strict";
(function () {
  const out = document.getElementById("out");
  const results = [];
  function check(name, ok, detail) {
    results.push(ok);
    const li = document.createElement("li");
    li.className = ok ? "pass" : "fail";
    li.textContent = (ok ? "PASS " : "FAIL ") + name + (ok || detail === undefined ? "" : " (" + detail + ")");
    out.appendChild(li);
  }
  function show() {
    const passed = results.filter(Boolean).length;
    const label = (passed === results.length ? "PASS " : "FAIL ") + passed + "/" + results.length;
    document.getElementById("result").textContent = label;
    document.title = label;
  }

  async function dataFree() {
    const near = (a, b) => a != null && b != null && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
    const M = window.HUFTMetrics, T = window.HUFTTrends;

    // Fixture: 2 platforms x 3 cities, every day from 2026-09-28 to 2026-10-18.
    // Blinkit sells at a 10% discount in big baskets, Zepto at 40% in small ones, so the
    // plain mean of the two discounts differs from the discount worked out from totals.
    // Goa only sells in the first week.
    const dates = [];
    for (let ms = Date.UTC(2026, 8, 28); ms <= Date.UTC(2026, 9, 18); ms += 86400000) dates.push(new Date(ms).toISOString().slice(0, 10));
    const cities = ["Delhi", "Pune", "Goa"];
    const salesRows = [];
    dates.forEach((d, i) => cities.forEach((c, j) => {
      if (c === "Goa" && d > "2026-10-04") return;
      const bu = 10 + ((i * 3 + j * 5) % 7), zu = 2 + ((i + j) % 3);
      salesRows.push([d, "Blinkit", c, 1, 1000 * bu, 900 * bu, bu, bu - 2]);
      salesRows.push([d, "Zepto", c, 1, 100 * zu, 60 * zu, zu, zu - 1]);
    }));
    const store = M.makeSales({
      sales: { columns: ["date", "platform", "city", "product", "gmv", "net_sales", "units", "units_without_discount"], rows: salesRows },
      products: { columns: ["product", "category", "group", "brand", "platform"], rows: [[1, "Dry food", 1, "HUFT", "Blinkit"]] },
    });
    const filters = { platforms: ["Blinkit", "Zepto"], cities: null, products: null };
    const ALL = ["Blinkit", "Zepto", "Instamart"];

    // Periods
    const wk = T.periods(dates, "week", "2026-09-30", "2026-10-18");
    check("Weeks start on Monday", wk.map((p) => p.key).join() === "2026-09-28,2026-10-05,2026-10-12", wk.map((p) => p.key).join());
    check("First week is part, starts 30 Sep", wk[0].part && wk[0].from === "2026-09-30" && wk[0].to === "2026-10-04", JSON.stringify(wk[0]));
    check("Last week is whole", !wk[2].part && wk[2].from === "2026-10-12" && wk[2].to === "2026-10-18", JSON.stringify(wk[2]));
    check("Week label", wk[0].label === "Week of 28 Sep" && wk[1].label === "Week of 5 Oct", wk[0].label);
    const wkCut = T.periods(dates, "week", "2026-09-30", "2026-10-13");
    check("A week cut by the end date is part", wkCut.length === 3 && wkCut[2].part && wkCut[2].to === "2026-10-13");
    const mo = T.periods(dates, "month", "2026-09-28", "2026-10-13");
    check("Month split gives 2 periods, both part", mo.length === 2 && mo.every((p) => p.part), JSON.stringify(mo));
    check("Month labels", mo[0].label === "Sep 2026" && mo[1].label === "Oct 2026");
    check("Month period clipped to range", mo[0].from === "2026-09-28" && mo[0].to === "2026-09-30" && mo[1].from === "2026-10-01" && mo[1].to === "2026-10-13");
    const dy = T.periods(dates, "day", "2026-10-01", "2026-10-03");
    check("Day split gives one period per day, none part", dy.length === 3 && dy[0].label === "1 Oct" && dy.every((p) => !p.part));
    check("Dates outside the data do not make periods", T.periods(dates, "day", "2026-11-01", "2026-11-05").length === 0);
    check("Range wider than the data is clipped to the data", T.periods(dates, "month", "2026-01-01", "2026-12-31")[0].from === "2026-09-28");
    const thirty = []; for (let i = 1; i <= 30; i++) thirty.push("2026-10-" + String(i).padStart(2, "0"));
    check("monthsCovered counts distinct months", T.monthsCovered(["2026-08-19", "2026-09-01", "2026-10-30"]) === 3);
    check("monthsCovered of 30 October days is 1", T.monthsCovered(thirty) === 1);
    check("MIN_MONTHS is 1 (Monthly on any range with data)", T.MIN_MONTHS === 1);

    // Sales series
    const series = T.salesSeries(store, filters, wk, ALL);
    check("One entry per period", series.length === 3 && series[0].period === wk[0]);
    series.forEach((s, i) => {
      const direct = M.topLine(store, Object.assign({}, filters, { from: wk[i].from, to: wk[i].to }));
      check("Week " + i + " net sales and discount match topLine", near(s.top.net_sales, direct.net_sales) && near(s.top.discount_pct, direct.discount_pct));
      check("Week " + i + " tree: net sales = AOV x cities, AOV = ASP x ATQ", near(s.top.net_sales, s.top.aov * s.top.cities_where_sold) && near(s.top.aov, s.top.asp * s.top.atq));
      const rows = salesRows.filter((r) => r[0] >= wk[i].from && r[0] <= wk[i].to);
      const gmv = rows.reduce((a, r) => a + r[4], 0), net = rows.reduce((a, r) => a + r[5], 0);
      check("Week " + i + " discount comes from totals", near(s.top.discount_pct, 100 * (1 - net / gmv)));
      const own = (p) => { const r = rows.filter((x) => x[1] === p); return 100 * (1 - r.reduce((a, x) => a + x[5], 0) / r.reduce((a, x) => a + x[4], 0)); };
      check("Week " + i + " differs from the plain mean of platform discounts", Math.abs(s.top.discount_pct - (own("Blinkit") + own("Zepto")) / 2) > 1e-3);
      check("Week " + i + " has a row per picked platform", Object.keys(s.perPlatform).join() === "Blinkit,Zepto" && near(s.perPlatform.Blinkit.units_sold + s.perPlatform.Zepto.units_sold, s.top.units_sold));
      const mix = M.platformMix(store, Object.assign({}, filters, { from: wk[i].from, to: wk[i].to }), ALL);
      check("Week " + i + " mix matches platformMix", mix.lead === s.mix.lead && near(mix.headline, s.mix.headline));
    });
    const goa = T.salesSeries(store, { platforms: ["Blinkit"], cities: ["Goa"], products: null }, wk, ALL);
    check("City with no sales in a week gives top null", goa[0].top !== null && goa[1].top === null && goa[2].top === null);
    check("Null week has empty mix headline", goa[1].mix.headline === null);

    // Fast path: each period works on its own dates' rows only. Every value must be exactly
    // what HUFTMetrics gives on the whole store for that period (same numbers, not just close).
    const sameAsHome = (st, f, periodList, all, Mx, Tx) => {
      const got = Tx.salesSeries(st, f, periodList, all);
      return periodList.every((p, i) => {
        const pf = Object.assign({}, f, { from: p.from, to: p.to });
        const top = Mx.topLine(st, pf);
        const per = {};
        (f.platforms || []).forEach((x) => { per[x] = Mx.topLine(st, Object.assign({}, pf, { platforms: [x] })); });
        const want = { top: top.units_sold > 0 ? top : null, perPlatform: per, mix: Mx.platformMix(st, pf, all) };
        const have = { top: got[i].top, perPlatform: got[i].perPlatform, mix: got[i].mix };
        return JSON.stringify(have) === JSON.stringify(want);
      });
    };
    check("sliceDates exists", typeof M.sliceDates === "function");
    const dayOne = T.periods(dates, "day", "2026-10-02", "2026-10-02");
    const fixtureCases = [
      ["one day", dayOne], ["part and whole weeks", wk], ["daily over the range", T.periods(dates, "day", "2026-09-28", "2026-10-18")],
    ];
    const fixtureFilters = [
      ["both platforms", filters], ["one platform", { platforms: ["Zepto"], cities: null, products: null }],
      ["a city", { platforms: ["Blinkit", "Zepto"], cities: ["Goa"], products: null }], ["no platform picked", { platforms: [], cities: null, products: null }],
    ];
    fixtureCases.forEach(([pn, pl]) => fixtureFilters.forEach(([fn, f]) => check("Fast series equals Home exactly: " + pn + ", " + fn, sameAsHome(store, f, pl, ALL, M, T))));
    // Product filter, built as app.js productFilter builds it: a whole brand (products of that
    // brand on the picked platforms, brands: [brand], categories: null = all its categories) and a
    // single variant (products: [one], brands and categories not narrowed). Fixture with 2 brands,
    // each one group sold on both platforms.
    const grouped = M.makeSales({
      sales: { columns: ["date", "platform", "city", "product", "gmv", "net_sales", "units", "units_without_discount"],
        rows: salesRows.map((r, i) => r.slice(0, 3).concat([(i >> 1) % 3 === 0 ? (r[1] === "Blinkit" ? 3 : 4) : (r[1] === "Blinkit" ? 1 : 2)], r.slice(4))) },
      products: { columns: ["product", "category", "group", "brand", "platform"],
        rows: [[1, "Dry food", 1, "HUFT", "Blinkit"], [2, "Dry food", 1, "HUFT", "Zepto"], [3, "Treats", 2, "Sara's", "Blinkit"], [4, "Treats", 2, "Sara's", "Zepto"]] },
    });
    const productFilters = [
      ["whole brand HUFT", Object.assign({}, filters, { products: [1, 2], brands: ["HUFT"], categories: null })],
      ["one variant", Object.assign({}, filters, { products: [3], brands: null, categories: null })],
      ["whole brand HUFT, one platform", { platforms: ["Zepto"], cities: null, products: [2], brands: ["HUFT"], categories: null }],
    ];
    check("Product fixture: a whole brand is part of the sales, not all of it", M.topLine(grouped, productFilters[0][1]).units_sold > 0 &&
      M.topLine(grouped, productFilters[0][1]).units_sold < M.topLine(grouped, filters).units_sold);
    productFilters.forEach(([fn, f]) => [["part and whole weeks", wk], ["daily over the range", T.periods(dates, "day", "2026-09-28", "2026-10-18")]].forEach(([pn, pl]) =>
      check("Fast series equals Home exactly with a product filter: " + fn + ", " + pn, sameAsHome(grouped, f, pl, ALL, M, T))));
    // Rows not sorted by date: the slice keeps their order, so sums add up the same way.
    const mixed = M.makeSales({
      sales: { columns: ["date", "platform", "city", "product", "gmv", "net_sales", "units", "units_without_discount"], rows: salesRows.slice().reverse().map((r, i) => r.slice(0, 4).concat([r[4] + 0.1 * (i % 7), r[5] + 0.01 * (i % 3), r[6], r[7] + 0.333])) },
      products: { columns: ["product", "category", "group", "brand", "platform"], rows: [[1, "Dry food", 1, "HUFT", "Blinkit"]] },
    });
    const slice = M.sliceDates(mixed, wk[1].from, wk[1].to).rows, filtered = M.applyFilters(mixed.rows, { from: wk[1].from, to: wk[1].to });
    check("sliceDates keeps the rows and their order when rows are not sorted by date", slice.length === filtered.length && slice.every((r, i) => r === filtered[i]), slice.length + " vs " + filtered.length);
    check("Fast series equals Home exactly on rows not sorted by date", sameAsHome(mixed, filters, wk, ALL, M, T) && sameAsHome(mixed, filters, T.periods(dates, "day", "2026-09-28", "2026-10-18"), ALL, M, T));

    // Supply series
    const supply = M.toRecords({
      columns: ["po_date", "platform", "city", "pos_raised", "po_lines", "units_ordered", "units_dispatched", "units_received", "closed_ordered", "closed_received", "units_lost", "days_sum", "days_lines"],
      rows: [
        ["2026-10-01", "Zepto", "Delhi", 1, 2, 100, 90, 80, 100, 80, 20, 10, 2],
        ["2026-10-01", "Blinkit", "Delhi", 1, 2, 500, 400, 300, 500, 300, 200, 10, 2],
        ["2026-10-01", "Instamart", "Delhi", 1, 2, 70, 60, 50, 70, 50, 20, 10, 2],
      ],
    }, "po_date");
    const ss = T.supplySeries(supply, { platforms: ["Blinkit", "Zepto"], cities: null }, T.periods(["2026-10-01"], "day", "2026-10-01", "2026-10-01"), ["Zepto", "Instamart"]);
    check("Supply series only uses supplied platforms in the filter", ss.length === 1 && ss[0].top.units_ordered === 100 && Object.keys(ss[0].perPlatform).join() === "Zepto", JSON.stringify(ss[0] && ss[0].top));

    // ---------- The Trends page's own sums (trends-calc.js), the same checks Node runs ----------
    window.HUFTTrendCalcTests.run(window.HUFTTrendCalc, (name, ok, info) => check("Calc: " + name, ok, info));

  }

  async function pageChecks() {
    // ---------- The Trends page in the real dashboard (needs the API and a signed-in session) ----------
    const w = window.open("index.html?navtest&v=2026-12-19a&t=" + Date.now() + "#trends", "huft-trends-check", "width=1320,height=900");
    if (!w) { check("The check window opened (allow pop-ups for this page)", false); return; }
    await new Promise((r) => w.addEventListener("load", r, { once: true }));
    const d = w.document;
    const until = async (fn, ms = 8000) => { const end = Date.now() + ms; while (Date.now() < end) { try { if (fn()) return true; } catch (e) {} await new Promise((r) => setTimeout(r, 50)); } return false; };
    const shown = (node) => !!node && node.getClientRects().length > 0;
    const $ = (s) => d.querySelector(s), $$ = (s) => Array.from(d.querySelectorAll(s));
    const el = (k) => d.querySelector('[data-el="' + k + '"]');
    const txt = (k) => (el(k) ? el(k).textContent.replace(/\s+/g, " ").trim() : "");
    const settled = () => !$('#page-trends [data-el$="-skeleton"]') && !$("#page-trends .w-stale");
    const redraw = async (fn) => { const n = w.HUFT_TRENDS.draws; fn(); return until(() => w.HUFT_TRENDS.draws > n && settled(), 20000); };
    const ready = await until(() => w.HUFT_STATE && w.HUFT_TRENDS && w.HUFT_TRENDS.draws > 0 && settled(), 30000);
    check("Trends page draws once the data is in (sign in first if this fails)", ready);
    if (ready) {
      const TR = w.HUFT_TRENDS, F = w.HUFT_UI.FMT;
      const P = w.HUFT_DATE_PRESETS(), p14 = P.find((p) => p.id === "14d"), lastDay = w.HUFT_STATE.salesDates[w.HUFT_STATE.salesDates.length - 1];
      check("Opens on the latest day, daily, compare on", TR.state.from === lastDay && TR.state.to === lastDay && TR.state.grain === "day" && TR.state.compare);
      // The checks below read 14 days of charts.
      await redraw(() => { $("#date-range .cal-btn").click(); $('#date-range .cal-preset[data-id="14d"]').click(); });
      check("Trends shows Home's date picker", !!$("#page-trends .filter-card #date-range .cal-btn") && shown($("#page-trends #date-range")));
      check("No date buttons of Trends' own", !$("#tr-presets, #tr-custom"));
      check("Quick picks: latest day, 7, 14, 30, 90 days, this month, last month, all", $$("#date-range .cal-preset").map((b) => b.dataset.id).join() === P.map((p) => p.id).join() && P.length >= 6);
      check("The date line says which dates show and what they're compared with", /^Showing /.test(txt("date-line")) && /Compared with|doesn't reach back/.test(txt("date-compare")));
      check("No zoom strip", !$(".recharts-brush, #trend-zoom"));
      check("One to four headline cards in Home's markup", $$('[data-el^="tr-headline-"].insight').length >= 1 && $$('[data-el^="tr-headline-"].insight').length <= 4);
      // Trends equals Home: ask Home's card call with the same body.
      const body = Object.assign({}, TR.lastBody); delete body.grain;
      const home = (await w.HUFTApi.post("/home/cards/sales", body)).top;
      [["gmv_mrp", F.money], ["units_sold", F.whole], ["discount_pct", F.pct], ["weighted_osa_pct", F.pct]].forEach(([k, f]) =>
        check("Tile " + k + " equals Home", txt("tr-kpi-" + k + "-value") === f(home[k]), txt("tr-kpi-" + k + "-value") + " vs " + f(home[k])));
      [["net", "net_sales", F.money], ["orders", "cities_where_sold", F.whole], ["aov", "aov", F.money], ["asp", "asp", F.money], ["atq", "atq", F.one]].forEach(([b, k, f]) =>
        check("Tree box " + b + " equals Home", txt("tr-tree-box-" + b + "-value") === f(home[k]), txt("tr-tree-box-" + b + "-value")));
      check("Discount comes from totals", Math.abs(home.discount_pct - 100 * (1 - home.net_sales / home.gmv_mrp)) < 1e-6);
      check("No tree box carries an Estimate tag", ["net", "orders", "aov", "asp", "atq"].every((b) => !/Estimate/.test(txt("tr-tree-box-" + b))));
      check("Net sales chart is open under the tree", !!$('[data-el="tr-open-net-plot"] svg.recharts-surface'));
      check("Tree connectors drawn, one path in orange", $$('[data-el^="tr-tree-link-"]').length === 4 && $$('[data-el^="tr-tree-link-"].hot').length >= 1);
      check("No bar charts and no donut", !$("#page-trends .recharts-bar-rectangle, #page-trends .recharts-pie"));
      const charts = ["tr-mix-plot", "tr-discount-plot", "tr-supply-plot", "tr-avail-grid", "tr-movers-plot"];
      check("Every chart drawn", charts.every((k) => shown(el(k))), charts.filter((k) => !shown(el(k))).join());
      el("tr-tree-box-orders").click();
      check("A tree box opens its own chart", await until(() => !!$('[data-el="tr-open-orders"] svg.recharts-surface')));
      el("tr-tree-box-orders").click();
      check("A second click closes it", await until(() => !el("tr-tree-open")));
      el("tr-tree-box-net").click();
      await until(() => !!el("tr-open-net"));
      // Weekly, monthly on any range, compare off.
      check("Weekly redraws", await redraw(() => $('#tr-grain [data-grain="week"]').click()));
      el("tr-open-net-table-toggle").click();
      await until(() => $$('[data-el="tr-open-net"] table.tv tbody th').length > 0);
      const rows = $$('[data-el="tr-open-net"] table.tv tbody th').map((t) => t.textContent.trim());
      check("Weekly rows are weeks", rows.length > 0 && rows.every((r) => r.startsWith("Week of")), rows.join());
      el("tr-open-net-table-toggle").click();
      await redraw(() => $('#tr-grain [data-grain="month"]').click());
      check("Monthly works on 14D, no message", !/Monthly needs/.test(txt("tr-mix")) && !!$('[data-el="tr-open-net-plot"] svg.recharts-surface'));
      await redraw(() => $('#tr-grain [data-grain="day"]').click());
      await redraw(() => $('#tr-compare [data-compare="off"]').click());
      check("Compare off: no 'vs' on the tiles, movers ask to turn it on", !/vs previous/.test(txt("tr-kpis")) && /Turn Compare on/.test(txt("tr-movers")));
      await redraw(() => $('#tr-compare [data-compare="on"]').click());
      // 30 days: the filter change time.
      const pick = (id) => { $("#date-range .cal-btn").click(); $('#date-range .cal-preset[data-id="' + id + '"]').click(); };
      await redraw(() => pick("30d"));
      check("30D redraw under 200 ms (" + TR.lastDrawMs + " ms)", TR.lastDrawMs < 200, TR.lastDrawMs);
      await redraw(() => pick("14d"));
      // Going to Home: the filter card goes back.
      w.location.hash = "home";
      check("Filter card goes back to Home", await until(() => !$("#page-home").hidden && !!$("#page-home .filter-card")));
      check("Home keeps the same dates, with no compare text", w.HUFT_STATE.picked.from === p14.from && txt("date-compare") === "");
      w.location.hash = "trends";
      check("Back on Trends, the filter card comes along", await until(() => !!$("#page-trends .filter-card")));
    }
  }

  dataFree().then(show);
  document.getElementById("run-page").addEventListener("click", () => pageChecks().catch((e) => check("Page checks ran", false, e.message)).then(show));
})();
