// Trends bench: each part of the Trends page alone, drawn from fixed made-up sample numbers (never
// HUFT data), in a box whose width follows the slider or the box's own resize corner.
"use strict";
(function () {
  const V = window.HUFTTrendView, C = window.HUFTTrendCalc, F = V.FMT, AX = V.AXIS;
  const list = document.getElementById("bench-list");
  const pick = { days: 14, state: "ok", open: "net", supply: "both", heat: "weighted_osa_pct" };

  // ---------- fixed sample numbers: smooth waves, the same every time ----------
  const wave = (n, base, amp, phase, drift) => Array.from({ length: n }, (_, i) =>
    base * (1 + amp * Math.sin(i * 0.9 + phase) + amp * 0.5 * Math.sin(i * 2.3 + phase * 2) + (drift || 0) * i / Math.max(1, n - 1)));
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  const pctChange = (a, b) => (b ? (100 * (a - b)) / b : null);
  function periods(n) {
    const end = "2026-12-17";
    return Array.from({ length: n }, (_, i) => {
      const key = C.addDays(end, i - n + 1);
      return { key: key, label: C.dayLabel(key), part: false, prevLabel: C.dayLabel(C.addDays(key, -n)) };
    });
  }
  function badge(a, b, neutral) {
    const d = pctChange(a, b);
    if (d == null) return null;
    if (Math.abs(d) < 0.05) return { text: "No change", tone: "flat", diff: d };
    return { text: (d > 0 ? "▲ " : "▼ ") + F.one(Math.abs(d)) + "%", tone: neutral ? "flat" : d > 0 ? "good" : "bad", diff: d };
  }
  function sample(n) {
    const net = wave(n, 310000, 0.05, 0.3, 0.06), netPrev = wave(n, 305000, 0.05, 1.4);
    const units = wave(n, 4700, 0.03, 0.8), unitsPrev = wave(n, 4650, 0.03, 2.1);
    const cities = wave(n, 38, 0.02, 0.1).map(Math.round), citiesPrev = wave(n, 37, 0.02, 1).map(Math.round);
    const gmv = net.map((v, i) => v / (1 - (0.17 + 0.01 * Math.sin(i)))), gmvPrev = netPrev.map((v, i) => v / (1 - (0.172 + 0.01 * Math.cos(i))));
    const disc = net.map((v, i) => 100 * (1 - v / gmv[i])), discPrev = netPrev.map((v, i) => 100 * (1 - v / gmvPrev[i]));
    const osa = wave(n, 82, 0.03, 0.5), osaPrev = wave(n, 81, 0.03, 1.5);
    return { n, net, netPrev, units, unitsPrev, cities, citiesPrev, gmv, gmvPrev, disc, discPrev, osa, osaPrev };
  }
  const st = () => (pick.state === "stale" ? { status: "loading", stale: true } : pick.state === "empty" ? { status: "empty", emptyText: "No sales in the picked dates." }
    : pick.state === "error" ? { status: "error", error: null, onRetry: () => draw() } : { status: pick.state });

  // ---------- one builder per part ----------
  const parts = [
    { id: "headlines", title: "Headline cards", mount: (el, s) => V.headlines(el, { status: pick.state === "ok" || pick.state === "stale" ? "ok" : pick.state, items: [
      { tone: "good", icon: "crown", title: "Net sales rose " + F.one(pctChange(sum(s.net), sum(s.netPrev))) + "%", text: "Against the previous " + s.n + " days." },
      { tone: "info", icon: "percent", title: "Discount held steady", text: "Within half a point of the previous " + s.n + " days." },
      { tone: "bad", icon: "shelf", title: "Stock slipped on one platform", text: "Weighted OSA fell 1.2 points on the second platform." }] }) },
    { id: "kpis", title: "KPI tiles", cls: "tr-kpis", mount: (el, s) => V.kpis(el, { compareText: "vs previous " + s.n + " days", onJump: () => {}, items: [
      tile("gmv_mrp", "GMV at MRP", "INR, at MRP", F.money, sum(s.gmv), sum(s.gmvPrev), s.gmv, s.gmvPrev),
      tile("units_sold", "Units sold", "units", F.whole, sum(s.units), sum(s.unitsPrev), s.units, s.unitsPrev),
      Object.assign(tile("discount_pct", "Discount", "of GMV at MRP, from totals", F.pct, 100 * (1 - sum(s.net) / sum(s.gmv)), 100 * (1 - sum(s.netPrev) / sum(s.gmvPrev)), s.disc, s.discPrev),
        { badge: { text: "▲ 0.2 pts", tone: "flat", diff: 0.2 } }),
      Object.assign(tile("weighted_osa_pct", "Weighted OSA", "% of shelf time in stock, weighted by units", F.pct, 82.1, 81.4, s.osa, s.osaPrev),
        { badge: { text: "▲ 0.7 pts", tone: "good", diff: 0.7 } })] }) },
    { id: "tree", title: "Net sales tree, with one box's chart open", mount: (el, s) => V.tree(el, treeProps(s)) },
    { id: "mix", title: "Platform mix", mount: (el, s) => V.mix(el, { periods: periods(s.n), names: ["Blinkit", "Zepto", "Instamart"], solo: false, st: st(), grain: "day", grainCol: "Day",
      shares: { Blinkit: wave(s.n, 38, 0.06, 0.2), Zepto: wave(s.n, 34, 0.06, 1.2), Instamart: wave(s.n, 28, 0.06, 2.2) } }) },
    { id: "discount", title: "Discount", mount: (el, s) => V.discount(el, { periods: periods(s.n), combined: s.disc, combinedName: "All picked platforms", st: st(), grain: "day", grainCol: "Day",
      platforms: [{ name: "Blinkit", values: wave(s.n, 16, 0.05, 0.4) }, { name: "Zepto", values: wave(s.n, 19, 0.06, 1.1) }, { name: "Instamart", values: wave(s.n, 17, 0.08, 2.4) }] }) },
    { id: "supply", title: "Supply", mount: (el, s) => {
      const ordered = wave(s.n, 3600, 0.08, 0.7).map(Math.round), received = ordered.map((v, i) => Math.round(v * (0.78 + 0.07 * Math.sin(i * 1.7))));
      V.supply(el, { periods: periods(s.n), choices: [{ id: "both", label: "Both" }, { id: "Zepto", label: "Zepto" }, { id: "Instamart", label: "Instamart" }],
        pick: pick.supply, onPick: (id) => { pick.supply = id; draw(); }, ordered: ordered, received: received, lost: ordered.map((v, i) => v - received[i]),
        fill: ordered.map((v, i) => (100 * received[i]) / v), lowFill: 85, st: st(), grain: "day",
        sub: "Units, by PO date, " + (pick.supply === "both" ? "Zepto and Instamart" : pick.supply), foot: "Blinkit supply flow is coming in the next update." });
    } },
    { id: "heat", title: "Availability heatmap", mount: (el, s) => V.heat(el, { periods: periods(s.n), metric: pick.heat, metricName: "Weighted OSA",
      sub: "Weighted OSA, % of shelf time in stock, weighted by units sold", st: st(), grain: "day", grainCol: "Day", darker: "Darker is better stocked",
      metrics: [{ id: "weighted_osa_pct", label: "OSA" }, { id: "out_of_stock_pct", label: "OOS" }, { id: "ds_listing_pct", label: "Listing" }],
      onMetric: (id) => { pick.heat = id; draw(); }, low: { below: 80, label: "Below 80%, Home's low stock line" },
      rows: [{ name: "Blinkit", values: wave(s.n, 83, 0.04, 0.3) }, { name: "Zepto", values: wave(s.n, 80, 0.04, 1.3) }, { name: "Instamart", values: wave(s.n, 86, 0.03, 2.3).map((v, i) => (i === 3 ? null : v)) }] }) },
    { id: "movers", title: "Cities that moved", mount: (el, s) => {
      const city = (name, now, prev) => ({ city: name, now: now, prev: prev, change: now - prev, pct: pctChange(now, prev) });
      V.movers(el, { st: st(), prevName: "Previous " + s.n + " days", onCity: () => {}, foot: "Cities under ₹2 L net sales in both periods are left out. Click a city to set the City filter.",
        risers: [city("North A", 1450000, 1120000), city("West B", 980000, 820000), city("South C", 2310000, 2190000), city("East D", 640000, 560000)],
        fallers: [city("North E", 870000, 1160000), city("West F", 1520000, 1700000), city("South G", 410000, 470000)] });
    } },
  ];
  function tile(key, label, unit, fmt, a, b, cur, prev) {
    return { key: key, label: label, unit: unit, stale: pick.state === "stale", value: fmt(a), badge: badge(a, b), note: "", prevText: fmt(b), spark: { cur: cur, prev: prev } };
  }
  function treeProps(s) {
    const tn = sum(s.net), tp = sum(s.netPrev), cn = sum(s.cities) / s.n, cp = sum(s.citiesPrev) / s.n, un = sum(s.units), up = sum(s.unitsPrev);
    const top = (net, cities, units) => ({ net_sales: net, cities_where_sold: cities, aov: net / cities, asp: net / units, atq: units / cities });
    const n = top(tn, cn, un), p = top(tp, cp, up);
    const B = { net: ["Net sales", "INR, after platform discount", false, "net_sales", F.money], orders: ["Orders", "selling cities, the stand-in for orders", true, "cities_where_sold", F.whole],
      aov: ["AOV", "INR per order", true, "aov", F.money], asp: ["ASP", "INR per unit", false, "asp", F.money], atq: ["ATQ", "units per order", true, "atq", F.one] };
    const series = { net: [s.net, s.netPrev], orders: [s.cities, s.citiesPrev], aov: [s.net.map((v, i) => v / s.cities[i]), s.netPrev.map((v, i) => v / s.citiesPrev[i])],
      asp: [s.net.map((v, i) => v / s.units[i]), s.netPrev.map((v, i) => v / s.unitsPrev[i])], atq: [s.units.map((v, i) => v / s.cities[i]), s.unitsPrev.map((v, i) => v / s.citiesPrev[i])] };
    const boxes = {};
    Object.keys(B).forEach((k) => {
      const b = B[k];
      boxes[k] = { key: k, label: b[0], unit: b[1], estimate: b[2], value: b[4](n[b[3]]), badge: badge(n[b[3]], p[b[3]]), compareText: "vs previous " + s.n + " days",
        grainWord: "day", note: "", spark: { cur: series[k][0], prev: series[k][1] } };
    });
    const o = pick.open, b = o && B[o];
    const avg = s.net.map((_, i) => { const w = s.net.slice(Math.max(0, i - 6), i + 1); return w.length < 7 ? null : sum(w) / 7; });
    return {
      boxes: boxes, path: C.treePath(n, p), open: o, st: st(), onOpen: (k) => { pick.open = k; draw(); },
      sub: "Net sales = Orders × AOV, and AOV = ASP × ATQ. Click any box to see it day by day.", note: "The orange path shows where most of the rise came from.",
      chart: !o ? null : { key: o, title: o === "net" ? "How did net sales move day by day?" : b[0] + " each day", colName: b[0], sub: b[1], unit: o === "net" || o === "aov" || o === "asp" ? "₹" : b[1],
        estimate: b[2], periods: periods(s.n), values: series[o][0], prevValues: series[o][1], fmt: b[4], axisFmt: AX[o === "atq" ? "one" : o === "orders" ? "whole" : "money"],
        grain: "day", st: st(), compare: true, prevName: "Previous " + s.n + " days", summary: b[4](p[b[3]]) + " in the previous " + s.n + " days.",
        note: o === "net" ? "High and low mark the best and worst day." : null, avgValues: o === "net" ? avg : null },
    };
  }

  // ---------- page ----------
  const boxes = {};
  parts.forEach((pt) => {
    const item = document.createElement("section");
    item.className = "bench-item";
    item.setAttribute("data-el", "bench-" + pt.id);
    const h = document.createElement("h2");
    h.textContent = pt.title;
    const box = document.createElement("div");
    box.className = "bench-box";
    const sec = document.createElement("div");
    sec.className = "tr-section";
    const mountEl = document.createElement("div");
    if (pt.cls) mountEl.className = pt.cls;
    sec.appendChild(mountEl);
    box.appendChild(sec);
    item.appendChild(h);
    item.appendChild(box);
    list.appendChild(item);
    boxes[pt.id] = { box: box, el: mountEl, part: pt };
  });
  function draw() {
    const s = sample(pick.days);
    Object.keys(boxes).forEach((k) => {
      try { boxes[k].part.mount(boxes[k].el, s); } catch (err) { console.error("bench " + k, err); }
    });
  }
  const width = document.getElementById("bench-width"), out = document.getElementById("bench-width-out");
  function setWidth() {
    out.textContent = width.value + " px";
    Object.keys(boxes).forEach((k) => { boxes[k].box.style.width = width.value + "px"; });
  }
  width.addEventListener("input", setWidth);
  document.getElementById("bench-days").addEventListener("change", (e) => { pick.days = +e.target.value; draw(); });
  document.getElementById("bench-state").addEventListener("change", (e) => { pick.state = e.target.value; draw(); });
  setWidth();
  draw();
  window.HUFT_BENCH = { draw: draw, pick: pick };
})();
