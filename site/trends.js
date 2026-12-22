// Trends page: what moved over the picked days, and why.
// The platform, location and product filters are Home's own filter card, moved onto this page
// while it is open. The dates are Trends' own (7D, 14D, 30D or Custom) and never change Home's.
// Page order: headlines, four KPI tiles, the net sales tree (a box opens its chart), platform mix
// and discount, supply, availability by platform, cities that moved.
// Every number comes from the API, worked out by the same formulas as Home:
//   /home/cards/sales            the tiles, the tree boxes and the headlines (Home's numbers)
//   /trends/sales/<metric>       one value per period, as Home shows with that period as its dates
//   /trends/availability/<m>     the heatmap
//   /trends/supply/<metric>      ordered, received, lost, fill rate
//   /home/city-table             cities that moved
// Each is asked for the picked dates and, when Compare is on, for the same number of days before.
// A section that fails shows Retry; the others still draw.
// Drawing: trends-view.js (React + Recharts from site/vendor/) and trends-calc.js, loaded the first
// time Trends opens or once Home is idle, so Home never waits for them.
(function () {
  "use strict";
  const T = window.HUFTTrends, UI = window.HUFT_UI, API = window.HUFTApi;
  const VERSION = "2026-12-19a";
  const VENDOR = ["vendor/react-18.3.1.min.js", "vendor/react-dom-18.3.1.min.js", "vendor/prop-types-15.8.1.min.js",
    "vendor/recharts-2.15.4.min.js", "vendor/htm-3.1.1.min.js", "trends-calc.js?v=" + VERSION, "trends-view.js?v=" + VERSION];
  const { money, whole, one, pct } = UI.FMT;
  // Home's insight rules (site/insights.js RULES and api/insights.py), kept the same by a test.
  const RULES = { lowOsaPct: 80, lowListingPct: 50, lowFillRatePct: 85 };
  const MOVER_MIN_NET_SALES = 200000;   // ₹2 L: cities under this in both periods are left out
  const MOVERS_EACH = 8;
  const AVG_DAYS = 7;
  const SALES_NOW = ["net_sales", "cities_where_sold", "aov", "asp", "atq", "units_sold", "gmv_mrp", "discount_pct", "platform_mix"];
  const SALES_PREV = ["net_sales", "cities_where_sold", "aov", "asp", "atq", "units_sold", "gmv_mrp", "discount_pct"];
  const AVAIL = ["weighted_osa_pct", "out_of_stock_pct", "ds_listing_pct"];
  const TILE_SALES = ["gmv_mrp", "units_sold", "discount_pct"];
  const SUPPLY = ["units_ordered", "units_received", "grn_fill_rate_pct", "units_lost"];

  const page = document.getElementById("page-trends");
  const slot = document.getElementById("trend-filter-slot");
  const card = document.querySelector(".filter-card");
  const home = { parent: card.parentNode, next: card.nextSibling };
  const $ = (id) => document.getElementById(id);
  const EL = {
    headlines: $("tr-headlines"), kpis: $("tr-kpis"), tree: $("tr-tree"), mix: $("tr-mix-slot"), discount: $("tr-discount-slot"),
    supply: $("tr-supply-slot"), avail: $("tr-avail-slot"), movers: $("tr-movers-slot"),
  };

  // open: the tree box whose chart shows under the tree (net by default), or null.
  const state = { preset: "14d", grain: "day", from: null, to: null, compare: true, open: "net", kpiOpen: null, supplyPick: "both", availMetric: "weighted_osa_pct" };
  // One entry per answer: { status: "loading" | "ok" | "error", value, error, retry }. While a new
  // answer loads, the old value stays (the section fades instead of flashing).
  const res = {};
  let ready = false, dirty = true, nothing = false, ctx = null;

  const C = () => window.HUFTTrendCalc;
  const V = () => window.HUFTTrendView;
  const clean = (list) => (list || []).map((v) => (v != null && isFinite(v) ? v : null));
  const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");

  // ---------- the drawing code, once: scripts added in order (async=false keeps that order) ----------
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

  // ---------- controls ----------
  const PRESETS = [{ id: "7d", label: "7D", title: "Last 7 days" }, { id: "14d", label: "14D", title: "Last 14 days" },
    { id: "30d", label: "30D", title: "Last 30 days" }, { id: "90d", label: "90D", title: "Last 90 days" },
    { id: "all", label: "All", title: "Every date in the data" }, { id: "custom", label: "Custom", title: "Pick your own dates" }];
  function setPressed(sel, on) {
    document.querySelectorAll(sel).forEach((b) => {
      const yes = on(b);
      b.classList.toggle("on", yes);
      b.setAttribute("aria-pressed", String(yes));
    });
  }
  function renderControls() {
    const S = window.HUFT_STATE, c = C();
    $("tr-presets").innerHTML = PRESETS.map((p) => '<button type="button" class="chip" data-el="tr-preset-' + p.id + '" data-preset="' + p.id + '" title="' + p.title + '">' + p.label + "</button>").join("");
    setPressed("#tr-presets [data-preset]", (b) => b.dataset.preset === state.preset);
    setPressed("#tr-grain [data-grain]", (b) => b.dataset.grain === state.grain);
    setPressed("#tr-compare [data-compare]", (b) => (b.dataset.compare === "on") === state.compare);
    const days = c.dayCount(state.from, state.to);
    $("tr-compare-on").textContent = "Previous " + plural(days, "day");
    const custom = $("tr-custom");
    custom.hidden = state.preset !== "custom";
    const sd = S.salesDates;
    ["tr-from", "tr-to"].forEach((id) => { $(id).min = sd[0]; $(id).max = sd[sd.length - 1]; });
    $("tr-from").value = state.from;
    $("tr-to").value = state.to;
    const prev = c.previousRange(state.from, state.to);
    const canCompare = c.hasPrevious(sd, prev.from);
    const ends = c.rangeText(sd[0], sd[sd.length - 1]);
    if (state.outside) { $("tr-range").textContent = "No data in the picked dates. The data covers " + ends + "."; return; }
    $("tr-range").textContent = (state.clamped ? "Data covers " + ends + ", so the range is " : "") + c.rangeText(state.from, state.to) + (state.compare
      ? canCompare ? ", against " + c.rangeText(prev.from, prev.to, state.to.slice(0, 4)) : ". The data doesn't reach back far enough to compare."
      : "");
  }
  $("tr-presets").addEventListener("click", (e) => {
    const b = e.target.closest("[data-preset]");
    if (!b) return;
    state.preset = b.dataset.preset;
    state.outside = state.clamped = false;
    if (state.preset !== "custom") Object.assign(state, C().presetRange(state.preset, window.HUFT_STATE.salesDates));
    refresh();
    if (state.preset === "custom") $("tr-from").focus();
  });
  function setCustom() {
    let a = $("tr-from").value, b = $("tr-to").value;
    if (!a || !b) return;
    if (a > b) { const t = a; a = b; b = t; }
    // Keep the range inside the data, so a few days are never compared with many.
    const k = C().clampToData(a, b, window.HUFT_STATE.salesDates);
    Object.assign(state, { preset: "custom", from: k.from, to: k.to, outside: k.none, clamped: k.clamped });
    refresh();
  }
  $("tr-from").addEventListener("change", setCustom);
  $("tr-to").addEventListener("change", setCustom);
  $("tr-grain").addEventListener("click", (e) => {
    const b = e.target.closest("[data-grain]");
    if (!b) return;
    state.grain = b.dataset.grain;
    refresh();
  });
  $("tr-compare").addEventListener("click", (e) => {
    const b = e.target.closest("[data-compare]");
    if (!b) return;
    state.compare = b.dataset.compare === "on";
    refresh();
  });

  // ---------- asking the API ----------
  let drawCtl = null;
  // Answers for a new draw land in `store` (the draw's own), never straight on screen: the page swaps
  // them in all at once when the draw is done, so a chart never mixes old periods with new values
  // (bug 3 in docs/trends-review.md). A Retry asks one answer again and shows it as soon as it lands.
  function want(key, path, body, signal, store) {
    const run = (into) => {
      if (into === res) { res[key] = { status: "loading", value: null, stale: false }; paint(); }
      return API.post(path, body, signal).then((v) => {
        if (signal.aborted) return;
        into[key] = { status: "ok", value: v };
        if (into === res) paint();
      }, (err) => {
        if (signal.aborted || err.name === "AbortError") return;
        into[key] = { status: "error", value: null, error: err && err.status === 422 ? err.message : null, retry: () => run(res) };
        if (into === res) paint();
      });
    };
    return run(store);
  }
  const val = (key) => (res[key] && res[key].value) || null;
  // A section's state from the answers it needs.
  function stOf(keys, emptyText, isEmpty) {
    const list = keys.map((k) => res[k] || { status: "loading" });
    const failed = list.filter((r) => r.status === "error");
    if (failed.length) return { status: "error", error: failed[0].error, onRetry: () => failed.forEach((r) => r.retry && r.retry()) };
    const loading = list.some((r) => r.status === "loading");
    const have = list.every((r) => r.value);
    if (loading) return { status: "loading", stale: have };
    if (isEmpty && isEmpty()) return { status: "empty", emptyText: emptyText };
    return { status: "ok" };
  }

  async function draw() {
    try { await loadView(); } catch (err) {
      vendor = null;
      $("trend-loading").hidden = false;
      $("trend-loading").textContent = "Couldn't load the charts. Reload the page to try again.";
      return;
    }
    const S = window.HUFT_STATE, c = C();
    if (!state.from) Object.assign(state, c.presetRange(state.preset, S.salesDates));
    const f = window.HUFT_FILTERS();
    renderControls();
    nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0) || !!state.outside;
    $("trend-empty").hidden = !nothing;
    $("trend-empty").textContent = state.outside ? "No data in the picked dates. Pick dates inside the range shown above, or go back to 14D."
      : "Pick at least one platform, one location and one product to see numbers.";
    document.querySelectorAll("#page-trends .tr-section").forEach((el) => { el.hidden = nothing; });
    if (drawCtl) drawCtl.abort();
    if (nothing) return;
    const ctl = drawCtl = new AbortController(), sig = ctl.signal;

    const days = c.dayCount(state.from, state.to);
    const prev = c.previousRange(state.from, state.to);
    const compare = state.compare && c.hasPrevious(S.salesDates, prev.from);
    const inside = (list, a, b) => list.filter((d) => d >= a && d <= b);
    const gated = (dates) => state.grain === "month" && T.monthsCovered(inside(dates, state.from, state.to)) < T.MIN_MONTHS;
    const supplyPicked = f.platforms.filter((p) => S.supplyPlatforms.indexOf(p) >= 0);
    const nextCtx = { f: f, days: days, prev: prev, compare: compare, offOn: state.compare, picked: f.platforms, supplyPicked: supplyPicked,
      salesGate: gated(S.salesDates), supplyGate: gated(S.supplyDates), grain: state.grain };

    const base = window.HUFT_REQUEST(f);
    const now = Object.assign({}, base, { from: state.from, to: state.to });
    const before = Object.assign({}, base, { from: prev.from, to: prev.to });
    const nowG = Object.assign({}, now, { grain: state.grain }), beforeG = Object.assign({}, before, { grain: state.grain });
    api.lastBody = nowG;
    const jobs = [], next = {};
    const ask = (key, path, body) => jobs.push(want(key, path, body, sig, next));
    // What shows stays as it is, faded, until every answer for this draw is in.
    Object.keys(res).forEach((k) => { res[k] = { status: "loading", value: res[k].value, stale: !!res[k].value }; });
    if (!ctx) ctx = nextCtx;
    ask("cards", "/home/cards/sales", now);
    if (compare) ask("cards:prev", "/home/cards/sales", before);
    SALES_NOW.forEach((m) => ask("now:" + m, "/trends/sales/" + m, nowG));
    if (compare) SALES_PREV.forEach((m) => ask("prev:" + m, "/trends/sales/" + m, beforeG));
    // The 7-day average needs the 6 days before the range. With Compare on they come with the previous period.
    if (state.grain === "day" && !compare) ask("lead", "/trends/sales/net_sales", Object.assign({}, base, { from: c.addDays(state.from, -(AVG_DAYS - 1)), to: c.addDays(state.from, -1), grain: "day" }));
    AVAIL.forEach((m) => ask("avail:" + m, "/trends/availability/" + m, nowG));
    if (compare) ask("prev:avail:weighted_osa_pct", "/trends/availability/weighted_osa_pct", beforeG);
    // The tile lines are always daily. On weekly or monthly they need their own daily answers.
    if (state.grain !== "day") {
      const nowD = Object.assign({}, now, { grain: "day" }), beforeD = Object.assign({}, before, { grain: "day" });
      TILE_SALES.forEach((m) => { ask("day:" + m, "/trends/sales/" + m, nowD); if (compare) ask("dayprev:" + m, "/trends/sales/" + m, beforeD); });
      ask("day:avail:weighted_osa_pct", "/trends/availability/weighted_osa_pct", nowD);
      if (compare) ask("dayprev:avail:weighted_osa_pct", "/trends/availability/weighted_osa_pct", beforeD);
    }
    if (supplyPicked.length) SUPPLY.forEach((m) => ask("supply:" + m, "/trends/supply/" + m, nowG));
    ask("city:now", "/home/city-table", now);
    if (compare) ask("city:prev", "/home/city-table", before);
    paint();
    await Promise.allSettled(jobs);
    if (sig.aborted) return;
    Object.keys(res).forEach((k) => { delete res[k]; });
    Object.assign(res, next);
    ctx = nextCtx;
    if (state.supplyPick !== "both" && ctx.supplyPicked.indexOf(state.supplyPick) < 0) state.supplyPick = "both";
    paint();
  }

  // ---------- building what each section shows ----------
  const GRAIN_WORD = { day: "day", week: "week", month: "month" };
  const BY = { day: "day by day", week: "week by week", month: "month by month" };
  const COL = { day: "Day", week: "Week", month: "Month" };
  // Current periods, with the matching previous period's label for the tooltip.
  function periodsOf(r, pr) {
    if (!r) return [];
    const c = C();
    const prevPs = (pr && pr.periods) || [];
    const byKey = new Map(prevPs.map((p) => [p.key, p.label]));
    return r.periods.map((p, i) => ({ key: p.key, label: c.partLabel(p, ctx.grain), part: p.part,
      prevLabel: !ctx.compare ? null : ctx.grain === "day" ? byKey.get(c.addDays(p.key, -ctx.days)) || null : (prevPs[i] && c.partLabel(prevPs[i], ctx.grain)) || null }));
  }
  // perDay: the metric adds up over days, so a part period is compared per day (see alignPrevious).
  function prevValues(r, pr, values, perDay) {
    if (!r || !pr) return null;
    return C().alignPrevious(r.periods, pr.periods, values, ctx.grain, ctx.days, perDay);
  }
  const PER_DAY = { net_sales: true, gmv_mrp: true, units_sold: true };
  const scaledNote = (r, pr, key) => (PER_DAY[key] && r && pr && C().scaledAny(r.periods, pr.periods, ctx.grain)
    ? "The dashed line is scaled for part " + GRAIN_WORD[ctx.grain] + "s: each one is compared per day, so a short " + GRAIN_WORD[ctx.grain] + " is fair against a full one." : null);
  const prevName = () => "Previous " + plural(ctx.days, "day");
  const compareText = () => "vs previous " + plural(ctx.days, "day");
  // Only when the picked dates hold no data for a chart at all (Monthly works for any range).
  const gateText = (dates) => "No data in the picked dates for this chart." + (dates.length ? " The data covers " + C().rangeText(dates[0], dates[dates.length - 1]) + "." : "");

  function headlineProps() {
    const n = val("cards"), p = val("cards:prev");
    const r = res.cards;
    if (!n) {
      const st = stOf(["cards"]);
      return { items: null, status: st.status, error: st.error, onRetry: st.onRetry };
    }
    return { items: C().headlines({ now: n.top, prev: ctx.compare ? p && p.top : null, platformsNow: n.per_platform, platformsPrev: p ? p.per_platform : [],
      days: ctx.days, off: !ctx.offOn }), status: "ok" };
  }

  const TILES = [
    { key: "gmv_mrp", label: "GMV at MRP", fmt: "money", unit: "INR, at MRP" },
    { key: "units_sold", label: "Units sold", fmt: "whole", unit: "units" },
    { key: "discount_pct", label: "Discount", fmt: "pct", unit: "of GMV at MRP, from totals", neutral: true },
    { key: "weighted_osa_pct", label: "Weighted OSA", fmt: "pct", unit: "of shelf time in stock, weighted by units" },
  ];
  // Where each tile's numbers come from, for its spark and its full chart.
  const TILE_SRC = { gmv_mrp: "gmv_mrp", units_sold: "units_sold", discount_pct: "discount_pct", weighted_osa_pct: "avail:weighted_osa_pct" };
  const SPARK_FMT = { money: (v) => C().shortNum(v, true), whole: (v) => C().shortNum(v, false), pct: (v) => UI.FMT.pct(v) };
  // A tile's line: always daily, so it has a point for every day, with the previous period as a ghost.
  // A tree box's small line, at the picked grain.
  function sparkOf(nowKey, prevKey) {
    const r = val(nowKey), pr = val(prevKey);
    if (!r || r.gated) return null;
    return { cur: clean(r.all), prev: ctx.compare && pr ? prevValues(r, pr, clean(pr.all), PER_DAY[r.metric]) : null };
  }
  function tileSpark(t) {
    const src = TILE_SRC[t.key], daily = ctx.grain === "day", avail = src.indexOf("avail:") === 0;
    const use = daily ? val(avail ? src : "now:" + src) : val("day:" + src);
    const pr = val((daily ? "prev:" : "dayprev:") + src);
    if (!use || use.gated) return null;
    return { cur: clean(use.all), prev: ctx.compare && pr ? prevValues(use, pr, clean(pr.all)) : null,
      labels: use.periods.map((q) => C().dayLabel(q.key)), fmt: SPARK_FMT[t.fmt] };
  }
  function kpiProps() {
    const n = val("cards"), p = ctx.compare ? val("cards:prev") : null;
    const stale = res.cards && res.cards.status === "loading";
    const items = TILES.map((t) => {
      const a = n ? n.top[t.key] : null, b = p ? p.top[t.key] : null;
      return { key: t.key, label: t.label, unit: t.unit, stale: stale,
        value: n ? UI.FMT[t.fmt](a) : res.cards && res.cards.status === "error" ? "–" : "…",
        badge: n && p ? C().change(t, a, b) : null,
        // With nothing to compare, the note line above the tiles says so once.
        note: !n && res.cards && res.cards.status === "error" ? "Couldn't load. Retry in the headlines." : "",
        prevText: p ? UI.FMT[t.fmt](b) : null,
        spark: tileSpark(t) };
    });
    return { items: items, compareText: compareText(), open: state.kpiOpen, chart: state.kpiOpen ? tileChart(state.kpiOpen, n, p) : null,
      onOpen: (k) => { state.kpiOpen = k; paint(); } };
  }
  // A tile's full chart, opened under the tiles, built the same way as a tree box's chart.
  function tileChart(key, n, p) {
    const t = TILES.find((x) => x.key === key), src = TILE_SRC[key], word = GRAIN_WORD[ctx.grain];
    const nowKey = src.indexOf("avail:") === 0 ? src : "now:" + src, prevKey = "prev:" + src;
    const r = val(nowKey), pr = ctx.compare ? val(prevKey) : null;
    const need = [nowKey].concat(ctx.compare ? [prevKey] : []);
    let st = stOf(need, "No numbers in the picked dates. Try a longer range, or all cities and products.", () => !r.periods.length);
    if (ctx.salesGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.salesDates) };
    const pv = r && pr ? prevValues(r, pr, clean(pr.all), PER_DAY[key]) : null;
    const o = { key: key, title: t.label + " " + BY[ctx.grain], colName: t.label, sub: t.unit.charAt(0).toUpperCase() + t.unit.slice(1) + ", each " + word,
      unit: t.fmt === "money" ? "₹" : t.fmt === "pct" ? "%" : "units", estimate: false, periods: periodsOf(r, pr), values: r ? clean(r.all) : [], prevValues: pv,
      fmt: UI.FMT[t.fmt], axisFmt: V().AXIS[AXIS_OF[t.fmt]], grain: ctx.grain, st: st, compare: !!pv, prevName: prevName(),
      summary: p && n ? UI.FMT[t.fmt](p.top[key]) + " in the " + prevName().toLowerCase() + ", against " + UI.FMT[t.fmt](n.top[key]) + " now." : null,
      note: [scaledNote(r, pr, key), "High and low mark the best and worst " + word + "."].filter(Boolean).join(" ") };
    return o;
  }

  const BOXES = {
    net: { label: "Net sales", api: "net_sales", fmt: "money", unit: "INR, after platform discount" },
    orders: { label: "Orders", api: "cities_where_sold", fmt: "whole", unit: "selling cities, the stand-in for orders", estimate: true },
    aov: { label: "AOV", api: "aov", fmt: "money", unit: "INR per order", say: "per order", estimate: true },
    asp: { label: "ASP", api: "asp", fmt: "money", unit: "INR per unit" },
    atq: { label: "ATQ", api: "atq", fmt: "one", unit: "units per order", estimate: true },
  };
  const AXIS_OF = { money: "money", whole: "whole", one: "one", pct: "pct" };
  function treeProps() {
    const c = C(), n = val("cards"), p = ctx.compare ? val("cards:prev") : null;
    const word = GRAIN_WORD[ctx.grain];
    const boxes = {};
    Object.keys(BOXES).forEach((k) => {
      const d = BOXES[k], a = n ? n.top[d.api] : null, b = p ? p.top[d.api] : null;
      boxes[k] = { key: k, label: d.label, unit: d.unit, estimate: !!d.estimate, value: n ? UI.FMT[d.fmt](a) : "…",
        badge: n && p ? c.change(d, a, b) : null, compareText: compareText(), grainWord: word,
        note: !n ? "" : !ctx.offOn ? "Compare is off" : !p ? "No earlier data to compare" : "",
        spark: ctx.salesGate ? null : sparkOf("now:" + d.api, "prev:" + d.api) };
    });
    const path = n && p ? c.treePath(n.top, p.top) : [];
    const st = stOf(["cards"].concat(ctx.compare ? ["cards:prev"] : []), "No sales in the picked dates. Try a longer range, or all cities and products.", () => !n.top.units_sold);
    return {
      boxes: boxes, path: path, open: state.open, st: st,
      onOpen: (k) => { state.open = k; paint(); },
      sub: "Net sales = Orders × AOV, and AOV = ASP × ATQ. Click any box to see it " + BY[ctx.grain] + ".",
      note: n && p ? c.treeNote(path.length, n.top.net_sales / p.top.net_sales) : null,
      chart: state.open ? openChart(state.open, n, p) : null,
    };
  }
  function openChart(k, n, p) {
    const c = C(), d = BOXES[k], word = GRAIN_WORD[ctx.grain];
    const key = "now:" + d.api, r = val(key), pr = ctx.compare ? val("prev:" + d.api) : null;
    const fmt = UI.FMT[d.fmt], axisFmt = V().AXIS[AXIS_OF[d.fmt]];
    const need = [key].concat(ctx.compare ? ["prev:" + d.api] : []).concat(ctx.grain === "day" && k === "net" && !ctx.compare ? ["lead"] : []);
    let st = stOf(need, "No sales in the picked dates. Try a longer range, or all cities and products.", () => !r.periods.length);
    if (ctx.salesGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.salesDates) };
    const periods = periodsOf(r, pr);
    const values = r ? clean(r.all) : [];
    const pv = pr ? prevValues(r, pr, clean(pr.all), PER_DAY[d.api]) : null;
    const o = { key: k, title: k === "net" ? "How did net sales move " + BY[ctx.grain] + "?" : d.label + " each " + word, colName: d.label,
      sub: d.unit.charAt(0).toUpperCase() + d.unit.slice(1) + ", each " + word, unit: d.fmt === "money" ? "₹" : d.fmt === "one" ? d.unit : d.unit.split(",")[0],
      estimate: !!d.estimate, periods: periods, values: values, prevValues: pv, fmt: fmt, axisFmt: axisFmt, grain: ctx.grain, st: st,
      compare: !!pv, prevName: prevName(), summary: null, note: null };
    if (!r) return o;
    // Net sales Daily: a thick 7-day average over the thin daily values.
    if (k === "net" && ctx.grain === "day") {
      const byDay = new Map();
      const lead = ctx.compare ? pr : val("lead");
      if (lead) lead.periods.forEach((q, i) => byDay.set(q.key, lead.all[i]));
      r.periods.forEach((q, i) => byDay.set(q.key, r.all[i]));
      const avg = c.movingAverageByDate(r.periods.map((q) => q.key), byDay, AVG_DAYS);
      if (avg.some((v) => v != null)) o.avgValues = avg;
      o.note = "High and low mark the best and worst day.";
      o.sub = "INR, after platform discount. The thick line is the " + AVG_DAYS + "-day average";
    }
    // The opened chart's own reading: an average period, next to the previous period's.
    const sums = (x) => ({ net_sales: x && val(x + "net_sales") ? clean(val(x + "net_sales").all) : [],
      units_sold: x && val(x + "units_sold") ? clean(val(x + "units_sold").all) : [],
      cities_where_sold: x && val(x + "cities_where_sold") ? clean(val(x + "cities_where_sold").all) : [] });
    const avgNow = c.averagePeriod(k, sums("now:"));
    const avgPrev = ctx.compare ? c.averagePeriod(k, sums("prev:")) : null;
    const box = n ? n.top[d.api] : null;
    if (k === "orders" || k === "aov" || k === "atq") {
      o.summary = fmt(avgNow) + " " + (k === "orders" ? "selling cities" : d.say || d.unit) + " on an average " + word +
        (avgPrev != null ? ", against " + fmt(avgPrev) + " in the " + prevName().toLowerCase() : "") + ".";
      if (k === "orders") o.note = "The box counts each city once across all " + plural(r.periods.length, word) + ", so it is higher than the selling cities on an average " + word + ".";
      else if (box && avgNow) {
        const times = Math.round(box / avgNow);
        if (times >= 2) o.note = "The box is about " + times + " times a single " + word + ", because it counts each city once across the whole range. Read the shape here.";
      }
    } else if (p) {
      o.summary = fmt(p.top[d.api]) + (k === "asp" ? " per unit" : "") + " in the " + prevName().toLowerCase() + ".";
    }
    const scaled = scaledNote(r, pr, d.api);
    if (scaled) o.note = o.note ? scaled + " " + o.note : scaled;
    return o;
  }

  const PLAT_ORDER = ["Blinkit", "Zepto", "Instamart"];
  function mixProps() {
    const r = val("now:platform_mix");
    let st = stOf(["now:platform_mix"], "No sales in the picked dates. Try a longer range, or all cities and products.", () => !r.periods.length);
    if (ctx.salesGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.salesDates) };
    const names = ctx.picked.slice().sort((a, b) => PLAT_ORDER.indexOf(a) - PLAT_ORDER.indexOf(b));
    const solo = names.length === 1;
    const shares = {};
    if (r) names.forEach((n) => { shares[n] = solo ? clean(r.all) : clean(r.by_platform[n]); });
    return { periods: periodsOf(r, null), names: names, shares: shares, solo: solo, st: st, grain: ctx.grain, grainCol: COL[ctx.grain] };
  }
  function discountProps() {
    const r = val("now:discount_pct");
    let st = stOf(["now:discount_pct"], "No sales in the picked dates. Try a longer range, or all cities and products.", () => !r.periods.length);
    if (ctx.salesGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.salesDates) };
    const solo = ctx.picked.length === 1;
    return { periods: periodsOf(r, null), combined: r ? clean(r.all) : [], combinedName: solo ? ctx.picked[0] : "All picked platforms",
      platforms: r && !solo ? ctx.picked.map((p) => ({ name: p, values: clean(r.by_platform[p]) })) : [], st: st, grain: ctx.grain, grainCol: COL[ctx.grain] };
  }
  function supplyProps() {
    const keys = SUPPLY.map((m) => "supply:" + m);
    const sp = ctx.supplyPicked;
    const choices = sp.length > 1 ? [{ id: "both", label: "Both" }].concat(sp.map((p) => ({ id: p, label: p }))) : sp.map((p) => ({ id: p, label: p }));
    const pick = sp.length === 1 ? sp[0] : state.supplyPick;
    const series = (m) => { const r = val("supply:" + m); if (!r) return []; return clean(pick === "both" ? r.all : r.by_platform[pick]); };
    const r0 = val("supply:units_ordered");
    let st = !sp.length ? { status: "empty", emptyText: "Pick Zepto or Instamart to see supply." }
      : stOf(keys, "No POs in the picked dates. Try 30D or Custom.", () => !r0.periods.length);
    if (sp.length && ctx.supplyGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.supplyDates) };
    const who = pick === "both" ? sp.join(" and ") : pick;
    // The PO dumps keep only recent PO dates, so say which of the picked dates they cover.
    const po = window.HUFT_STATE.supplyDates.filter((d) => d >= state.from && d <= state.to);
    const poText = po.length && (po[0] > state.from || po[po.length - 1] < state.to) ? ". PO dates cover " + C().rangeText(po[0], po[po.length - 1]) + " only" : "";
    return { periods: periodsOf(r0, null), choices: choices, pick: pick, onPick: (id) => { state.supplyPick = id; paint(); },
      ordered: series("units_ordered"), received: series("units_received"), lost: series("units_lost"), fill: series("grn_fill_rate_pct"),
      lowFill: RULES.lowFillRatePct, st: st, grain: ctx.grain,
      sub: "Units, by PO date" + (who ? ", " + who : "") + poText,
      foot: ctx.picked.indexOf("Blinkit") >= 0 ? "Blinkit supply flow is coming in the next update." : null };
  }
  const AVAIL_DEF = {
    weighted_osa_pct: { label: "OSA", name: "Weighted OSA", sub: "Weighted OSA, % of shelf time in stock, weighted by units sold",
      low: { below: RULES.lowOsaPct, label: "Below " + RULES.lowOsaPct + "%, Home's low stock line" }, darker: "Darker is better stocked" },
    out_of_stock_pct: { label: "OOS", name: "Out-of-stock rate", sub: "Out-of-stock rate, 100% minus weighted OSA. Lower is better",
      low: { above: 100 - RULES.lowOsaPct, label: "Above " + (100 - RULES.lowOsaPct) + "%" }, darker: "Darker is more out of stock" },
    ds_listing_pct: { label: "Listing", name: "Dark store listing", sub: "Average share of dark stores listing HUFT, %",
      low: { below: RULES.lowListingPct, label: "Below " + RULES.lowListingPct + "%, Home's low listing line" }, darker: "Darker is listed in more stores" },
  };
  function availProps() {
    const m = state.availMetric, d = AVAIL_DEF[m], r = val("avail:" + m);
    let st = stOf(["avail:" + m], "No availability data in the picked dates. Try a longer range, or all cities and products.", () => !r.periods.length);
    if (ctx.salesGate) st = { status: "empty", emptyText: gateText(window.HUFT_STATE.salesDates) };
    const rows = r ? ctx.picked.slice().sort((a, b) => PLAT_ORDER.indexOf(a) - PLAT_ORDER.indexOf(b)).map((p) => ({ name: p, values: clean(r.by_platform[p]) })) : [];
    return { periods: periodsOf(r, null), rows: rows, metric: m, metricName: d.name, sub: d.sub + (r && r.estimate && m === "ds_listing_pct" ? ". Estimate: with single variants picked, listing covers only the cities where they sold" : ""),
      metrics: Object.keys(AVAIL_DEF).map((k) => ({ id: k, label: AVAIL_DEF[k].label })), onMetric: (id) => { state.availMetric = id; paint(); },
      low: d.low, darker: d.darker, st: st, grain: ctx.grain, grainCol: COL[ctx.grain] };
  }
  function moversProps() {
    const pn = prevName();
    let st;
    if (!ctx.offOn) st = { status: "empty", emptyText: "Turn Compare on to see which cities moved." };
    else if (!ctx.compare) st = { status: "empty", emptyText: "The data doesn't reach back far enough to compare cities." };
    else st = stOf(["city:now", "city:prev"], "No city sold in either period.", () => !val("city:now").rows.length && !val("city:prev").rows.length);
    const m = st.status === "ok" || (st.status === "loading" && st.stale)
      ? C().rankMovers(val("city:now").rows, val("city:prev").rows, { min: MOVER_MIN_NET_SALES, n: MOVERS_EACH }) : { risers: [], fallers: [] };
    return { risers: m.risers, fallers: m.fallers, st: st, prevName: pn, onCity: (city) => window.HUFT_SET_CITY && window.HUFT_SET_CITY(city),
      foot: "Cities under " + C().shortNum(MOVER_MIN_NET_SALES, true) + " net sales in both periods are left out. Click a city to set the City filter." };
  }

  // ---------- painting: at most once a frame ----------
  let frame = 0;
  function paint() {
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; paintNow(); });
  }
  function paintNow() {
    if (!V() || !ctx || nothing) return;
    const v = V();
    const run = (name, fn) => { try { fn(); } catch (err) { console.error("Trends " + name + " failed to draw", err); } };
    run("headlines", () => v.headlines(EL.headlines, headlineProps()));
    run("tiles", () => v.kpis(EL.kpis, kpiProps()));
    run("tree", () => v.tree(EL.tree, treeProps()));
    run("mix", () => v.mix(EL.mix, mixProps()));
    run("discount", () => v.discount(EL.discount, discountProps()));
    run("supply", () => v.supply(EL.supply, supplyProps()));
    run("availability", () => v.heat(EL.avail, availProps()));
    run("movers", () => v.movers(EL.movers, moversProps()));
    api.paints++;
  }

  // Draw only while the page shows: the charts draw at their real width.
  function refresh() {
    dirty = true;
    if (!ready || page.hidden) return;
    dirty = false;
    const t0 = performance.now();
    draw().then(() => {
      api.draws++;
      api.lastDrawMs = Math.round(performance.now() - t0);
    });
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

  // ---------- start: once Home has loaded the data ----------
  function init() {
    if (ready) return;
    ready = true;
    $("trend-loading").hidden = true;
    refresh();
    // Home has drawn: fetch the chart code while the browser is idle, so opening Trends doesn't wait for it.
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1500));
    idle(() => loadView().catch(() => { vendor = null; }), { timeout: 4000 });
  }
  document.addEventListener("huft:data", init);
  // draws: finished draws (test pages wait on it). paints: section repaints. lastBody: the last chart call body.
  const api = { refresh: refresh, state: state, res: res, draws: 0, paints: 0, lastDrawMs: null, lastBody: null, RULES: RULES,
    MOVER_MIN_NET_SALES: MOVER_MIN_NET_SALES, open: (k) => { state.open = k; paint(); } };
  window.HUFT_TRENDS = api;
  if (window.HUFT_STATE) init();
})();
