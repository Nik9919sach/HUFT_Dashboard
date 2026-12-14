// Trends page: Home's numbers as lines over days, weeks or months.
// The platform, location and product filters are Home's own filter card, moved onto this page
// while it is open. The dates are Trends' own and never change Home's.
// Every value comes from the API, one call per chart (/api/v1/trends/...), worked out by the same
// formulas as Home over each period, so a period's value is what Home shows with that period as
// its date range. A chart that fails shows Retry; the others still draw. Drawing: HUFTChart.
(function () {
  "use strict";
  const T = window.HUFTTrends, C = window.HUFTChart, UI = window.HUFT_UI, API = window.HUFTApi;
  const { money, whole, one, pct } = UI.FMT;
  const COLOR = UI.PLATFORM_COLOR;
  const ALL_COLOR = "#2b2b2b";
  const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAY_MS = 86400000;

  const page = document.getElementById("page-trends");
  const slot = document.getElementById("trend-filter-slot");
  const card = document.querySelector(".filter-card");
  const home = { parent: card.parentNode, next: card.nextSibling };

  const state = { grain: "day", from: null, to: null, preset: "sales" };
  const charts = {};          // chart id -> what was last drawn ({ periods, series, fmt })
  let ready = false, dirty = true, drawnWidth = 0;

  // Counts can get axis ticks like 0.5 when they are small: show those as they are.
  const frac = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
  const count = (v) => (v == null ? "–" : Number.isInteger(v) ? whole(v) : frac.format(v));
  const FMT_OF = { money: money, whole: count, one: one, pct: pct };
  // Axis labels: lakh and crore values written short so they fit (₹40 L, ₹1.2 Cr). Tooltips keep the full number.
  const short = (prefix, small) => (v) => {
    const a = Math.abs(v);
    return a >= 1e7 ? prefix + frac.format(v / 1e7) + " Cr" : a >= 1e5 ? prefix + frac.format(v / 1e5) + " L" : small(v);
  };
  const AXIS_OF = new Map([[money, short("₹", money)], [count, short("", count)]]);
  const minus = (iso, n) => new Date(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) - n * DAY_MS).toISOString().slice(0, 10);
  const perCity = () => "per selling city" + (state.grain === "day" ? "" : " in the " + state.grain);
  const availCard = (key) => UI.AVAIL_CARDS.find((d) => d.key === key);

  // ---------- series, from one chart's answer r ----------
  // One line for the picked platforms together (named after the platform when only one is picked).
  const clean = (list) => (list || []).map((v) => (v != null && isFinite(v) ? v : null));
  function together(ctx, r) {
    const solo = ctx.picked.length === 1;
    return [{ name: solo ? ctx.picked[0] : "All picked platforms", color: solo ? COLOR[ctx.picked[0]] : ALL_COLOR, values: clean(r.all) }];
  }
  const byPlatform = (ctx, r) => ctx.picked.map((p) => ({ name: p, color: COLOR[p], values: clean(r.by_platform[p]) }));
  const bySupplyPlatform = (ctx, r) => r.platforms.map((p) => ({ name: p, color: COLOR[p], values: clean(r.by_platform[p]) }));

  // ---------- chart list, per section ----------
  const fromCard = (def, extra) => Object.assign({ id: def.key, label: def.label, estimate: !!def.estimate, fmt: FMT_OF[def.fmt] }, extra);
  const TOP_SUB = {
    gmv_mrp: () => "₹ at MRP (full price)",
    net_sales: () => "₹ customers paid",
    units_sold: () => "Units sold",
    discount_pct: () => "% off MRP, from totals",
    aov: () => "₹ net sales " + perCity(),
    atq: () => "Units " + perCity(),
    platform_mix: (ctx) => (ctx.picked.length > 1 ? "% of units sold on the picked platforms" : "% of HUFT units on all platforms"),
    contribution_pct: () => "% of pet category sales (Gobble Cube)",
  };
  const GROUPS = [
    { id: "trend-top", kind: "sales", charts: UI.SALES_CARDS.map((d) => fromCard(d, {
      sub: TOP_SUB[d.key], call: "sales/" + d.key,
      series: d.key === "platform_mix" ? byPlatform : together,
    })) },
    { id: "trend-tree", kind: "sales", charts: [
      { id: "tree_net_sales", area: "net", label: "Net sales", fmt: money, sub: () => "₹ = AOV x Orders", call: "sales/net_sales", series: together },
      { id: "tree_aov", area: "aov", label: "AOV", estimate: true, fmt: money, sub: () => "₹ " + perCity() + " = ASP x ATQ", call: "sales/aov", series: together },
      { id: "tree_orders", area: "ord", label: "Orders", estimate: true, fmt: count,
        sub: () => "Selling cities" + (state.grain === "day" ? "" : " in the " + state.grain), call: "sales/cities_where_sold", series: together },
      { id: "tree_asp", area: "asp", label: "ASP", fmt: money, sub: () => "₹ per unit sold", call: "sales/asp", series: together },
      { id: "tree_atq", area: "atq", label: "ATQ", estimate: true, fmt: one, sub: () => "Units " + perCity(), call: "sales/atq", series: together },
    ] },
    { id: "trend-discount", kind: "sales", charts: [
      { id: "discount", label: "Discount", fmt: pct, sub: (ctx) => (ctx.picked.length > 1 ? "% off MRP, all picked platforms and each platform" : "% off MRP"),
        call: "sales/discount_pct", series: (ctx, r) => (ctx.picked.length > 1 ? together(ctx, r).concat(byPlatform(ctx, r)) : byPlatform(ctx, r)) },
    ] },
    { id: "trend-avail", kind: "sales", charts: [
      { id: "weighted_osa_pct", sub: () => "% of shelf time in stock, weighted by units sold" },
      { id: "out_of_stock_pct", sub: () => "100% minus weighted OSA. Lower is better" },
      { id: "ds_listing_pct", sub: () => "Average share of dark stores listing HUFT",
        // With single variants picked, listing covers only the cities where they sold (as on Home).
        estimate: (ctx, r) => !!r.estimate },
    ].map((c) => Object.assign({ label: availCard(c.id).label, fmt: pct, call: "availability/" + c.id, series: byPlatform }, c)) },
    { id: "trend-supply", kind: "supply", charts: [
      { id: "supply_units_ordered", label: "Units ordered", fmt: count, sub: () => "Units on the platform POs", call: "supply/units_ordered", series: bySupplyPlatform },
      { id: "supply_grn_fill_rate_pct", label: "Received rate (GRN fill rate)", fmt: pct, sub: () => "% of ordered units received, closed POs", call: "supply/grn_fill_rate_pct", series: bySupplyPlatform },
      { id: "supply_units_lost", label: "Units lost", fmt: count, sub: () => "Ordered minus received, closed POs", call: "supply/units_lost", series: bySupplyPlatform },
    ] },
  ];

  // ---------- page structure (built once) ----------
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  GROUPS.forEach((g) => {
    const sec = document.getElementById(g.id);
    g.el = sec;
    g.grid = sec.querySelector(".trend-grid");
    g.gate = sec.querySelector(".trend-gate");
    g.grid.innerHTML = g.charts.map((c) =>
      '<figure class="panel trend-card" data-chart="' + c.id + '"' + (c.area ? ' style="grid-area:' + c.area + '"' : "") + ">" +
      '<figcaption><span class="chart-title">' + esc(c.label) + ' <span class="tag" hidden>Estimate</span></span><span class="chart-sub"></span></figcaption>' +
      '<div class="trend-legend"></div><div class="trend-plot"></div></figure>').join("");
    g.charts.forEach((c) => {
      const fig = g.grid.querySelector('[data-chart="' + c.id + '"]');
      c.tag = fig.querySelector(".tag");
      c.sub_el = fig.querySelector(".chart-sub");
      c.legend = fig.querySelector(".trend-legend");
      c.plot = fig.querySelector(".trend-plot");
    });
  });

  // ---------- date presets and grain ----------
  function presets() {
    const S = window.HUFT_STATE;
    const sd = S.salesDates, all = S.salesDates.concat(S.supplyDates).sort();
    const sLast = sd[sd.length - 1];
    const list = [
      { id: "sales", label: "Sales dates", from: sd[0], to: sLast },
      { id: "all", label: "All dates", from: all[0], to: all[all.length - 1] },
      { id: "last7", label: "Last 7 days", from: minus(sLast, 6), to: sLast },
      { id: "last14", label: "Last 14 days", from: minus(sLast, 13), to: sLast },
    ];
    Array.from(new Set(all.map((x) => x.slice(0, 7)))).forEach((ym) => {
      const y = +ym.slice(0, 4), m = +ym.slice(5, 7);
      list.push({ id: "m-" + ym, label: MONTH_NAMES[m - 1] + " " + y, from: ym + "-01",
        to: ym + "-" + String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, "0") });
    });
    return list;
  }
  function renderControls() {
    const S = window.HUFT_STATE;
    document.getElementById("trend-presets").innerHTML = presets().map((p) =>
      '<button type="button" class="chip' + (p.id === state.preset ? " on" : "") + '" data-preset="' + p.id + '" aria-pressed="' + (p.id === state.preset) + '">' + p.label + "</button>").join("");
    document.querySelectorAll("#trend-grain [data-grain]").forEach((b) => {
      const on = b.dataset.grain === state.grain;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    });
    const inRange = (list) => list.filter((d) => d >= state.from && d <= state.to).length;
    const days = (n) => n + (n === 1 ? " day" : " days");
    document.getElementById("trend-range").textContent = (state.from === state.to ? UI.niceDate(state.from) : UI.niceDate(state.from) + " to " + UI.niceDate(state.to)) +
      " · sales on " + days(inRange(S.salesDates)) + ", POs on " + days(inRange(S.supplyDates));
  }
  document.getElementById("trend-presets").addEventListener("click", (e) => {
    const b = e.target.closest("[data-preset]");
    if (!b) return;
    const p = presets().find((x) => x.id === b.dataset.preset);
    Object.assign(state, { preset: p.id, from: p.from, to: p.to });
    refresh();
  });
  document.getElementById("trend-grain").addEventListener("click", (e) => {
    const b = e.target.closest("[data-grain]");
    if (!b) return;
    state.grain = b.dataset.grain;
    refresh();
  });

  // ---------- drawing ----------
  function gateText(months) {
    return "Monthly needs at least " + T.MIN_MONTHS + " months of data. The data covers " + months + (months === 1 ? " month" : " months") + " so far.";
  }

  function drawChart(c, ctx, r, emptyText) {
    const periods = r.periods;
    const opts = { periods: periods, series: c.series(ctx, r), fmt: c.fmt, axisFmt: AXIS_OF.get(c.fmt) || c.fmt };
    charts[c.id] = opts;
    c.plot.classList.remove("w-loading");
    c.sub_el.textContent = c.sub(ctx);
    c.tag.hidden = !(typeof c.estimate === "function" ? c.estimate(ctx, r) : c.estimate);
    c.legend.innerHTML = opts.series.map((s) => '<span><span class="dot" style="background:' + s.color + '"></span>' + esc(s.name) + "</span>").join("");
    if (!periods.length || !opts.series.length) {
      if (c.plot._tchartOff) c.plot._tchartOff();
      c.plot.innerHTML = '<p class="chart-empty">' + emptyText + "</p>";
      return;
    }
    C.line(c.plot, opts);
  }
  function chartFailed(c, err, retry) {
    if (c.plot._tchartOff) c.plot._tchartOff();
    c.plot.classList.remove("w-loading");
    c.plot.innerHTML = '<p class="chart-empty">Couldn\'t load' + (err && err.status === 422 ? ": " + esc(err.message) : "") +
      '. <button type="button" class="w-retry">Retry</button></p>';
    c.plot.querySelector(".w-retry").addEventListener("click", retry);
  }

  // One call per chart; charts that show the same numbers share a call. A newer draw cancels
  // the calls of the one before. Resolves when every chart has drawn or failed.
  let drawCtl = null;
  function draw() {
    const S = window.HUFT_STATE;
    const f = window.HUFT_FILTERS();
    drawnWidth = page.clientWidth;
    renderControls();
    const nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0);
    document.getElementById("trend-empty").hidden = !nothing;

    const inRange = (list) => list.filter((d) => d >= state.from && d <= state.to);
    const gated = (dates) => state.grain === "month" && T.monthsCovered(inRange(dates)) < T.MIN_MONTHS;
    const salesGate = gated(S.salesDates), supplyGate = gated(S.supplyDates);
    const supplyPicked = f.platforms.filter((p) => S.supplyPlatforms.indexOf(p) >= 0);
    const ctx = { picked: f.platforms, supplyPicked: supplyPicked };
    const body = Object.assign(window.HUFT_REQUEST(f), { from: state.from, to: state.to, grain: state.grain });
    if (drawCtl) drawCtl.abort();
    const ctl = drawCtl = new AbortController();
    const asked = new Map();
    const ask = (path) => {
      if (!asked.has(path)) asked.set(path, API.post("/trends/" + path, body, ctl.signal));
      return asked.get(path);
    };
    const jobs = [];

    document.getElementById("trend-blinkit").hidden = f.platforms.indexOf("Blinkit") < 0;
    GROUPS.forEach((g) => {
      const isSupply = g.kind === "supply";
      const gate = isSupply ? supplyGate : salesGate;
      // Nothing picked: the "Pick at least one ..." note says so; no empty sales charts under it.
      const none = isSupply ? !supplyPicked.length : nothing;
      g.gate.hidden = !gate || none;
      g.gate.textContent = gate ? gateText(T.monthsCovered(inRange(isSupply ? S.supplyDates : S.salesDates))) : "";
      if (isSupply) document.getElementById("trend-supply-none").hidden = !none;
      g.grid.hidden = gate || none;
      if (gate || none) return;
      const empty = isSupply ? "No POs in the picked dates. Try All dates." : "No sales in the picked dates.";
      g.charts.forEach((c) => {
        c.plot.classList.add("w-loading");
        const run = (p) => p.then((r) => { if (!ctl.signal.aborted) drawChart(c, ctx, r, empty); },
          (err) => { if (!ctl.signal.aborted && err.name !== "AbortError") chartFailed(c, err, () => run(API.post("/trends/" + c.call, body, ctl.signal))); });
        jobs.push(run(ask(c.call)));
      });
    });
    return Promise.allSettled(jobs);
  }

  // Draw only while the page shows: the charts draw at their real width.
  function refresh() {
    dirty = true;
    if (!ready || page.hidden) return;
    dirty = false;
    draw().then(() => { api.draws++; });
  }

  // ---------- the shared filter card ----------
  function placeCard(onTrends) {
    if (onTrends && card.parentNode !== slot) slot.appendChild(card);
    else if (!onTrends && card.parentNode === slot) home.parent.insertBefore(card, home.next);
  }
  document.addEventListener("huft:page", (e) => {
    const on = e.detail.page === "trends";
    placeCard(on);
    if (on && dirty) refresh();
    else if (on) redrawIfResized();
  });

  // The window changed size: draw the same charts again at the new width.
  function redrawIfResized() {
    if (!ready || page.hidden || page.clientWidth === drawnWidth) return;
    drawnWidth = page.clientWidth;
    GROUPS.forEach((g) => { if (!g.grid.hidden) g.charts.forEach((c) => { if (c.plot.querySelector("svg")) C.line(c.plot, charts[c.id]); }); });
  }
  let resizeTimer = 0;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(redrawIfResized, 150); });

  // ---------- start: once Home has loaded the data ----------
  function init() {
    if (ready) return;
    const sd = window.HUFT_STATE.salesDates;
    state.from = sd[0];
    state.to = sd[sd.length - 1];
    ready = true;
    document.getElementById("trend-loading").hidden = true;
    refresh();
  }
  document.addEventListener("huft:data", init);
  // draws: how many draws have finished (test pages wait on it).
  const api = { refresh: refresh, state: state, charts: charts, draws: 0 };
  window.HUFT_TRENDS = api;
  if (window.HUFT_STATE) init();   // single-file copy: the data was already there
})();
