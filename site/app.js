// Page 1: filters, cards, insights, charts, tables, pop-ups. All maths lives in metrics.js.
(function () {
  "use strict";
  const M = window.HUFTMetrics;
  const CITY_ROWS_SHOWN = 25;
  const PLATFORM_ORDER = ["Blinkit", "Zepto", "Instamart"];
  // Bar colours checked for colour blindness (dataviz validator). Logos carry identity.
  const PLATFORM_COLOR = { Blinkit: "#0f8a5f", Zepto: "#6b3fd4", Instamart: "#e5487f" };
  const PLATFORM_LOGO = { Blinkit: "img/blinkit.png", Zepto: "img/zepto.png", Instamart: "img/instamart.png" };
  const REGION_ORDER = ["North", "South", "East", "West", "Other"];
  // Checked with the validator (all pairs pass; always shown with the region name).
  const REGION_COLOR = { North: "#2a78d6", South: "#d3622a", East: "#1b9e8f", West: "#a93fb0", Other: "#8f8f8a" };

  const state = {
    records: [], supply: [], supplyPlatforms: [],
    salesDates: [], supplyDates: [], dates: [],
    platforms: [], geo: {}, allCities: [], allStates: [], allRegions: [],
    picked: { platforms: new Set(), regions: new Set(), states: new Set(), cities: new Set(), from: null, to: null },
    showAllCities: false,
    shown: {},          // last value shown per card, for the count-up
    view: null,         // everything the last render worked out (used by pop-ups)
  };

  // ---------- formats (Indian grouping) ----------
  const inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec1 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const dash = "–";
  const money = (v) => (v == null ? dash : "₹" + inr0.format(Math.round(v)));
  const whole = (v) => (v == null ? dash : inr0.format(Math.round(v)));
  const one = (v) => (v == null ? dash : dec1.format(v));
  const pct = (v) => (v == null ? dash : dec1.format(v) + "%");
  const FMT = { money, whole, one, pct };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const niceDate = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  const logo = (p, cls) => '<img class="' + (cls || "plogo") + '" src="' + PLATFORM_LOGO[p] + '" alt="" aria-hidden="true">';
  const swatch = (color) => '<span class="dot" style="background:' + color + '"></span>';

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
    crown: '<path d="M3 8l4 4 5-7 5 7 4-4-2 11H5z"/>',
    pin: '<path d="M12 21s-7-6.5-7-12a7 7 0 0 1 14 0c0 5.5-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/>',
    map: '<path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z"/><path d="M9 3v15M15 6v15"/>',
  };
  const icon = (name, cls) => '<span class="' + (cls || "icon") + '" aria-hidden="true"><svg viewBox="0 0 24 24">' + ICON[name] + "</svg></span>";

  // ---------- location helpers ----------
  const regionOf = (city) => (state.geo[city] ? state.geo[city][1] : "Other");
  const stateOf = (city) => (state.geo[city] ? state.geo[city][0] : "Other");
  const citiesInRegion = (r) => state.allCities.filter((c) => regionOf(c) === r);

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
  const withCities = (filters, cities) => Object.assign({}, filters, {
    cities: filters.cities ? cities.filter((c) => filters.cities.includes(c)) : cities,
  });

  // ---------- toasts ----------
  function toast(text, tone) {
    const box = document.getElementById("toasts");
    const el = document.createElement("div");
    el.className = "toast" + (tone ? " toast-" + tone : "");
    el.innerHTML = '<span class="toast-dot"></span><span>' + text + "</span>";
    box.appendChild(el);
    requestAnimationFrame(() => el.classList.add("in"));
    setTimeout(() => { el.classList.remove("in"); setTimeout(() => el.remove(), 300); }, 2600);
    while (box.children.length > 3) box.firstChild.remove();
  }
  let toastTimer = null;
  function filterToast() {
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      const v = state.view;
      if (!v || v.nothing) { toast("Nothing picked. Pick a platform and a location.", "warn"); return; }
      toast("Showing " + v.summaryParts.slice(0, -1).join(" · ") + " · " + money(v.top.net_sales) + " net sales");
    }, 350);
  }

  // ---------- filter controls ----------
  let cal;
  function setupCalendar() {
    const min = state.dates[0], max = state.dates[state.dates.length - 1];
    const clamp = (d) => (d < min ? min : d > max ? max : d);
    const minus = (d, n) => { const x = new Date(d + "T00:00:00"); x.setDate(x.getDate() - n); return x.toISOString().slice(0, 10); };
    const presets = [
      { label: "All dates", from: min, to: max },
      { label: "Sales day", from: state.salesDates[0], to: state.salesDates[state.salesDates.length - 1] },
      { label: "September", from: clamp("2026-09-01"), to: clamp("2026-09-30") },
      { label: "October", from: clamp("2026-10-01"), to: clamp("2026-10-31") },
      { label: "Last 7 days", from: clamp(minus(max, 6)), to: max },
    ];
    cal = window.HUFTCalendar.create(document.getElementById("date-range"), {
      min, max, from: state.picked.from, to: state.picked.to,
      salesDates: state.salesDates, poDates: state.supplyDates, presets,
      onChange: (from, to) => { state.picked.from = from; state.picked.to = to; render(); filterToast(); },
    });
  }

  function renderPlatformChips() {
    const box = document.getElementById("platform-chips");
    const p = state.picked.platforms;
    const all = state.platforms.every((x) => p.has(x));
    box.innerHTML =
      '<button type="button" class="chip' + (all ? " on" : "") + '" data-v="__all" aria-pressed="' + all + '">All</button>' +
      state.platforms.map((x) =>
        '<button type="button" class="chip chip-logo' + (p.has(x) ? " on" : "") + '" data-v="' + x + '" aria-pressed="' + p.has(x) + '">' +
        logo(x, "chip-img") + x + "</button>").join("");
  }

  function renderRegionChips() {
    const box = document.getElementById("region-chips");
    const p = state.picked.regions;
    const all = state.allRegions.every((x) => p.has(x));
    box.innerHTML =
      '<button type="button" class="chip' + (all ? " on" : "") + '" data-v="__all" aria-pressed="' + all + '">All</button>' +
      state.allRegions.map((x) =>
        '<button type="button" class="chip' + (p.has(x) ? " on" : "") + '" data-v="' + x + '" aria-pressed="' + p.has(x) + '">' +
        swatch(REGION_COLOR[x]) + x + "</button>").join("");
  }

  function addRegion(r) {
    const p = state.picked;
    p.regions.add(r);
    citiesInRegion(r).forEach((c) => { p.states.add(stateOf(c)); p.cities.add(c); });
  }
  function refreshLocation() { renderRegionChips(); stateMulti.refresh(); cityMulti.refresh(); }

  function setOnlyPlatform(name) {
    const p = state.picked.platforms;
    const already = p.size === 1 && p.has(name);
    p.clear();
    if (already) state.platforms.forEach((x) => p.add(x)); else p.add(name);
    renderPlatformChips();
    render();
    toast(already ? "Back to all platforms" : "Showing " + name + " only. Click again to see all platforms.");
  }
  function setOnlyRegion(name) {
    const p = state.picked;
    const already = p.regions.size === 1 && p.regions.has(name);
    p.regions.clear();
    if (already) state.allRegions.forEach(addRegion); else addRegion(name);
    refreshLocation();
    render();
    toast(already ? "Back to all regions" : "Showing the " + name + " region. Click again to see all regions.");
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
      filterToast();
      if (!hadBlinkit && p.has("Blinkit")) openBlinkitModal();
    });
    document.getElementById("region-chips").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      const p = state.picked;
      const v = b.dataset.v;
      if (v === "__all") state.allRegions.forEach(addRegion);
      else if (p.regions.has(v)) p.regions.delete(v);
      else addRegion(v);
      refreshLocation();
      render();
      filterToast();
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
      filterToast();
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
        filterToast();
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
  const tipRows = (title, rows, foot) => '<p class="tip-title">' + title + "</p>" +
    rows.map(([k, v]) => '<p class="tip-row"><span>' + k + "</span><span>" + v + "</span></p>").join("") +
    (foot ? '<p class="tip-foot">' + foot + "</p>" : "");

  // ---------- card definitions ----------
  const SALES_CARDS = [
    { key: "gmv_mrp", label: "GMV at MRP", fmt: "money", icon: "tag", hint: "Value at full price", sum: true,
      about: "Sum of offtake at MRP. What the sales would be worth at full price, and the base for discount %." },
    { key: "net_sales", label: "Net sales", fmt: "money", icon: "rupee", hint: "What customers paid", sum: true,
      about: "Sum of offtake at selling price. The money customers actually paid." },
    { key: "units_sold", label: "Units sold", fmt: "whole", icon: "box", hint: "All HUFT units", sum: true,
      about: "Sum of offtake quantity. Volume, whatever the price." },
    { key: "discount_pct", label: "Discount", fmt: "pct", icon: "percent", hint: "1 minus net sales over GMV",
      about: "1 minus net sales over GMV at MRP, worked out from totals, never by averaging platforms." },
    { key: "aov", label: "AOV", fmt: "money", icon: "receipt", hint: "Net sales per selling city", estimate: true,
      about: "Net sales over cities where HUFT sold. An estimate: the data has no order counts." },
    { key: "atq", label: "ATQ", fmt: "one", icon: "layers", hint: "Units per selling city", estimate: true,
      about: "Units sold over cities where HUFT sold. An estimate: the data has no order counts." },
    { key: "share_of_units_pct", label: "Share of HUFT units", fmt: "pct", icon: "pie", hint: "Picked locations over all cities",
      about: "Units in the picked locations over all HUFT units on the same platforms across all cities." },
    { key: "contribution_pct", label: "Contribution to category", fmt: "pct", icon: "chart", hint: "Net sales over category size",
      about: "HUFT net sales over Gobble Cube's category size at selling price, for the categories where HUFT sold." },
  ];
  const AVAIL_CARDS = [
    { key: "weighted_osa_pct", label: "Weighted OSA", fmt: "pct", icon: "shelf", hint: "Shelf availability, weighted by units sold",
      about: "Gobble Cube's weighted on-shelf availability, weighted by units sold, rows with a value only." },
    { key: "ds_listing_pct", label: "Dark store listing", fmt: "pct", icon: "store", hint: "Average share of dark stores listing HUFT",
      about: "Average of Gobble Cube's dark store listing over every city and product with a value." },
  ];
  const SUPPLY_CARDS = [
    { key: "pos_raised", label: "POs raised", fmt: "whole", icon: "file", hint: "By the platform", sum: true, supply: true,
      about: "Distinct platform POs to HUFT in the picked dates and warehouse cities." },
    { key: "units_ordered", label: "Units ordered", fmt: "whole", icon: "cart", hint: "By the platform", sum: true, supply: true,
      about: "Units the platform ordered on its POs." },
    { key: "units_dispatched", label: "Units dispatched", fmt: "whole", icon: "truck", hint: "By HUFT, indent file covers POs from 13 Oct", sum: true, supply: true,
      about: "Units HUFT delivered against the POs, from HUFT's B2B indent file. The indent file covers POs dated 13 to 26 Oct 2026 only, so earlier POs show no dispatch." },
    { key: "units_received", label: "Units received (GRN)", fmt: "whole", icon: "check", hint: "At the platform warehouse", sum: true, supply: true,
      about: "Units the platform warehouse received (GRN), from the platform PO file." },
    { key: "grn_fill_rate_pct", label: "GRN fill rate", fmt: "pct", icon: "gauge", hint: "Received over ordered, closed POs", supply: true,
      about: "Units received over units ordered, closed POs only (received, cancelled by the platform or expired)." },
    { key: "units_lost", label: "Units lost", fmt: "whole", icon: "alert", hint: "Ordered, not received, closed POs", sum: true, supply: true,
      about: "Units ordered minus units received, on closed POs." },
    { key: "avg_days_dispatch_to_grn", label: "Days, dispatch to GRN", fmt: "one", icon: "clock", hint: "HUFT invoice date to GRN date", supply: true,
      about: "GRN date minus HUFT invoice date, averaged over lines with more than 0 days (as in the Excel)." },
  ];
  const ALL_CARDS = SALES_CARDS.concat(AVAIL_CARDS, SUPPLY_CARDS);

  function cardHtml(def, value, compare, context) {
    const fmt = FMT[def.fmt];
    let extra = "";
    if (compare && compare.length > 1) {
      const vals = compare.map((c) => c.m[def.key]).filter((v) => v != null);
      const max = Math.max.apply(null, vals.map(Math.abs).concat([0])) || 1;
      extra = '<div class="cmp">' + compare.map((c) => {
        const v = c.m[def.key];
        const w = v == null ? 0 : (100 * Math.abs(v) / max);
        return '<div class="cmp-row"><span class="cmp-name">' + logo(c.platform) + c.platform +
          '</span><span class="cmp-bar"><span style="width:' + w.toFixed(1) + "%;background:" + PLATFORM_COLOR[c.platform] + '"></span></span>' +
          '<span class="cmp-val">' + fmt(v) + "</span></div>";
      }).join("") + "</div>";
    } else if (context) {
      const base = context.m[def.key];
      if (def.sum && base) extra = '<p class="ctx">' + pct(100 * value / base) + " of " + context.label + "</p>";
      else extra = '<p class="ctx">' + context.label + ": " + fmt(base) + "</p>";
    }
    return '<article class="card clickable" role="button" tabindex="0" data-card="' + def.key + '" aria-label="' + def.label + ', ' + fmt(value) + '. Show details">' +
      '<div class="card-top">' + icon(def.icon) + '<p class="card-label">' + def.label +
      (def.estimate ? ' <span class="tag">Estimate</span>' : "") + '</p><span class="card-more" aria-hidden="true">Details →</span></div>' +
      '<p class="card-value" data-key="' + def.key + '" data-fmt="' + def.fmt + '">' + fmt(value) + "</p>" +
      '<p class="card-hint">' + def.hint + "</p>" + extra + "</article>";
  }

  // Count numbers up from what was shown before.
  function animateValues(container, values) {
    container.querySelectorAll(".card-value").forEach((el) => {
      const key = el.dataset.key, fmt = FMT[el.dataset.fmt];
      const to = values[key], from = state.shown[key];
      state.shown[key] = to;
      if (to == null || from == null || from === to || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      const start = performance.now(), dur = 450;
      const step = (now) => {
        const t = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - t, 3);
        el.textContent = fmt(from + (to - from) * e);
        if (t < 1) requestAnimationFrame(step); else el.textContent = fmt(to);
      };
      requestAnimationFrame(step);
    });
  }

  // ---------- charts ----------
  function hbars(id, items, onClick) {
    const box = document.getElementById(id);
    if (!items.length) { box.innerHTML = '<p class="chart-empty">No sales in the picked filters.</p>'; return; }
    const max = Math.max.apply(null, items.map((d) => d.value)) || 1;
    box.innerHTML = items.map((d, i) =>
      '<div class="hbar' + (onClick ? " clickable" : "") + (d.active ? " active" : "") + '" tabindex="0" role="button" data-i="' + i + '">' +
        '<span class="hbar-label">' + (d.badge || "") + esc(d.label) + "</span>" +
        '<span class="hbar-track"><span class="hbar-fill" style="width:' + Math.max(0.5, 100 * d.value / max).toFixed(2) + "%" +
        (d.color ? ";background:" + d.color : "") + '"></span></span>' +
        '<span class="hbar-value">' + d.text + "</span></div>").join("");
    box.querySelectorAll(".hbar").forEach((el) => {
      const d = items[+el.dataset.i];
      attachTip(el, d.tip);
      if (onClick) {
        el.addEventListener("click", () => { tip().hidden = true; onClick(d); });
        el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(d); } });
      }
    });
  }

  function regionTotals(filters) {
    const byRegion = new Map();
    M.applyFilters(state.records, filters).forEach((r) => {
      const g = regionOf(r.city);
      const t = byRegion.get(g) || { net: 0, units: 0, cities: new Set() };
      t.net += r.net_sales; t.units += r.units; if (r.units > 0) t.cities.add(r.city);
      byRegion.set(g, t);
    });
    return REGION_ORDER.filter((g) => byRegion.has(g) && byRegion.get(g).net > 0)
      .map((g) => ({ region: g, net: byRegion.get(g).net, units: byRegion.get(g).units, cities: byRegion.get(g).cities.size }))
      .sort((a, b) => b.net - a.net);
  }

  function renderCharts(filters, perPlatform, regions, cityRows) {
    const total = perPlatform.reduce((s, p) => s + p.m.net_sales, 0);
    const onlyPlat = state.picked.platforms.size === 1;
    hbars("chart-platform", perPlatform.filter((p) => p.m.net_sales > 0).map((p) => ({
      label: p.platform, value: p.m.net_sales, color: PLATFORM_COLOR[p.platform], badge: logo(p.platform), active: onlyPlat,
      text: money(p.m.net_sales) + ' <span class="muted">' + pct(total ? 100 * p.m.net_sales / total : null) + "</span>",
      tip: tipRows(logo(p.platform) + p.platform, [["Net sales", money(p.m.net_sales)], ["Units sold", whole(p.m.units_sold)],
        ["Discount", pct(p.m.discount_pct)], ["Cities where sold", whole(p.m.cities_where_sold)]],
        onlyPlat ? "Click to see all platforms" : "Click to show " + p.platform + " only"),
    })), (d) => setOnlyPlatform(d.label));

    const rTotal = regions.reduce((s, r) => s + r.net, 0);
    const onlyRegion = state.picked.regions.size === 1;
    hbars("chart-region", regions.map((r) => ({
      label: r.region, value: r.net, color: REGION_COLOR[r.region], badge: swatch(REGION_COLOR[r.region]), active: onlyRegion,
      text: money(r.net) + ' <span class="muted">' + pct(rTotal ? 100 * r.net / rTotal : null) + "</span>",
      tip: tipRows(r.region, [["Net sales", money(r.net)], ["Units sold", whole(r.units)], ["Cities where sold", whole(r.cities)]],
        onlyRegion ? "Click to see all regions" : "Click to show " + r.region + " only"),
    })), (d) => setOnlyRegion(d.label));

    hbars("chart-cities", cityRows.slice(0, 10).map((c) => ({
      label: c.city, value: c.net_sales, color: REGION_COLOR[regionOf(c.city)], badge: swatch(REGION_COLOR[regionOf(c.city)]),
      text: money(c.net_sales),
      tip: tipRows(esc(c.city), [["State", esc(stateOf(c.city))], ["Net sales", money(c.net_sales)], ["Share of net sales", pct(c.share_of_net_sales_pct)],
        ["Units sold", whole(c.units_sold)], ["Platforms", c.platforms.join(", ")]], "Click for this city's detail"),
    })), (d) => openCityDetail(d.label));
  }

  // ---------- city table ----------
  function renderCityTable(rows) {
    const shown = state.showAllCities ? rows : rows.slice(0, CITY_ROWS_SHOWN);
    const maxShare = rows.length ? rows[0].share_of_net_sales_pct : 0;
    document.querySelector("#city-table tbody").innerHTML = shown.map((m, i) =>
      '<tr class="clickable" tabindex="0" data-city="' + esc(m.city) + '"><td>' + (i + 1) + "</td><td>" + esc(m.city) + '</td><td class="muted">' + esc(stateOf(m.city)) +
      '</td><td>' + swatch(REGION_COLOR[regionOf(m.city)]) + regionOf(m.city) + "</td><td>" +
      m.platforms.map((p) => '<img class="plogo" src="' + PLATFORM_LOGO[p] + '" alt="' + p + '" title="' + p + '">').join("") +
      "</td><td>" + money(m.net_sales) + "</td><td>" + whole(m.units_sold) +
      "</td><td>" + pct(m.discount_pct) + "</td><td>" + whole(m.units_without_discount) + "</td><td>" + money(m.asp) +
      '</td><td class="bar-col"><div class="bar-cell"><span class="bar"><span style="width:' +
      (maxShare ? (100 * m.share_of_net_sales_pct / maxShare) : 0).toFixed(1) + '%"></span></span><span class="bar-num">' +
      pct(m.share_of_net_sales_pct) + "</span></div></td></tr>").join("");
    document.getElementById("city-count").textContent = rows.length + (rows.length === 1 ? " city" : " cities") + " with sales · click a row for detail";
    const more = document.getElementById("city-more");
    more.hidden = rows.length <= CITY_ROWS_SHOWN;
    more.textContent = state.showAllCities ? "Show top " + CITY_ROWS_SHOWN : "Show all " + rows.length + " cities";
  }

  // ---------- insights ----------
  const INSIGHT_ICON = { crown: "crown", percent: "percent", pie: "pie", pin: "pin", map: "map", shelf: "shelf", store: "store", alert: "alert", truck: "truck" };
  function renderInsights(list) {
    const box = document.getElementById("insights");
    state.view.insights = list;
    box.innerHTML = list.length ? list.map((x, i) =>
      '<article class="insight insight-' + x.tone + (x.action ? " clickable" : "") + '"' + (x.action ? ' role="button" tabindex="0"' : "") + ' data-i="' + i + '">' +
      icon(INSIGHT_ICON[x.icon] || "alert", "insight-icon") +
      '<div><p class="insight-title">' + esc(x.title) + (x.tone === "watch" ? ' <span class="insight-tag">Watch</span>' : "") + "</p>" +
      '<p class="insight-text">' + esc(x.text) + "</p></div></article>").join("")
      : '<p class="chart-empty">Nothing stands out for the picked filters.</p>';
  }
  function runInsightAction(x) {
    if (!x || !x.action) return;
    const a = x.action;
    if (a.type === "platform") setOnlyPlatform(a.value);
    else if (a.type === "region") setOnlyRegion(a.value);
    else if (a.type === "city") openCityDetail(a.value);
    else if (a.type === "supply") { document.getElementById("supply-title").scrollIntoView({ behavior: "smooth" }); toast("Supply flow, PO to GRN"); }
  }

  // ---------- supply ----------
  function renderSupply(filters, supplyPer, supplyTop) {
    const covered = filters.platforms.filter((p) => state.supplyPlatforms.includes(p));
    document.getElementById("supply-coming").hidden = !filters.platforms.includes("Blinkit");
    // HUFT's indent file covers POs dated 13 to 26 Oct only. Where nothing was
    // dispatched but units were received, there is no dispatch record: show "–", not 0.
    const noIndent = (m) => (m.units_dispatched === 0 && m.units_received > 0 ? Object.assign({}, m, { units_dispatched: null }) : m);
    const compare = covered.length > 1 ? covered.map((p) => ({ platform: p, m: noIndent(supplyPer[p]) })) : null;
    const shownTop = noIndent(supplyTop);
    const cards = document.getElementById("supply-cards");
    cards.innerHTML = covered.length ? SUPPLY_CARDS.map((d) => cardHtml(d, shownTop[d.key], compare, null)).join("") : "";
    animateValues(cards, shownTop);
    const m = supplyTop;
    const max = Math.max(m.units_ordered, m.units_dispatched, m.units_received, 1);
    const funnel = document.getElementById("supply-funnel");
    funnel.hidden = !covered.length;
    funnel.innerHTML = '<p class="chart-title">Units through the flow</p>' + [
      ["Ordered by the platform", m.units_ordered], ["Dispatched by HUFT", m.units_dispatched], ["Received (GRN)", m.units_received],
    ].map(([label, v]) => '<div class="funnel-row"><span class="funnel-label">' + label + '</span><span class="funnel-bar"><span style="width:' +
      (100 * v / max).toFixed(1) + '%"></span></span><span class="funnel-num">' + whole(v) + "</span></div>").join("");
    const tbl = document.getElementById("supply-table");
    tbl.closest(".table-wrap").hidden = !covered.length;
    tbl.querySelector("tbody").innerHTML = covered.map((p) => {
      const r = noIndent(supplyPer[p]);
      return "<tr><td>" + logo(p) + p + "</td><td>" + whole(r.pos_raised) + "</td><td>" + whole(r.units_ordered) + "</td><td>" + whole(r.units_dispatched) +
        "</td><td>" + whole(r.units_received) + "</td><td>" + pct(r.grn_fill_rate_pct) + "</td><td>" + whole(r.units_lost) + "</td><td>" + one(r.avg_days_dispatch_to_grn) + "</td></tr>";
    }).join("");
    const inRange = state.supplyDates.filter((d) => (!filters.from || d >= filters.from) && (!filters.to || d <= filters.to));
    document.getElementById("supply-range").textContent = inRange.length
      ? "POs dated " + niceDate(inRange[0]) + " to " + niceDate(inRange[inRange.length - 1]) : "No POs in the picked dates";
  }

  // ---------- summary line ----------
  function summaryParts(filters) {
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
    parts.push(p.from === p.to ? niceDate(p.from) : niceDate(p.from) + " to " + niceDate(p.to));
    return parts;
  }
  function renderSummary(filters, parts) {
    const eff = effectiveCities().length;
    document.getElementById("filter-summary").innerHTML = '<span class="summary-label">Showing</span>' +
      parts.map((x) => '<span class="summary-chip">' + esc(x) + "</span>").join("") +
      '<span class="summary-note">' + eff + " of " + state.allCities.length + " cities in scope</span>";
    document.getElementById("mini-summary").textContent = parts.join("  ·  ");
    const pill = document.getElementById("mode-pill");
    pill.innerHTML = filters.platforms.length > 1 ? "Comparing " + filters.platforms.map((x) => logo(x, "pill-logo")).join("") + filters.platforms.length + " platforms"
      : filters.platforms.length === 1 ? logo(filters.platforms[0], "pill-logo") + filters.platforms[0] + " only" : "";
  }

  // ---------- render ----------
  function render() {
    const filters = currentFilters();
    const nothing = filters.platforms.length === 0 || (filters.cities && filters.cities.length === 0);
    document.getElementById("empty").hidden = !nothing;
    const top = M.topLine(state.records, filters);
    const perPlatform = filters.platforms.map((p) => ({ platform: p, m: M.topLine(state.records, Object.assign({}, filters, { platforms: [p] })) }));
    const allSales = M.topLine(state.records, Object.assign({}, filters, { platforms: state.platforms.slice() }));
    const supplyPer = {};
    filters.platforms.forEach((p) => {
      if (state.supplyPlatforms.includes(p)) supplyPer[p] = M.supplyTopLine(state.supply, Object.assign({}, filters, { platforms: [p] }));
    });
    const covered = filters.platforms.filter((p) => state.supplyPlatforms.includes(p));
    const supplyTop = M.supplyTopLine(state.supply, Object.assign({}, filters, { platforms: covered }));
    const regions = regionTotals(filters);
    const cityRows = M.cityTable(state.records, filters);
    const parts = summaryParts(filters);
    state.view = { filters, nothing, top, perPlatform, allSales, supplyPer, supplyTop, regions, cityRows, summaryParts: parts };

    const compare = filters.platforms.length > 1 ? perPlatform : null;
    const context = filters.platforms.length === 1 && !nothing ? { label: "all platforms", m: allSales } : null;
    const cards = document.getElementById("cards");
    cards.innerHTML = SALES_CARDS.map((d) => cardHtml(d, top[d.key], compare, context)).join("");
    animateValues(cards, top);
    const avail = document.getElementById("availability-cards");
    avail.innerHTML = AVAIL_CARDS.map((d) => cardHtml(d, top[d.key], compare, context)).join("");
    animateValues(avail, top);

    renderSummary(filters, parts);
    renderInsights(nothing ? [] : window.HUFTInsights.build({
      fmt: FMT, platforms: perPlatform, allTop: allSales, cities: cityRows, regions,
      supply: covered.map((p) => ({ platform: p, m: supplyPer[p] })),
    }));
    renderCharts(filters, perPlatform, regions, cityRows);
    renderCityTable(cityRows);
    renderSupply(filters, supplyPer, supplyTop);
  }

  // ---------- pop-ups ----------
  let lastFocus = null;
  function openModal(id) {
    lastFocus = document.activeElement;
    const m = document.getElementById(id);
    m.hidden = false;
    document.body.classList.add("no-scroll");
    const f = m.querySelector("button");
    if (f) f.focus();
  }
  function closeModal(id) {
    document.getElementById(id).hidden = true;
    if (document.querySelectorAll(".modal-backdrop:not([hidden])").length === 0) document.body.classList.remove("no-scroll");
    if (lastFocus) lastFocus.focus();
  }
  const openBlinkitModal = () => openModal("blinkit-modal");

  function breakdownRows(rows, fmt) {
    const vals = rows.map((r) => r.v).filter((v) => v != null);
    const max = Math.max.apply(null, vals.map(Math.abs).concat([0])) || 1;
    return rows.map((r) => '<div class="bd-row"><span class="bd-name">' + r.badge + esc(r.name) + '</span><span class="bd-bar"><span style="width:' +
      (r.v == null ? 0 : 100 * Math.abs(r.v) / max).toFixed(1) + "%;background:" + r.color + '"></span></span><span class="bd-val">' + fmt(r.v) + "</span></div>").join("");
  }

  function openMetricDetail(key) {
    const def = ALL_CARDS.find((d) => d.key === key);
    if (!def) return;
    const v = state.view, f = v.filters, fmt = FMT[def.fmt];
    const isSupply = !!def.supply;
    const plats = isSupply ? f.platforms.filter((p) => state.supplyPlatforms.includes(p)) : f.platforms;
    const metricFor = (filters) => (isSupply ? M.supplyTopLine(state.supply, filters) : M.topLine(state.records, filters))[key];
    const value = isSupply ? v.supplyTop[key] : v.top[key];

    const byPlatform = plats.map((p) => ({ name: p, badge: logo(p), color: PLATFORM_COLOR[p], v: metricFor(Object.assign({}, f, { platforms: [p] })) }));
    const byRegion = REGION_ORDER.filter((r) => state.picked.regions.has(r)).map((r) => ({
      name: r, badge: swatch(REGION_COLOR[r]), color: REGION_COLOR[r],
      v: metricFor(Object.assign(withCities(f, citiesInRegion(r)), { platforms: plats })),
    })).filter((r) => r.v != null && r.v !== 0);

    let cityRows;
    if (isSupply) {
      const byCity = new Map();
      M.applyFilters(state.supply, Object.assign({}, f, { platforms: plats })).forEach((r) => byCity.set(r.city, (byCity.get(r.city) || 0) + r.units_ordered));
      cityRows = Array.from(byCity.entries()).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([c]) => c);
    } else {
      cityRows = v.cityRows.slice(0, 8).map((c) => c.city);
    }
    const cityVals = cityRows.map((c) => ({ name: c, badge: swatch(REGION_COLOR[regionOf(c)]), color: REGION_COLOR[regionOf(c)],
      v: metricFor(Object.assign({}, f, { platforms: plats, cities: [c] })) }));

    document.getElementById("detail-body").innerHTML =
      '<div class="detail-head">' + icon(def.icon) + '<div><p class="detail-kicker">' + esc(v.summaryParts.join(" · ")) + '</p>' +
      '<h3 id="detail-title">' + def.label + (def.estimate ? ' <span class="tag">Estimate</span>' : "") + "</h3></div></div>" +
      '<p class="detail-value">' + fmt(value) + "</p>" +
      '<p class="detail-about">' + def.about + "</p>" +
      '<div class="detail-grid">' +
        (byPlatform.length > 1 ? '<div class="detail-block"><p class="detail-sub">By platform</p>' + breakdownRows(byPlatform, fmt) + "</div>" : "") +
        (byRegion.length > 1 ? '<div class="detail-block"><p class="detail-sub">By region</p>' + breakdownRows(byRegion, fmt) + "</div>" : "") +
        '<div class="detail-block detail-wide"><p class="detail-sub">' + (isSupply ? "Top warehouse cities by units ordered" : "Top cities by net sales") +
          '</p>' + (cityVals.length ? breakdownRows(cityVals, fmt) : '<p class="chart-empty">No cities in the picked filters.</p>') + "</div>" +
      "</div>" +
      (isSupply && f.platforms.includes("Blinkit") ? '<p class="detail-note">' + logo("Blinkit") + "Blinkit supply is coming in the next update, so it's not in these numbers.</p>" : "");
    openModal("detail-modal");
  }

  function openCityDetail(city) {
    const f = state.view.filters;
    const cf = Object.assign({}, f, { cities: [city] });
    const all = M.topLine(state.records, cf);
    const per = f.platforms.map((p) => ({ p, m: M.topLine(state.records, Object.assign({}, cf, { platforms: [p] })) })).filter((x) => x.m.units_sold > 0);
    const sup = f.platforms.filter((p) => state.supplyPlatforms.includes(p))
      .map((p) => ({ p, m: M.supplyTopLine(state.supply, Object.assign({}, cf, { platforms: [p] })) })).filter((x) => x.m.po_lines > 0);
    const row = state.view.cityRows.find((c) => c.city === city);
    const head = (cols) => "<tr><th>Platform</th>" + cols.map((c) => "<th>" + c + "</th>").join("") + "</tr>";
    document.getElementById("detail-body").innerHTML =
      '<div class="detail-head">' + icon("pin") + '<div><p class="detail-kicker">' + swatch(REGION_COLOR[regionOf(city)]) + esc(stateOf(city)) + " · " + regionOf(city) + " region</p>" +
      '<h3 id="detail-title">' + esc(city) + "</h3></div></div>" +
      '<div class="detail-stats">' +
        [["Net sales", money(all.net_sales)], ["Units sold", whole(all.units_sold)], ["Discount", pct(all.discount_pct)],
         ["ASP", money(all.asp)], ["Share of net sales", pct(row ? row.share_of_net_sales_pct : null)], ["Weighted OSA", pct(all.weighted_osa_pct)]]
          .map(([k, val]) => '<div><p class="stat-k">' + k + '</p><p class="stat-v">' + val + "</p></div>").join("") +
      "</div>" +
      (per.length ? '<p class="detail-sub">By platform</p><div class="table-wrap"><table class="mini-table">' +
        head(["Net sales", "Units", "Discount", "ASP", "OSA", "Listing"]) +
        per.map((x) => "<tr><td>" + logo(x.p) + x.p + "</td><td>" + money(x.m.net_sales) + "</td><td>" + whole(x.m.units_sold) + "</td><td>" + pct(x.m.discount_pct) +
          "</td><td>" + money(x.m.asp) + "</td><td>" + pct(x.m.weighted_osa_pct) + "</td><td>" + pct(x.m.ds_listing_pct) + "</td></tr>").join("") + "</table></div>" : "") +
      (sup.length ? '<p class="detail-sub">Supply into this city\'s warehouses</p><div class="table-wrap"><table class="mini-table">' +
        head(["POs", "Ordered", "Received", "Fill rate", "Days to GRN"]) +
        sup.map((x) => "<tr><td>" + logo(x.p) + x.p + "</td><td>" + whole(x.m.pos_raised) + "</td><td>" + whole(x.m.units_ordered) + "</td><td>" + whole(x.m.units_received) +
          "</td><td>" + pct(x.m.grn_fill_rate_pct) + "</td><td>" + one(x.m.avg_days_dispatch_to_grn) + "</td></tr>").join("") + "</table></div>" : "");
    openModal("detail-modal");
  }

  function wireClicks() {
    const onCard = (e) => {
      const card = e.target.closest(".card.clickable");
      if (!card) return;
      if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
      if (e.type === "keydown") e.preventDefault();
      openMetricDetail(card.dataset.card);
    };
    ["cards", "availability-cards", "supply-cards"].forEach((id) => {
      const el = document.getElementById(id);
      el.addEventListener("click", onCard);
      el.addEventListener("keydown", onCard);
    });
    const tbody = document.querySelector("#city-table tbody");
    const onRow = (e) => {
      const tr = e.target.closest("tr.clickable");
      if (!tr) return;
      if (e.type === "keydown" && e.key !== "Enter") return;
      openCityDetail(tr.dataset.city);
    };
    tbody.addEventListener("click", onRow);
    tbody.addEventListener("keydown", onRow);
    const ins = document.getElementById("insights");
    const onIns = (e) => {
      const el = e.target.closest(".insight.clickable");
      if (!el) return;
      if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
      if (e.type === "keydown") e.preventDefault();
      runInsightAction(state.view.insights[+el.dataset.i]);
    };
    ins.addEventListener("click", onIns);
    ins.addEventListener("keydown", onIns);

    document.getElementById("detail-close").addEventListener("click", () => closeModal("detail-modal"));
    document.getElementById("modal-ok").addEventListener("click", () => closeModal("blinkit-modal"));
    ["detail-modal", "blinkit-modal"].forEach((id) =>
      document.getElementById(id).addEventListener("click", (e) => { if (e.target.id === id) closeModal(id); }));
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      ["detail-modal", "blinkit-modal"].forEach((id) => { if (!document.getElementById(id).hidden) closeModal(id); });
    });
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

    setupCalendar();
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
    wireClicks();

    document.getElementById("reset").addEventListener("click", () => {
      selectEverything();
      cal.set(p.from, p.to);
      renderPlatformChips();
      stateMulti.clearSearch(); cityMulti.clearSearch();
      refreshLocation();
      state.showAllCities = false;
      render();
      toast("Filters reset. Showing everything.");
    });
    document.getElementById("city-more").addEventListener("click", () => { state.showAllCities = !state.showAllCities; render(); });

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
    window.HUFT_FIRST_RENDER_MS = performance.now();
    window.HUFT_RENDER = render;
    window.HUFT_STATE = state;
    window.HUFT_FILTERS = currentFilters;
  }

  start();
})();
