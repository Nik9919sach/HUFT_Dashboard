// Trends page: Home's numbers over days, weeks or months.
// The platform, location and product filters are Home's own filter card, moved onto this page
// while it is open. The dates are Trends' own (quick period buttons) and never change Home's.
// Top of the page: summary cards with Home's own numbers for the picked dates (/api/v1/home/cards/sales,
// once for the dates and once for the same number of days before, for the change badge), net
// sales as bars with a 7-day average, and each platform's share of net sales as a ring. Clicking a
// card shows that metric by period as bars with value labels.
// Every chart value comes from the API, one call per chart (/api/v1/trends/...), worked out by the
// same formulas as Home over each period, so a period's value is what Home shows with that period
// as its date range. A chart that fails shows Retry; the others still draw.
// Drawing: trends-view.js (React + Recharts from site/vendor/), loaded the first time Trends opens,
// so Home never waits for it.
(function () {
  "use strict";
  const T = window.HUFTTrends, UI = window.HUFT_UI, API = window.HUFTApi;
  const VERSION = "2026-12-15b";
  const VENDOR = ["vendor/react-18.3.1.min.js", "vendor/react-dom-18.3.1.min.js", "vendor/prop-types-15.8.1.min.js",
    "vendor/recharts-2.15.4.min.js", "vendor/htm-3.1.1.min.js", "trends-view.js?v=" + VERSION];
  const { money, whole, one, pct } = UI.FMT;
  const COLOR = UI.PLATFORM_COLOR;
  const ALL_COLOR = "#2b2b2b";
  const OTHER_COLOR = "#c9c5bd";
  const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAY_MS = 86400000;
  const AVG_DAYS = 7;           // the main chart's average line, Daily only
  // Cards whose change is neither good nor bad by itself: no green or red.
  const NEUTRAL = new Set(["discount_pct", "platform_mix"]);

  const page = document.getElementById("page-trends");
  const slot = document.getElementById("trend-filter-slot");
  const card = document.querySelector(".filter-card");
  const home = { parent: card.parentNode, next: card.nextSibling };
  const kpiEl = document.getElementById("trend-kpis");
  const drillEl = document.getElementById("trend-drill");
  const mainEl = document.getElementById("trend-main");
  const mainChartEl = document.getElementById("trend-main-chart");
  const ringEl = document.getElementById("trend-main-ring");

  // drill: the key of the clicked summary card (its chart shows under the cards), or null.
  const state = { grain: "day", from: null, to: null, preset: "30d", drill: null };
  const views = {};           // chart id -> what its card shows (see trends-view.js Card)
  // Home's card numbers for the picked dates (now) and the same number of days before (prev).
  let summary = { status: "loading", now: null, prev: null, days: 0 };
  let ready = false, dirty = true, nothing = false;

  // Counts can get axis ticks like 0.5 when they are small: show those as they are.
  const frac = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
  const count = (v) => (v == null ? "–" : Number.isInteger(v) ? whole(v) : frac.format(v));
  const FMT_OF = { money: money, whole: count, one: one, pct: pct };
  // Axis and bar labels: lakh and crore values written short so they fit (₹40 L, ₹1.2 Cr). Tooltips keep the full number.
  const short = (prefix, small) => (v) => {
    const a = Math.abs(v);
    return a >= 1e7 ? prefix + frac.format(v / 1e7) + " Cr" : a >= 1e5 ? prefix + frac.format(v / 1e5) + " L" : small(v);
  };
  const AXIS_OF = new Map([[money, short("₹", money)], [count, short("", count)]]);
  const isoOf = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
  const minus = (iso, n) => new Date(isoOf(iso) - n * DAY_MS).toISOString().slice(0, 10);
  const dayCount = (a, b) => Math.round((isoOf(b) - isoOf(a)) / DAY_MS) + 1;
  const perCity = () => "per selling city" + (state.grain === "day" ? "" : " in the " + state.grain);
  const availCard = (key) => UI.AVAIL_CARDS.find((d) => d.key === key);
  const byWord = () => ({ day: "by day", week: "by week", month: "by month" }[state.grain]);

  // ---------- series, from one chart's answer r ----------
  // One series for the picked platforms together (named after the platform when only one is picked).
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
  // The summary group's charts are not cards of their own: they feed the sparklines, the main
  // chart (net sales) and the clicked card's chart.
  const GROUPS = [
    { id: "trend-summary", kind: "sales", summary: true, charts: UI.SALES_CARDS.map((d) => fromCard(d, {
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
  GROUPS.forEach((g) => {
    g.el = document.getElementById(g.id);
    g.grid = g.summary ? mainEl : g.el.querySelector(".trend-grid");
    g.gate = g.el.querySelector(".trend-gate");
  });
  const SUMMARY = GROUPS[0];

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
  function paintNow(g) {
    if (g.summary) return paintSummary();
    V().grid(g.grid, { views: g.charts.map((c) => views[c.id]), grain: state.grain });
  }
  function paint(g) {
    queued.add(g);
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; const list = Array.from(queued); queued.clear(); list.forEach(paintNow); });
  }

  // ---------- summary cards, main chart, ring, clicked card ----------
  // The change badge: % change for amounts and counts, points for percentages.
  function badgeOf(def, now, prev) {
    const a = now.top[def.key], b = prev.top[def.key];
    if (a == null || b == null) return null;
    if (def.key === "platform_mix" && now.mix.lead !== prev.mix.lead) return null;   // a different platform leads
    const points = def.fmt === "pct";
    if (!points && b === 0) return null;
    const diff = points ? a - b : (100 * (a - b)) / Math.abs(b);
    if (!isFinite(diff)) return null;
    const flat = Math.abs(diff) < 0.05;
    const up = diff > 0;
    const tone = flat || NEUTRAL.has(def.key) ? "flat" : up === !def.lowerBetter ? "good" : "bad";
    return { text: (flat ? "" : up ? "▲ " : "▼ ") + one(Math.abs(diff)) + (points ? " pts" : "%"), tone: tone };
  }
  function kpiItems() {
    const now = summary.now, prev = summary.prev;
    const picked = window.HUFT_FILTERS().platforms;
    return UI.SALES_CARDS.map((def) => {
      const v = views[def.key];
      let spark = v && v.series && v.series.length ? v.series[0].values : null;
      let unit = def.unit || "";
      if (def.key === "platform_mix" && now) {
        const lead = now.mix.lead || picked[0];
        unit = picked.length > 1 ? "on " + lead : "of HUFT units";
        const s = v && v.series && v.series.find((x) => x.name === lead);
        spark = s ? s.values : spark;
      }
      return { key: def.key, label: def.label, estimate: !!def.estimate, unit: unit, spark: spark,
        status: summary.status === "error" ? "error" : now ? (summary.status === "loading" ? "loading" : "ok") : "loading",
        value: now ? UI.FMT[def.fmt](now.top[def.key]) : "…",
        badge: now && prev ? badgeOf(def, now, prev) : null,
        note: now && !prev ? "No earlier data to compare" : "" };
    });
  }
  function ringProps() {
    const now = summary.now, picked = window.HUFT_FILTERS().platforms;
    let slices = [];
    if (now) {
      slices = now.per_platform.map((p) => ({ name: p.platform, color: COLOR[p.platform], value: p.m.net_sales }));
      if (slices.length === 1) {
        // One platform picked: its share of HUFT net sales on every platform.
        const rest = (now.all_platforms.net_sales || 0) - (slices[0].value || 0);
        if (rest > 0) slices.push({ name: "Other platforms", color: OTHER_COLOR, value: rest });
      }
    }
    const total = slices.reduce((a, s) => a + (s.value || 0), 0);
    return { slices: slices, total: total, fmt: money, pctFmt: pct, status: summary.status, emptyText: "No sales in the picked dates.",
      title: "Net sales by platform", centre: picked.length > 1 ? "Net sales" : "All platforms",
      sub: picked.length > 1 ? "Share of the picked platforms' net sales" : "Share of HUFT net sales on all platforms" };
  }
  function pick(key) {
    state.drill = state.drill === key ? null : key;
    paintSummary();
  }
  function paintSummary() {
    if (!V()) return;
    kpiEl.hidden = nothing;
    V().kpis(kpiEl, { items: nothing ? [] : kpiItems(), active: state.drill, onPick: pick,
      compareText: "vs previous " + summary.days + (summary.days === 1 ? " day" : " days") });
    const off = nothing || mainEl.hidden;
    const def = state.drill && UI.SALES_CARDS.find((d) => d.key === state.drill);
    V().drill(drillEl, off || !def || !views[def.key] ? null : { view: views[def.key], grain: state.grain,
      title: def.label + " " + byWord(), onClose: () => pick(def.key) });
    V().main(mainChartEl, off || !views.net_sales ? null : { view: views.net_sales, grain: state.grain,
      title: "Net sales " + byWord(), avg: state.grain === "day" ? AVG_DAYS : null, avgName: AVG_DAYS + "-day average" });
    V().ring(ringEl, off ? null : ringProps());
  }

  // ---------- quick periods and grain ----------
  // Each ends on the last sales date and starts no earlier than the first. This month: the month
  // of the last sales date. All dates: sales and supply dates together.
  function presets() {
    const S = window.HUFT_STATE;
    const sd = S.salesDates, all = S.salesDates.concat(S.supplyDates).sort();
    const first = sd[0], sLast = sd[sd.length - 1];
    const from = (d) => (d < first ? first : d);
    const ym = sLast.slice(0, 7);
    return [
      { id: "7d", label: "7D", title: "Last 7 days", from: from(minus(sLast, 6)), to: sLast },
      { id: "30d", label: "30D", title: "Last 30 days", from: from(minus(sLast, 29)), to: sLast },
      { id: "90d", label: "90D", title: "Last 90 days", from: from(minus(sLast, 89)), to: sLast },
      { id: "month", label: "This month", title: MONTH_NAMES[+ym.slice(5, 7) - 1] + " " + ym.slice(0, 4) + ", the month of the latest sales",
        from: from(ym + "-01"), to: sLast },
      { id: "all", label: "All dates", title: "Every sales and PO date", from: all[0], to: all[all.length - 1] },
    ];
  }
  function renderControls() {
    const S = window.HUFT_STATE;
    document.getElementById("trend-presets").innerHTML = presets().map((p) =>
      '<button type="button" class="chip' + (p.id === state.preset ? " on" : "") + '" data-preset="' + p.id + '" aria-pressed="' + (p.id === state.preset) + '" title="' + p.title + '">' + p.label + "</button>").join("");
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
  // the calls of the one before. Resolves when every chart and the summary cards have drawn or failed.
  let drawCtl = null;
  async function draw() {
    const S = window.HUFT_STATE;
    const f = window.HUFT_FILTERS();
    renderControls();
    nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0);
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
    // Home's card numbers for these dates, and for the same number of days just before when the
    // data reaches back that far (for the change badges). Asked before the drawing code loads.
    const days = dayCount(state.from, state.to), prevFrom = minus(state.from, days), prevTo = minus(state.from, 1);
    const cardBody = Object.assign(window.HUFT_REQUEST(f), { from: state.from, to: state.to });
    const canCompare = S.salesDates.length > 0 && S.salesDates[0] <= prevFrom;
    const cards = nothing ? null : Promise.all([API.post("/home/cards/sales", cardBody, ctl.signal),
      canCompare ? API.post("/home/cards/sales", Object.assign({}, cardBody, { from: prevFrom, to: prevTo }), ctl.signal) : Promise.resolve(null)]);
    summary = Object.assign({}, summary, { status: "loading", days: days });
    // Started early, so a newer draw can cancel them before anything waits on them: mark them handled.
    if (cards) cards.catch(() => {});
    if (!nothing) ask("sales/net_sales").catch(() => {});
    try { await loadView(); } catch (err) {
      vendor = null;
      document.getElementById("trend-loading").hidden = false;
      document.getElementById("trend-loading").textContent = "Couldn't load the charts. Reload the page to try again.";
      return [];
    }
    if (ctl.signal.aborted) return [];
    const jobs = [];
    if (cards) {
      jobs.push(cards.then(([now, prev]) => {
        if (ctl.signal.aborted) return;
        summary = { status: "ok", now: now, prev: prev, days: days };
        paint(SUMMARY);
      }, (err) => {
        if (ctl.signal.aborted || err.name === "AbortError") return;
        summary = Object.assign({}, summary, { status: "error" });
        paint(SUMMARY);
      }));
    }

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
      if (gate || none) { if (g.summary) paint(g); return; }
      const empty = isSupply ? "No POs in the picked dates. Try All dates." : "No sales in the picked dates.";
      // While the new numbers load, the old picture stays, faded (no jump, no flash).
      g.charts.forEach((c) => { views[c.id] = Object.assign(viewOf(c, ctx), { status: "loading", stale: !!views[c.id] && !!views[c.id].series }); });
      paint(g);
      g.charts.forEach((c) => {
        const run = (p) => p.then((r) => {
          if (ctl.signal.aborted) return;
          drawChart(c, ctx, r, empty);
          paint(g);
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
    const p = presets().find((x) => x.id === state.preset);
    state.from = p.from;
    state.to = p.to;
    ready = true;
    document.getElementById("trend-loading").hidden = true;
    refresh();
    // Home has drawn: fetch the chart code while the browser is idle, so opening Trends doesn't wait for it.
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1500));
    idle(() => loadView().catch(() => { vendor = null; }), { timeout: 4000 });
  }
  document.addEventListener("huft:data", init);
  // draws: how many draws have finished (test pages wait on it). lastBody: the body of the last chart calls.
  // pick(key): what clicking a summary card does.
  const api = { refresh: refresh, state: state, views: views, draws: 0, lastBody: null, pick: pick,
    summary: () => summary };
  window.HUFT_TRENDS = api;
  if (window.HUFT_STATE) init();   // single-file copy: the data was already there
})();
