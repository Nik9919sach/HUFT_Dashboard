// Trends page: Home's numbers as lines over days, weeks or months.
// The platform, location and product filters are Home's own filter card, moved onto this page
// while it is open. The dates are Trends' own and never change Home's.
// Every value comes from the API, one call per chart (/api/v1/trends/...), worked out by the same
// formulas as Home over each period, so a period's value is what Home shows with that period as
// its date range. A chart that fails shows Retry; the others still draw.
// Drawing: trends-view.js (React + Recharts from site/vendor/), loaded the first time Trends opens,
// so Home never waits for it. Zoom (the brush in the Trends bar) only picks which periods show:
// it asks the server nothing and changes no value.
(function () {
  "use strict";
  const T = window.HUFTTrends, UI = window.HUFT_UI, API = window.HUFTApi;
  const VERSION = "2026-12-15a";
  const VENDOR = ["vendor/react-18.3.1.min.js", "vendor/react-dom-18.3.1.min.js", "vendor/prop-types-15.8.1.min.js",
    "vendor/recharts-2.15.4.min.js", "vendor/htm-3.1.1.min.js", "trends-view.js?v=" + VERSION];
  const { money, whole, one, pct } = UI.FMT;
  const COLOR = UI.PLATFORM_COLOR;
  const ALL_COLOR = "#2b2b2b";
  const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAY_MS = 86400000;

  const page = document.getElementById("page-trends");
  const slot = document.getElementById("trend-filter-slot");
  const card = document.querySelector(".filter-card");
  const home = { parent: card.parentNode, next: card.nextSibling };

  // zoom: null (every period) or { from, to } period keys, set by the brush.
  const state = { grain: "day", from: null, to: null, preset: "sales", zoom: null };
  const views = {};           // chart id -> what its card shows (see trends-view.js Card)
  let ready = false, dirty = true;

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
    g.el = document.getElementById(g.id);
    g.grid = g.el.querySelector(".trend-grid");
    g.gate = g.el.querySelector(".trend-gate");
  });

  // The drawing code, once: scripts added in order (async=false keeps that order).
  let vendor = null;
  function loadView() {
    if (!vendor) vendor = Promise.all(VENDOR.map((src) => new Promise((ok, fail) => {
      const el = document.createElement("script");
      el.src = src; el.async = false;
      el.onload = ok; el.onerror = () => fail(new Error("Couldn't load " + src));
      document.head.appendChild(el);
    })));
    return vendor;
  }
  const V = () => window.HUFTTrendView;
  // Paint at most once a frame per section; a card redraws only when its own view changed
  // (each change makes a new view object, and cards are memoised on it).
  const queued = new Set();
  let frame = 0;
  function paintNow(g) { V().grid(g.grid, { views: g.charts.map((c) => views[c.id]), zoom: state.zoom, grain: state.grain }); }
  function paint(g) {
    queued.add(g);
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; const list = Array.from(queued); queued.clear(); list.forEach(paintNow); });
  }
  const paintAll = () => GROUPS.forEach((g) => { if (!g.grid.hidden) paint(g); });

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

  // ---------- zoom ----------
  // The strip shows the picked platforms' net sales (the same call as the Net sales chart).
  const zoomBox = document.getElementById("trend-zoom"), zoomField = document.getElementById("trend-zoom-field");
  let zoomData = null, zoomVersion = 0;
  function setZoom(fromKey, toKey) {
    const keys = zoomData ? zoomData.periods.map((p) => p.key) : [];
    const whole = !keys.length || (fromKey <= keys[0] && toKey >= keys[keys.length - 1]);
    state.zoom = whole ? null : { from: fromKey, to: toKey };
    document.getElementById("trend-zoom-reset").disabled = !state.zoom;
    paintAll();
  }
  function paintZoom(bump) {
    if (bump) zoomVersion++;
    const ok = zoomData && zoomData.periods.length > 2;
    zoomField.hidden = !ok;
    if (!ok) return V().zoom(zoomBox, null);
    const keys = zoomData.periods.map((p) => p.key);
    const a = state.zoom ? Math.max(0, keys.findIndex((k) => k >= state.zoom.from)) : 0;
    let b = keys.length - 1;
    if (state.zoom) while (b > 0 && keys[b] > state.zoom.to) b--;
    V().zoom(zoomBox, { version: zoomVersion, periods: zoomData.periods, values: zoomData.values, range: [a, b],
      onRange: (i, j) => setZoom(keys[i], keys[j]) });
  }
  document.getElementById("trend-zoom-reset").addEventListener("click", () => { setZoom("", "\uffff"); paintZoom(true); });

  // ---------- drawing ----------
  function gateText(months) {
    return "Monthly needs at least " + T.MIN_MONTHS + " months of data. The data covers " + months + (months === 1 ? " month" : " months") + " so far.";
  }

  function viewOf(c, ctx) {
    return Object.assign({}, views[c.id], { id: c.id, label: c.label, area: c.area, sub: c.sub(ctx) });
  }
  function drawChart(c, ctx, r, emptyText) {
    views[c.id] = Object.assign(viewOf(c, ctx), {
      status: "ok", stale: false, error: null, periods: r.periods, series: c.series(ctx, r),
      estimate: typeof c.estimate === "function" ? c.estimate(ctx, r) : !!c.estimate,
      fmt: c.fmt, axisFmt: AXIS_OF.get(c.fmt) || c.fmt, emptyText: emptyText,
    });
  }
  function chartFailed(c, ctx, err, retry) {
    views[c.id] = Object.assign(viewOf(c, ctx), { status: "error", stale: false,
      error: err && err.status === 422 ? err.message : null, onRetry: retry });
  }

  // One call per chart; charts that show the same numbers share a call. A newer draw cancels
  // the calls of the one before. Resolves when every chart has drawn or failed.
  let drawCtl = null;
  async function draw() {
    const S = window.HUFT_STATE;
    const f = window.HUFT_FILTERS();
    renderControls();
    const nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0);
    document.getElementById("trend-empty").hidden = !nothing;

    const inRange = (list) => list.filter((d) => d >= state.from && d <= state.to);
    const gated = (dates) => state.grain === "month" && T.monthsCovered(inRange(dates)) < T.MIN_MONTHS;
    const salesGate = gated(S.salesDates), supplyGate = gated(S.supplyDates);
    const supplyPicked = f.platforms.filter((p) => S.supplyPlatforms.indexOf(p) >= 0);
    const ctx = { picked: f.platforms, supplyPicked: supplyPicked };
    const body = Object.assign(window.HUFT_REQUEST(f), { from: state.from, to: state.to, grain: state.grain });
    api.lastBody = body;
    if (drawCtl) drawCtl.abort();
    const ctl = drawCtl = new AbortController();
    const asked = new Map();
    const ask = (path) => {
      if (!asked.has(path)) asked.set(path, API.post("/trends/" + path, body, ctl.signal));
      return asked.get(path);
    };
    ask("sales/net_sales");      // the zoom strip's numbers too: ask before the drawing code loads
    try { await loadView(); } catch (err) {
      vendor = null;
      document.getElementById("trend-loading").hidden = false;
      document.getElementById("trend-loading").textContent = "Couldn't load the charts. Reload the page to try again.";
      return [];
    }
    if (ctl.signal.aborted) return [];
    state.zoom = null;
    document.getElementById("trend-zoom-reset").disabled = true;
    zoomData = null;
    paintZoom(true);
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
      // While the new numbers load, the old picture stays, faded (no jump, no flash).
      g.charts.forEach((c) => { views[c.id] = Object.assign(viewOf(c, ctx), { status: "loading", stale: !!views[c.id] && !!views[c.id].series }); });
      paint(g);
      g.charts.forEach((c) => {
        const run = (p) => p.then((r) => {
          if (ctl.signal.aborted) return;
          drawChart(c, ctx, r, empty);
          paint(g);
          if (c.call === "sales/net_sales" && c.id === "net_sales") { zoomData = { periods: r.periods, values: together(ctx, r)[0].values }; paintZoom(true); }
        }, (err) => {
          if (ctl.signal.aborted || err.name === "AbortError") return;
          chartFailed(c, ctx, err, () => { views[c.id] = Object.assign({}, views[c.id], { status: "loading" }); paint(g); run(API.post("/trends/" + c.call, body, ctl.signal)); });
          paint(g);
        });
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
  });
  // Resizing needs nothing here: every chart follows its card's width (ResponsiveContainer).

  // ---------- start: once Home has loaded the data ----------
  function init() {
    if (ready) return;
    const sd = window.HUFT_STATE.salesDates;
    state.from = sd[0];
    state.to = sd[sd.length - 1];
    ready = true;
    document.getElementById("trend-loading").hidden = true;
    refresh();
    // Home has drawn: fetch the chart code while the browser is idle, so opening Trends doesn't wait for it.
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1500));
    idle(() => loadView().catch(() => { vendor = null; }), { timeout: 4000 });
  }
  document.addEventListener("huft:data", init);
  // draws: how many draws have finished (test pages wait on it).
  // zoom(fromKey, toKey): what dragging the brush does. lastBody: the body of the last calls.
  const api = { refresh: refresh, state: state, views: views, draws: 0, lastBody: null,
    zoom: (a, b) => { setZoom(a, b); paintZoom(true); } };
  window.HUFT_TRENDS = api;
  if (window.HUFT_STATE) init();   // single-file copy: the data was already there
})();
