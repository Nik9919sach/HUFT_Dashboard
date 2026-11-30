// Page 1: filters, cards, comparison, charts, tables. All maths lives in metrics.js.
(function () {
  "use strict";
  const M = window.HUFTMetrics;
  const CITY_ROWS_SHOWN = 25;
  const PLATFORM_ORDER = ["Blinkit", "Zepto", "Instamart"];
  // Checked for colour blindness (dataviz validator, all pairs). Every use is also labelled.
  const PLATFORM_COLOR = { Blinkit: "#0f8a5f", Zepto: "#6b3fd4", Instamart: "#e5487f" };
  const REGION_ORDER = ["North", "South", "East", "West", "Other"];

  const state = {
    records: [], supply: [], supplyPlatforms: [],
    salesDates: [], supplyDates: [], dates: [],
    platforms: [], geo: {}, allCities: [], allStates: [], allRegions: [],
    picked: { platforms: new Set(), regions: new Set(), states: new Set(), cities: new Set(), from: null, to: null },
    showAllCities: false,
  };

  // ---------- formats (Indian grouping) ----------
  const inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec1 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const dash = "–";
  const money = (v) => (v == null ? dash : "₹" + inr0.format(Math.round(v)));
  const whole = (v) => (v == null ? dash : inr0.format(Math.round(v)));
  const one = (v) => (v == null ? dash : dec1.format(v));
  const pct = (v) => (v == null ? dash : dec1.format(v) + "%");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function niceDate(iso) {
    return new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  }

  // ---------- icons (24px stroke) ----------
  const ICON = {
    rupee: '<path d="M7 5h10M7 9h10M7 5c5 0 7 1.5 7 4s-2 4-7 4l7 6"/>',
    tag: '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.3"/>',
    box: '<path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M3 7l9 4 9-4M12 11v10"/>',
    percent: '<path d="M5 19L19 5"/><circle cx="7" cy="7" r="2.2"/><circle cx="17" cy="17" r="2.2"/>',
    receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    pie: '<path d="M12 3v9h9"/><path d="M20.5 15A9 9 0 1 1 9 3.5"/>',
    chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    shelf: '<path d="M3 4h18M3 12h18M3 20h18"/><path d="M6 4v4h4V4M13 12v4h5v-4"/>',
    store: '<path d="M4 10v10h16V10"/><path d="M3 4h18l-1 6H4z"/><path d="M10 20v-5h4v5"/>',
    file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    cart: '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l3 12h11l2-8H6"/>',
    truck: '<path d="M2 7h12v9H2zM14 10h4l3 3v3h-7"/><circle cx="6" cy="18" r="1.8"/><circle cx="17" cy="18" r="1.8"/>',
    check: '<path d="M4 4h16v16H4z"/><path d="M8 12l3 3 5-6"/>',
    gauge: '<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/>',
    alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  };
  const icon = (name) => '<span class="icon" aria-hidden="true"><svg viewBox="0 0 24 24">' + ICON[name] + "</svg></span>";

  // ---------- location helpers ----------
  const regionOf = (city) => (state.geo[city] ? state.geo[city][1] : "Other");
  const stateOf = (city) => (state.geo[city] ? state.geo[city][0] : "Other");

  function visibleStates() {
    const p = state.picked;
    return state.allStates.filter((s) => state.allCities.some((c) => stateOf(c) === s && p.regions.has(regionOf(c))));
  }
  function visibleCities() {
    const p = state.picked;
    return state.allCities.filter((c) => p.regions.has(regionOf(c)) && p.states.has(stateOf(c)));
  }
  function effectiveCities() {
    const p = state.picked;
    return state.allCities.filter((c) => p.regions.has(regionOf(c)) && p.states.has(stateOf(c)) && p.cities.has(c));
  }

  function currentFilters() {
    const eff = effectiveCities();
    const p = state.picked;
    return {
      platforms: PLATFORM_ORDER.filter((x) => p.platforms.has(x)),
      cities: eff.length === state.allCities.length ? null : eff,
      from: p.from,
      to: p.to,
    };
  }

  // ---------- filter controls ----------
  function fillDateSelects() {
    const from = document.getElementById("date-from");
    const to = document.getElementById("date-to");
    [from, to].forEach((sel) => {
      sel.innerHTML = "";
      state.dates.forEach((d) => {
        const tagged = state.salesDates.includes(d) ? " (sales)" : "";
        sel.add(new Option(niceDate(d) + tagged, d));
      });
    });
    from.value = state.picked.from;
    to.value = state.picked.to;
    from.addEventListener("change", () => {
      state.picked.from = from.value;
      if (state.picked.to < from.value) { state.picked.to = from.value; to.value = from.value; }
      render();
    });
    to.addEventListener("change", () => {
      state.picked.to = to.value;
      if (state.picked.from > to.value) { state.picked.from = to.value; from.value = to.value; }
      render();
    });
  }

  function renderPlatformChips() {
    const box = document.getElementById("platform-chips");
    const p = state.picked.platforms;
    const all = state.platforms.every((x) => p.has(x));
    box.innerHTML =
      '<button type="button" class="chip' + (all ? " on" : "") + '" data-v="__all" aria-pressed="' + all + '">All</button>' +
      state.platforms.map((x) =>
        '<button type="button" class="chip' + (p.has(x) ? " on" : "") + '" data-v="' + x + '" aria-pressed="' + p.has(x) + '">' +
        '<span class="dot" style="background:' + PLATFORM_COLOR[x] + '"></span>' + x + "</button>").join("");
  }

  function renderRegionChips() {
    const box = document.getElementById("region-chips");
    const p = state.picked.regions;
    const all = state.allRegions.every((x) => p.has(x));
    box.innerHTML =
      '<button type="button" class="chip' + (all ? " on" : "") + '" data-v="__all" aria-pressed="' + all + '">All</button>' +
      state.allRegions.map((x) =>
        '<button type="button" class="chip' + (p.has(x) ? " on" : "") + '" data-v="' + x + '" aria-pressed="' + p.has(x) + '">' + x + "</button>").join("");
  }

  function wireChips() {
    document.getElementById("platform-chips").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      const p = state.picked.platforms;
      const v = b.dataset.v;
      const hadBlinkit = p.has("Blinkit");
      if (v === "__all") state.platforms.forEach((x) => p.add(x));
      else if (p.has(v)) p.delete(v);
      else p.add(v);
      renderPlatformChips();
      render();
      if (!hadBlinkit && p.has("Blinkit")) openModal();
    });
    document.getElementById("region-chips").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      const p = state.picked;
      const v = b.dataset.v;
      const addRegion = (r) => {
        p.regions.add(r);
        state.allCities.filter((c) => regionOf(c) === r).forEach((c) => { p.states.add(stateOf(c)); p.cities.add(c); });
      };
      if (v === "__all") state.allRegions.forEach(addRegion);
      else if (p.regions.has(v)) p.regions.delete(v);
      else addRegion(v);
      renderRegionChips();
      stateMulti.refresh();
      cityMulti.refresh();
      render();
    });
  }

  // Searchable multi-select whose options depend on the levels above.
  function buildMulti(rootId, getOptions, pickedSet, noun, onToggle) {
    const root = document.getElementById(rootId);
    const box = root.querySelector(".multi-options");
    const label = root.querySelector(".multi-label");
    const search = root.querySelector(".multi-search");

    function refresh() {
      const options = getOptions();
      const q = search.value.trim().toLowerCase();
      box.innerHTML = options.length
        ? options.map((v) =>
            '<label class="multi-option"' + (q && !v.toLowerCase().includes(q) ? " hidden" : "") + ">" +
            '<input type="checkbox" value="' + esc(v) + '"' + (pickedSet.has(v) ? " checked" : "") + "> " + esc(v) + "</label>").join("")
        : '<p class="multi-none">Nothing in the picked regions</p>';
      const on = options.filter((v) => pickedSet.has(v)).length;
      if (on === options.length) label.textContent = "All " + noun;
      else if (on === 0) label.textContent = "None picked";
      else if (on <= 2) label.textContent = options.filter((v) => pickedSet.has(v)).join(", ");
      else label.textContent = on + " " + noun;
      root.classList.toggle("narrowed", on !== options.length);
    }

    box.addEventListener("change", (e) => {
      const cb = e.target;
      if (cb.checked) pickedSet.add(cb.value); else pickedSet.delete(cb.value);
      if (onToggle) onToggle(cb.value, cb.checked);
      refresh();
      render();
    });
    root.querySelectorAll(".multi-actions button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const on = btn.dataset.action === "all";
        Array.from(box.querySelectorAll(".multi-option")).filter((r) => !r.hidden).forEach((r) => {
          const v = r.querySelector("input").value;
          if (on) pickedSet.add(v); else pickedSet.delete(v);
          if (onToggle) onToggle(v, on);
        });
        refresh();
        render();
      });
    });
    search.addEventListener("input", () => {
      const q = search.value.trim().toLowerCase();
      box.querySelectorAll(".multi-option").forEach((r) => { r.hidden = q !== "" && !r.textContent.toLowerCase().includes(q); });
    });
    return { refresh, clearSearch: () => { search.value = ""; } };
  }

  let stateMulti, cityMulti;

  document.addEventListener("click", (e) => {
    document.querySelectorAll("details.multi[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; });
  });

  // ---------- tooltip ----------
  const tip = () => document.getElementById("tooltip");
  function attachTip(el, html) {
    const show = () => {
      const t = tip();
      t.innerHTML = html;
      t.hidden = false;
      const r = el.getBoundingClientRect();
      t.style.left = Math.max(8, Math.min(window.innerWidth - t.offsetWidth - 8, r.left + r.width * 0.4)) + "px";
      t.style.top = (r.top + window.scrollY - t.offsetHeight - 8) + "px";
    };
    const hide = () => { tip().hidden = true; };
    el.addEventListener("mouseenter", show);
    el.addEventListener("focus", show);
    el.addEventListener("mouseleave", hide);
    el.addEventListener("blur", hide);
  }
  const tipRows = (title, rows) => '<p class="tip-title">' + esc(title) + "</p>" +
    rows.map(([k, v]) => '<p class="tip-row"><span>' + k + "</span><span>" + v + "</span></p>").join("");

  // ---------- cards ----------
  const SALES_CARDS = [
    { key: "gmv_mrp", label: "GMV at MRP", fmt: money, icon: "tag", hint: "Value at full price", sum: true },
    { key: "net_sales", label: "Net sales", fmt: money, icon: "rupee", hint: "What customers paid", sum: true },
    { key: "units_sold", label: "Units sold", fmt: whole, icon: "box", hint: "All HUFT units", sum: true },
    { key: "discount_pct", label: "Discount", fmt: pct, icon: "percent", hint: "1 minus net sales over GMV" },
    { key: "aov", label: "AOV", fmt: money, icon: "receipt", hint: "Net sales per selling city", estimate: true },
    { key: "atq", label: "ATQ", fmt: one, icon: "layers", hint: "Units per selling city", estimate: true },
    { key: "share_of_units_pct", label: "Share of HUFT units", fmt: pct, icon: "pie", hint: "Picked locations over all cities" },
    { key: "contribution_pct", label: "Contribution to category", fmt: pct, icon: "chart", hint: "Net sales over category size" },
  ];
  const AVAIL_CARDS = [
    { key: "weighted_osa_pct", label: "Weighted OSA", fmt: pct, icon: "shelf", hint: "Shelf availability, weighted by units sold" },
    { key: "ds_listing_pct", label: "Dark store listing", fmt: pct, icon: "store", hint: "Average share of dark stores listing HUFT" },
  ];
  const SUPPLY_CARDS = [
    { key: "pos_raised", label: "POs raised", fmt: whole, icon: "file", hint: "By the platform", sum: true },
    { key: "units_ordered", label: "Units ordered", fmt: whole, icon: "cart", hint: "By the platform", sum: true },
    { key: "units_dispatched", label: "Units dispatched", fmt: whole, icon: "truck", hint: "By HUFT, from the indent file", sum: true },
    { key: "units_received", label: "Units received (GRN)", fmt: whole, icon: "check", hint: "At the platform warehouse", sum: true },
    { key: "grn_fill_rate_pct", label: "GRN fill rate", fmt: pct, icon: "gauge", hint: "Received over ordered, closed POs" },
    { key: "units_lost", label: "Units lost", fmt: whole, icon: "alert", hint: "Ordered, not received, closed POs", sum: true },
    { key: "avg_days_dispatch_to_grn", label: "Days, dispatch to GRN", fmt: one, icon: "clock", hint: "HUFT invoice date to GRN date" },
  ];

  // compare: list of {platform, m}; context: {label, m} for a single platform view.
  function cardHtml(def, value, compare, context) {
    let extra = "";
    if (compare && compare.length > 1) {
      const vals = compare.map((c) => c.m[def.key]).filter((v) => v != null);
      const max = Math.max.apply(null, vals.map(Math.abs).concat([0])) || 1;
      extra = '<div class="cmp">' + compare.map((c) => {
        const v = c.m[def.key];
        const w = v == null ? 0 : (100 * Math.abs(v) / max);
        return '<div class="cmp-row"><span class="cmp-name"><span class="dot" style="background:' + PLATFORM_COLOR[c.platform] + '"></span>' + c.platform +
          '</span><span class="cmp-bar"><span style="width:' + w.toFixed(1) + "%;background:" + PLATFORM_COLOR[c.platform] + '"></span></span>' +
          '<span class="cmp-val">' + def.fmt(v) + "</span></div>";
      }).join("") + "</div>";
    } else if (context) {
      const base = context.m[def.key];
      if (def.sum && base) extra = '<p class="ctx">' + pct(100 * value / base) + " of " + context.label + "</p>";
      else extra = '<p class="ctx">' + context.label + ": " + def.fmt(base) + "</p>";
    }
    return '<article class="card">' +
      '<div class="card-top">' + icon(def.icon) + '<p class="card-label">' + def.label +
      (def.estimate ? ' <span class="tag">Estimate</span>' : "") + "</p></div>" +
      '<p class="card-value">' + def.fmt(value) + "</p>" +
      '<p class="card-hint">' + def.hint + "</p>" + extra + "</article>";
  }

  // ---------- platform comparison table ----------
  const COMPARE_ROWS = [
    ["Sales"],
    ["gmv_mrp", "GMV at MRP", money], ["net_sales", "Net sales", money], ["discount_pct", "Discount", pct],
    ["units_sold", "Units sold", whole], ["units_without_discount", "Units without discount (est.)", whole],
    ["asp", "ASP", money], ["cities_where_sold", "Cities where sold", whole],
    ["aov", "AOV (est.)", money], ["atq", "ATQ (est.)", one],
    ["share_of_units_pct", "Share of HUFT units", pct], ["contribution_pct", "Contribution to category", pct],
    ["Availability"],
    ["weighted_osa_pct", "Weighted OSA", pct], ["ds_listing_pct", "Dark store listing", pct],
    ["Supply, PO to GRN"],
    ["s:pos_raised", "POs raised", whole], ["s:units_ordered", "Units ordered", whole],
    ["s:units_received", "Units received (GRN)", whole], ["s:grn_fill_rate_pct", "GRN fill rate, closed POs", pct],
    ["s:avg_days_dispatch_to_grn", "Days, dispatch to GRN", one],
  ];

  function renderCompare(filters, perPlatform, top, allTop, supplyPer, supplyTop) {
    const single = filters.platforms.length === 1;
    const title = document.getElementById("compare-title");
    const sub = document.getElementById("compare-sub");
    const table = document.getElementById("compare-table");
    if (!filters.platforms.length) { table.innerHTML = ""; title.textContent = "Platform comparison"; sub.textContent = ""; return; }

    // Platform share of units across the picked platforms (all cities) for the table.
    const cols = perPlatform.map((x) => ({ name: x.platform, color: PLATFORM_COLOR[x.platform], m: x.m, s: supplyPer[x.platform] }));
    if (single) cols.push({ name: "All platforms", m: allTop.sales, s: allTop.supply, context: true });
    else cols.push({ name: "All picked", m: top, s: supplyTop, total: true });
    title.textContent = single ? filters.platforms[0] + " at a glance" : "Platform comparison";
    sub.textContent = single ? "With all platforms for context" : "Side by side for the picked platforms";

    const head = "<thead><tr><th>Metric</th>" + cols.map((c) =>
      '<th class="' + (c.total || c.context ? "col-total" : "") + '">' +
      (c.color ? '<span class="dot" style="background:' + c.color + '"></span>' : "") + c.name + "</th>").join("") + "</tr></thead>";
    const body = COMPARE_ROWS.map((row) => {
      if (row.length === 1) return '<tr class="group"><td colspan="' + (cols.length + 1) + '">' + row[0] + "</td></tr>";
      const [key, label, fmt] = row;
      const isSupply = key.startsWith("s:");
      const k = isSupply ? key.slice(2) : key;
      const vals = cols.map((c) => {
        if (isSupply) return c.s === undefined ? undefined : (c.s ? c.s[k] : null);
        return c.m ? c.m[k] : null;
      });
      const platVals = vals.slice(0, perPlatform.length).filter((v) => typeof v === "number");
      const max = Math.max.apply(null, platVals.map(Math.abs).concat([0])) || 1;
      return "<tr><td>" + label + "</td>" + cols.map((c, i) => {
        const v = vals[i];
        if (v === undefined) return '<td class="soon">Coming next</td>';
        const bar = (!c.total && !c.context && typeof v === "number" && perPlatform.length > 1)
          ? '<span class="cell-bar"><span style="width:' + (100 * Math.abs(v) / max).toFixed(1) + "%;background:" + c.color + '"></span></span>' : "";
        return '<td class="' + (c.total || c.context ? "col-total" : "") + '">' + fmt(v) + bar + "</td>";
      }).join("") + "</tr>";
    }).join("");
    table.innerHTML = head + "<tbody>" + body + "</tbody>";
  }

  // ---------- charts ----------
  function hbars(id, items, colorFor, tipFor) {
    const box = document.getElementById(id);
    if (!items.length) { box.innerHTML = '<p class="chart-empty">No sales in the picked filters.</p>'; return; }
    const max = Math.max.apply(null, items.map((d) => d.value)) || 1;
    box.innerHTML = items.map((d, i) =>
      '<div class="hbar" tabindex="0" data-i="' + i + '">' +
        '<span class="hbar-label">' + (colorFor ? '<span class="dot" style="background:' + colorFor(d) + '"></span>' : "") + esc(d.label) + "</span>" +
        '<span class="hbar-track"><span class="hbar-fill" style="width:' + Math.max(0.5, 100 * d.value / max).toFixed(2) + "%" +
        (colorFor ? ";background:" + colorFor(d) : "") + '"></span></span>' +
        '<span class="hbar-value">' + d.text + "</span></div>").join("");
    box.querySelectorAll(".hbar").forEach((el) => attachTip(el, tipFor(items[+el.dataset.i])));
  }

  function renderCharts(filters, perPlatform) {
    const total = perPlatform.reduce((s, p) => s + p.m.net_sales, 0);
    hbars("chart-platform", perPlatform.filter((p) => p.m.net_sales > 0).map((p) => ({
      label: p.platform, value: p.m.net_sales, m: p.m,
      text: money(p.m.net_sales) + ' <span class="muted">' + pct(total ? 100 * p.m.net_sales / total : null) + "</span>",
    })), (d) => PLATFORM_COLOR[d.label], (d) => tipRows(d.label, [
      ["Net sales", money(d.m.net_sales)], ["Units sold", whole(d.m.units_sold)],
      ["Discount", pct(d.m.discount_pct)], ["Cities where sold", whole(d.m.cities_where_sold)],
    ]));

    const picked = M.applyFilters(state.records, filters);
    const byRegion = new Map();
    picked.forEach((r) => {
      const g = regionOf(r.city);
      const t = byRegion.get(g) || { net: 0, units: 0, cities: new Set() };
      t.net += r.net_sales; t.units += r.units; if (r.units > 0) t.cities.add(r.city);
      byRegion.set(g, t);
    });
    const regionTotal = Array.from(byRegion.values()).reduce((s, t) => s + t.net, 0);
    const regions = REGION_ORDER.filter((g) => byRegion.has(g) && byRegion.get(g).net > 0)
      .map((g) => ({ label: g, value: byRegion.get(g).net, t: byRegion.get(g),
        text: money(byRegion.get(g).net) + ' <span class="muted">' + pct(regionTotal ? 100 * byRegion.get(g).net / regionTotal : null) + "</span>" }))
      .sort((a, b) => b.value - a.value);
    hbars("chart-region", regions, null, (d) => tipRows(d.label, [
      ["Net sales", money(d.t.net)], ["Units sold", whole(d.t.units)], ["Cities where sold", whole(d.t.cities.size)],
    ]));

    const cities = M.cityTable(state.records, filters).slice(0, 10);
    hbars("chart-cities", cities.map((c) => ({ label: c.city, value: c.net_sales, m: c, text: money(c.net_sales) })), null,
      (d) => tipRows(d.label, [
        ["State", stateOf(d.label)], ["Net sales", money(d.m.net_sales)], ["Share of net sales", pct(d.m.share_of_net_sales_pct)],
        ["Units sold", whole(d.m.units_sold)], ["Platforms", d.m.platforms.join(", ")],
      ]));
  }

  // ---------- city table ----------
  function renderCityTable(filters) {
    const rows = M.cityTable(state.records, filters);
    const shown = state.showAllCities ? rows : rows.slice(0, CITY_ROWS_SHOWN);
    const maxShare = rows.length ? rows[0].share_of_net_sales_pct : 0;
    document.querySelector("#city-table tbody").innerHTML = shown.map((m, i) =>
      "<tr><td>" + (i + 1) + "</td><td>" + esc(m.city) + '</td><td class="muted">' + esc(stateOf(m.city)) +
      '</td><td class="muted">' + regionOf(m.city) + "</td><td>" +
      m.platforms.map((p) => '<span class="dot" title="' + p + '" style="background:' + PLATFORM_COLOR[p] + '"></span>').join("") +
      '<span class="sr-only">' + m.platforms.join(", ") + "</span></td><td>" + money(m.net_sales) + "</td><td>" + whole(m.units_sold) +
      "</td><td>" + pct(m.discount_pct) + "</td><td>" + whole(m.units_without_discount) + "</td><td>" + money(m.asp) +
      '</td><td class="bar-col"><div class="bar-cell"><span class="bar"><span style="width:' +
      (maxShare ? (100 * m.share_of_net_sales_pct / maxShare) : 0).toFixed(1) + '%"></span></span><span class="bar-num">' +
      pct(m.share_of_net_sales_pct) + "</span></div></td></tr>").join("");
    document.getElementById("city-count").textContent = rows.length + (rows.length === 1 ? " city" : " cities") + " with sales";
    const more = document.getElementById("city-more");
    more.hidden = rows.length <= CITY_ROWS_SHOWN;
    more.textContent = state.showAllCities ? "Show top " + CITY_ROWS_SHOWN : "Show all " + rows.length + " cities";
  }

  // ---------- supply ----------
  function renderSupply(filters, supplyPer, supplyTop) {
    const covered = filters.platforms.filter((p) => state.supplyPlatforms.includes(p));
    document.getElementById("supply-coming").hidden = !filters.platforms.includes("Blinkit");
    const compare = covered.length > 1 ? covered.map((p) => ({ platform: p, m: supplyPer[p] })) : null;
    document.getElementById("supply-cards").innerHTML = covered.length
      ? SUPPLY_CARDS.map((d) => cardHtml(d, supplyTop[d.key], compare, null)).join("")
      : "";
    const m = supplyTop;
    const max = Math.max(m.units_ordered, m.units_dispatched, m.units_received, 1);
    const funnel = document.getElementById("supply-funnel");
    funnel.hidden = !covered.length;
    funnel.innerHTML = '<p class="chart-title">Units through the flow</p>' + [
      ["Ordered by the platform", m.units_ordered], ["Dispatched by HUFT", m.units_dispatched], ["Received (GRN)", m.units_received],
    ].map(([label, v]) => '<div class="funnel-row"><span class="funnel-label">' + label + '</span><span class="funnel-bar"><span style="width:' +
      (100 * v / max).toFixed(1) + '%"></span></span><span class="funnel-num">' + whole(v) + "</span></div>").join("");
    const rows = covered.map((p) => Object.assign({ platform: p }, supplyPer[p]));
    const tbl = document.getElementById("supply-table");
    tbl.closest(".table-wrap").hidden = !covered.length;
    tbl.querySelector("tbody").innerHTML = rows.map((r) =>
      '<tr><td><span class="dot" style="background:' + PLATFORM_COLOR[r.platform] + '"></span>' + r.platform + "</td><td>" + whole(r.pos_raised) +
      "</td><td>" + whole(r.units_ordered) + "</td><td>" + whole(r.units_dispatched) + "</td><td>" + whole(r.units_received) +
      "</td><td>" + pct(r.grn_fill_rate_pct) + "</td><td>" + whole(r.units_lost) + "</td><td>" + one(r.avg_days_dispatch_to_grn) + "</td></tr>").join("");
    const inRange = state.supplyDates.filter((d) => (!filters.from || d >= filters.from) && (!filters.to || d <= filters.to));
    document.getElementById("supply-range").textContent = inRange.length
      ? "POs dated " + niceDate(inRange[0]) + " to " + niceDate(inRange[inRange.length - 1]) : "No POs in the picked dates";
  }

  // ---------- summary line ----------
  function renderSummary(filters) {
    const p = state.picked;
    const parts = [];
    parts.push(filters.platforms.length === state.platforms.length ? "All platforms" : (filters.platforms.join(", ") || "No platform"));
    const regions = state.allRegions.filter((r) => p.regions.has(r));
    parts.push(regions.length === state.allRegions.length ? "All regions" : (regions.join(", ") || "No region"));
    const vs = visibleStates();
    const st = vs.filter((s) => p.states.has(s));
    if (st.length !== vs.length) parts.push(st.length <= 3 ? st.join(", ") : st.length + " states");
    const vc = visibleCities();
    const ct = vc.filter((c) => p.cities.has(c));
    if (ct.length !== vc.length) parts.push(ct.length <= 3 ? ct.join(", ") : ct.length + " cities");
    parts.push(niceDate(p.from) + " to " + niceDate(p.to));
    const eff = effectiveCities().length;
    document.getElementById("filter-summary").innerHTML = '<span class="summary-label">Showing</span>' +
      parts.map((x) => '<span class="summary-chip">' + esc(x) + "</span>").join("") +
      '<span class="summary-note">' + eff + " of " + state.allCities.length + " cities in scope</span>";
    document.getElementById("mini-summary").textContent = parts.join("  ·  ");
    const pill = document.getElementById("mode-pill");
    pill.textContent = filters.platforms.length > 1 ? "Comparing " + filters.platforms.length + " platforms"
      : filters.platforms.length === 1 ? filters.platforms[0] + " only" : "";
  }

  // ---------- render ----------
  function render() {
    const filters = currentFilters();
    const nothing = filters.platforms.length === 0 || (filters.cities && filters.cities.length === 0);
    document.getElementById("empty").hidden = !nothing;
    const top = M.topLine(state.records, filters);
    const perPlatform = filters.platforms.map((p) => ({ platform: p, m: M.topLine(state.records, Object.assign({}, filters, { platforms: [p] })) }));
    const allFilters = Object.assign({}, filters, { platforms: state.platforms.slice() });
    const coveredAll = state.platforms.filter((p) => state.supplyPlatforms.includes(p));
    const allTop = {
      sales: M.topLine(state.records, allFilters),
      supply: M.supplyTopLine(state.supply, Object.assign({}, filters, { platforms: coveredAll })),
    };
    const supplyPer = {};
    filters.platforms.forEach((p) => {
      supplyPer[p] = state.supplyPlatforms.includes(p) ? M.supplyTopLine(state.supply, Object.assign({}, filters, { platforms: [p] })) : undefined;
    });
    const covered = filters.platforms.filter((p) => state.supplyPlatforms.includes(p));
    const supplyTop = M.supplyTopLine(state.supply, Object.assign({}, filters, { platforms: covered }));

    const single = filters.platforms.length === 1;
    const compare = filters.platforms.length > 1 ? perPlatform : null;
    const context = single && !nothing ? { label: "all platforms", m: allTop.sales } : null;
    document.getElementById("cards").innerHTML = SALES_CARDS.map((d) => cardHtml(d, top[d.key], compare, context)).join("");
    document.getElementById("availability-cards").innerHTML = AVAIL_CARDS.map((d) => cardHtml(d, top[d.key], compare, context)).join("");

    renderSummary(filters);
    renderCompare(filters, perPlatform, top, allTop, supplyPer, supplyTop);
    renderCharts(filters, perPlatform);
    renderCityTable(filters);
    renderSupply(filters, supplyPer, supplyTop);
  }

  // ---------- modal ----------
  let lastFocus = null;
  function openModal() {
    const m = document.getElementById("blinkit-modal");
    lastFocus = document.activeElement;
    m.hidden = false;
    document.getElementById("modal-ok").focus();
  }
  function closeModal() {
    document.getElementById("blinkit-modal").hidden = true;
    if (lastFocus) lastFocus.focus();
  }

  // ---------- start ----------
  async function start() {
    let data, supplyData, geoData;
    try {
      const res = await Promise.all(["sales", "supply", "geo"].map((n) => fetch("summaries/" + n + ".json", { cache: "no-store" })));
      if (res.some((r) => !r.ok)) throw new Error("missing file");
      [data, supplyData, geoData] = await Promise.all(res.map((r) => r.json()));
    } catch (err) {
      document.querySelector("main").innerHTML =
        '<p class="empty">Couldn\'t load the data files in summaries/. Run <code>python -m pipeline.build</code> from the project root, then reload.</p>';
      return;
    }
    state.records = M.toRecords(data);
    state.supply = M.toRecords(supplyData, "po_date");
    state.supplyPlatforms = supplyData.platforms;
    state.salesDates = data.dates;
    state.supplyDates = supplyData.dates;
    state.dates = Array.from(new Set(data.dates.concat(supplyData.dates))).sort();
    state.platforms = PLATFORM_ORDER.filter((p) => data.platforms.includes(p));
    state.geo = geoData.cities;
    state.allCities = Array.from(new Set(data.cities.concat(supplyData.cities))).sort();
    state.allStates = Array.from(new Set(state.allCities.map(stateOf))).sort();
    state.allRegions = REGION_ORDER.filter((r) => state.allCities.some((c) => regionOf(c) === r));

    const p = state.picked;
    function selectEverything() {
      state.platforms.forEach((x) => p.platforms.add(x));
      state.allRegions.forEach((x) => p.regions.add(x));
      state.allStates.forEach((x) => p.states.add(x));
      state.allCities.forEach((x) => p.cities.add(x));
      p.from = state.dates[0];
      p.to = state.dates[state.dates.length - 1];
    }
    selectEverything();

    const sd = state.salesDates;
    document.getElementById("meta-sales").textContent = "Sales: " + (sd.length === 1 ? niceDate(sd[0]) + " only" : niceDate(sd[0]) + " to " + niceDate(sd[sd.length - 1]));
    document.getElementById("meta-po").textContent = "POs: " + niceDate(state.supplyDates[0]) + " to " + niceDate(state.supplyDates[state.supplyDates.length - 1]);

    fillDateSelects();
    renderPlatformChips();
    renderRegionChips();
    wireChips();
    stateMulti = buildMulti("state-filter", visibleStates, p.states, "states", (s, on) => {
      if (on) state.allCities.filter((c) => stateOf(c) === s).forEach((c) => p.cities.add(c));
      cityMulti.refresh();
    });
    cityMulti = buildMulti("city-filter", visibleCities, p.cities, "cities");
    stateMulti.refresh();
    cityMulti.refresh();

    document.getElementById("reset").addEventListener("click", () => {
      selectEverything();
      document.getElementById("date-from").value = p.from;
      document.getElementById("date-to").value = p.to;
      renderPlatformChips();
      renderRegionChips();
      stateMulti.clearSearch(); cityMulti.clearSearch();
      stateMulti.refresh(); cityMulti.refresh();
      state.showAllCities = false;
      render();
    });
    document.getElementById("city-more").addEventListener("click", () => { state.showAllCities = !state.showAllCities; render(); });
    document.getElementById("modal-ok").addEventListener("click", closeModal);
    document.getElementById("blinkit-modal").addEventListener("click", (e) => { if (e.target.id === "blinkit-modal") closeModal(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !document.getElementById("blinkit-modal").hidden) closeModal(); });

    // Slim bar with the current filters once the filter card scrolls out of view.
    const bar = document.getElementById("mini-bar");
    const btn = document.getElementById("mini-btn");
    new IntersectionObserver(([entry]) => {
      const show = !entry.isIntersecting && entry.boundingClientRect.top < 0;
      bar.classList.toggle("show", show);
      bar.setAttribute("aria-hidden", String(!show));
      btn.tabIndex = show ? 0 : -1;
    }).observe(document.querySelector(".filter-card"));
    btn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));

    render();
    // For the speed test and checks.
    window.HUFT_FIRST_RENDER_MS = performance.now();
    window.HUFT_RENDER = render;
    window.HUFT_STATE = state;
    window.HUFT_FILTERS = currentFilters;
  }

  start();
})();
