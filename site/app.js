// Page 1: filters, cards, insights, charts, tables, pop-ups. Every number comes from the API
// (site/api.js, /api/v1/home/...): one call per widget, so one that fails never blanks the page.
(function () {
  "use strict";
  const API = window.HUFTApi;
  const CITY_ROWS_SHOWN = 25;
  const PLATFORM_ORDER = ["Blinkit", "Zepto", "Instamart"];
  // Bar colours checked for colour blindness (dataviz validator). Logos carry identity.
  const PLATFORM_COLOR = { Blinkit: "#0f8a5f", Zepto: "#6b3fd4", Instamart: "#e5487f" };
  const PLATFORM_LOGO = { Blinkit: "img/blinkit.png", Zepto: "img/zepto.png", Instamart: "img/instamart.png" };
  const REGION_ORDER = ["North", "South", "East", "West", "Other"];
  // Checked with the validator (all pairs pass; always shown with the region name).
  const REGION_COLOR = { North: "#2a78d6", South: "#d3622a", East: "#1b9e8f", West: "#a93fb0", Other: "#8f8f8a" };

  const state = {
    supplyPlatforms: [],
    salesDates: [], supplyDates: [], dates: [],
    platforms: [], geo: {}, allCities: [], allStates: [], allRegions: [],
    picked: { platforms: new Set(), regions: new Set(), states: new Set(), cities: new Set(), from: null, to: null,
      brands: new Set(), categories: new Set(), variants: new Set() },
    products: [],       // variant list (products.json), biggest net sales first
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
    empty: '<path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M4 4l16 16"/>',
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
  // ---------- product helpers (brand > category > variant) ----------
  // Each list offers only what the lists above it allow, like Region > State > City.
  // Variant ticks are kept as text (checkbox values); the filter turns them into numbers.
  const uniq = (list) => Array.from(new Set(list));
  const liveProducts = () => state.products.filter((x) => state.picked.platforms.has(x.platform));
  const visibleBrands = () => uniq(liveProducts().map((x) => x.brand));
  const visibleCategories = () => uniq(liveProducts().filter((x) => state.picked.brands.has(x.brand)).map((x) => x.category));
  const visibleVariants = () => liveProducts().filter((x) => state.picked.brands.has(x.brand) && state.picked.categories.has(x.category));
  const pickedVariants = () => visibleVariants().filter((x) => state.picked.variants.has(String(x.product)));

  function productFilter() {
    const live = liveProducts(), eff = pickedVariants();
    if (eff.length === live.length) return { products: null };     // everything ticked: no product filter
    const p = state.picked;
    const vb = visibleBrands(), vc = visibleCategories();
    return {
      products: eff.map((x) => x.product),
      brands: vb.every((b) => p.brands.has(b)) ? null : vb.filter((b) => p.brands.has(b)),
      categories: vc.every((c) => p.categories.has(c)) ? null : vc.filter((c) => p.categories.has(c)),
    };
  }

  // Plain words for what the product filter shows. Names only for what is narrowed; variants
  // only when variants are picked. More than 3 names become a count.
  function productPieces() {
    const p = state.picked;
    const vb = visibleBrands(), vc = visibleCategories(), vv = visibleVariants();
    const b = vb.filter((x) => p.brands.has(x)), c = vc.filter((x) => p.categories.has(x)), v = vv.filter((x) => p.variants.has(String(x.product)));
    const pieces = [];
    const names = (list, one, many) => (list.length > 3 ? list.length + " " + many : (list.length === 1 ? one : many) + " " + andList(list));
    if (b.length && b.length !== vb.length) pieces.push(names(b, "brand", "brands"));
    if (c.length && c.length !== vc.length) pieces.push(names(c, "category", "categories"));
    if (v.length && v.length !== vv.length) pieces.push(v.length === 1 ? "variant " + v[0].variant + " " + v[0].size : v.length + " variants");
    return pieces;
  }
  const andList = (list) => (list.length <= 1 ? list.join("") : list.slice(0, -1).join(", ") + " and " + list[list.length - 1]);

  function currentFilters() {
    const eff = effectiveCities();
    const p = state.picked;
    return Object.assign({
      platforms: PLATFORM_ORDER.filter((x) => p.platforms.has(x)),
      cities: eff.length === state.allCities.length ? null : eff,
      from: p.from,
      to: p.to,
    }, productFilter());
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
      // Other pages draw their own numbers: there, only warn when nothing is picked.
      const onHome = !window.HUFT_NAV || window.HUFT_NAV.current() === "home";
      if (v && !v.nothing && !onHome) return;
      if (!v || v.nothing) { toast("Nothing picked. Pick a platform, a location and a product.", "warn"); return; }
      // The net sales come with the cards' answer; say nothing if that call failed or was overtaken.
      Promise.resolve(v.calls && v.calls.cards).then((d) => {
        if (d && state.view === v) toast("Showing " + v.summaryParts.slice(0, -1).concat(v.productPieces).join(" · ") + " · " + money(d.top.net_sales) + " net sales");
      });
    }, 350);
  }

  // ---------- filter controls ----------
  // ---------- dates: one picker for Home and Trends ----------
  // The quick picks all end on the last sales date and never start before the first one.
  const SHORT_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dayMon = (iso) => +iso.slice(8, 10) + " " + SHORT_MON[+iso.slice(5, 7) - 1];
  // "1 Oct to 29 Dec 2026", "1 to 29 Dec 2026", "29 Dec 2026". year false: leave the year out.
  function rangeText(from, to, year) {
    const y = year === false ? "" : " " + to.slice(0, 4);
    if (from === to) return dayMon(from) + y;
    if (from.slice(0, 4) !== to.slice(0, 4)) return dayMon(from) + " " + from.slice(0, 4) + " to " + dayMon(to) + (year === false ? " " + to.slice(0, 4) : y);
    if (from.slice(0, 7) === to.slice(0, 7)) return +from.slice(8, 10) + " to " + dayMon(to) + y;
    return dayMon(from) + " to " + dayMon(to) + y;
  }
  const isoMinus = (d, n) => { const x = new Date(Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10) - n)); return x.toISOString().slice(0, 10); };
  const dayCount = (a, b) => Math.round((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 86400000) + 1;
  // Each page opens on its own dates (Nikhil, 28 Dec 2026): Home on the latest week, Trends on the
  // latest month (site/look.js). Once you pick dates yourself, both pages keep your pick.
  const LOOK = window.HUFTLook;
  function pageDates(page) {
    const d = page === "trends" ? LOOK.latestMonth(state.salesDates) : LOOK.latestWeek(state.salesDates);
    return d || { from: state.salesDates[state.salesDates.length - 1], to: state.salesDates[state.salesDates.length - 1] };
  }
  const currentPage = () => (window.HUFT_NAV && window.HUFT_NAV.current()) || "home";
  function datePresets() {
    const sd = state.salesDates, first = sd[0], last = sd[sd.length - 1];
    const back = (n) => { const f = isoMinus(last, n - 1); return f < first ? first : f; };
    const monthStart = last.slice(0, 7) + "-01";
    const prevEnd = isoMinus(monthStart, 1), prevStart = prevEnd.slice(0, 7) + "-01";
    const list = [
      { id: "day", label: "Latest day", from: last, to: last },
      { id: "7d", label: "Last 7 days", from: back(7), to: last },
      { id: "14d", label: "Last 14 days", from: back(14), to: last },
      { id: "30d", label: "Last 30 days", from: back(30), to: last },
      { id: "90d", label: "Last 90 days", from: back(90), to: last },
      { id: "month", label: "This month", from: monthStart < first ? first : monthStart, to: last },
      { id: "lastmonth", label: "Last month", from: prevStart < first ? first : prevStart, to: prevEnd },
      { id: "all", label: "All dates", from: first, to: last },
    ];
    return list.filter((p) => p.from <= p.to && p.to >= first).map((p) => Object.assign(p, { note: rangeText(p.from, p.to, false) }));
  }
  // The line over the filters: which dates every number on the page covers. Trends adds what they
  // are compared with (HUFT_DATE_COMPARE); Home has no comparison, so that part stays empty there.
  function renderDateLine() {
    const p = state.picked;
    if (!p.from) return;
    const n = dayCount(p.from, p.to);
    document.getElementById("date-shown").textContent = "Showing " + rangeText(p.from, p.to) + ", " + n + (n === 1 ? " day." : " days.");
  }
  function setDates(from, to) {
    state.datesByHand = true;
    state.picked.from = from; state.picked.to = to;
    if (cal) cal.set(from, to);
    render();
  }

  let cal;
  function setupCalendar() {
    const min = state.dates[0], max = state.dates[state.dates.length - 1];
    cal = window.HUFTCalendar.create(document.getElementById("date-range"), {
      min, max, from: state.picked.from, to: state.picked.to,
      salesDates: state.salesDates, poDates: state.supplyDates, presets: datePresets(),
      foot: "Data covers " + rangeText(state.salesDates[0], state.salesDates[state.salesDates.length - 1]) + ". These dates apply on Home and Trends.",
      onChange: (from, to) => { state.datesByHand = true; state.picked.from = from; state.picked.to = to; render(); filterToast(); },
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
    refreshProductLists();   // the product lists only offer variants on the picked platforms
  }
  function refreshProductLists() {
    if (brandMulti) { brandMulti.refresh(); categoryMulti.refresh(); variantMulti.refresh(); }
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

  // Trends' Cities that moved: one city only, or back to every city when it is the only one.
  function setOnlyCity(name) {
    const p = state.picked;
    if (state.allCities.indexOf(name) < 0) return;
    const already = p.cities.size === 1 && p.cities.has(name);
    p.cities.clear();
    if (already) state.allCities.forEach((c) => { p.regions.add(regionOf(c)); p.states.add(stateOf(c)); p.cities.add(c); });
    else { p.regions.add(regionOf(name)); p.states.add(stateOf(name)); p.cities.add(name); }
    refreshLocation();
    render();
    toast(already ? "Back to all cities" : "Showing " + name + " only. Click it again to see all cities.");
  }

  function wireChips() {
    document.getElementById("platform-chips").addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      const p = state.picked.platforms;
      const v = b.dataset.v;
      if (v === "__all") state.platforms.forEach((x) => p.add(x));
      else if (p.has(v)) p.delete(v);
      else p.add(v);
      renderPlatformChips();
      render();
      filterToast();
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
  // Options are text, or { v: value, label: short name, html: what the row shows, search: text to match }.
  function buildMulti(rootId, getOptions, pickedSet, noun, onToggle, noneText) {
    const root = document.getElementById(rootId);
    const box = root.querySelector(".multi-options");
    const label = root.querySelector(".multi-label");
    const search = root.querySelector(".multi-search");
    const norm = (x) => (typeof x === "string" ? { v: x, label: x, html: esc(x), search: x } : x);

    function refresh() {
      const options = getOptions().map(norm);
      const q = search.value.trim().toLowerCase();
      const keep = box.scrollTop;
      box.innerHTML = options.length
        ? options.map((o) =>
            '<label class="multi-option" data-s="' + esc(o.search.toLowerCase()) + '"' + (q && !o.search.toLowerCase().includes(q) ? " hidden" : "") + ">" +
            '<input type="checkbox" value="' + esc(o.v) + '"' + (pickedSet.has(o.v) ? " checked" : "") + "> " + o.html + "</label>").join("")
        : '<p class="multi-none">' + (noneText || "Nothing in the picked regions") + "</p>";
      box.scrollTop = keep;
      const on = options.filter((o) => pickedSet.has(o.v));
      if (on.length === options.length) label.textContent = "All " + noun;
      else if (on.length === 0) label.textContent = "None picked";
      else if (on.length <= 2) label.textContent = on.map((o) => o.label).join(", ");
      else label.textContent = on.length + " " + noun;
      root.classList.toggle("narrowed", on.length !== options.length);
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
      box.querySelectorAll(".multi-option").forEach((r) => { r.hidden = q !== "" && !r.dataset.s.includes(q); });
    });
    return { refresh, clearSearch: () => { search.value = ""; } };
  }
  let stateMulti, cityMulti, brandMulti, categoryMulti, variantMulti;

  // Ticking a brand brings back its categories and variants; ticking a category brings back
  // its variants (the same way ticking a state brings back its cities).
  function buildProductMultis() {
    const p = state.picked;
    const I = window.HUFT_ICONS;
    brandMulti = buildMulti("brand-filter", visibleBrands, p.brands, "brands", (b, on) => {
      if (on) liveProducts().filter((x) => x.brand === b).forEach((x) => { p.categories.add(x.category); p.variants.add(String(x.product)); });
      categoryMulti.refresh(); variantMulti.refresh();
    }, "No brands on the picked platforms");
    categoryMulti = buildMulti("category-filter", () => visibleCategories().map((c) => ({
      v: c, label: c, search: c, html: (I ? I.categoryIcon(c) : "") + '<span class="opt-name">' + esc(c) + "</span>",
    })), p.categories, "categories", (c, on) => {
      if (on) liveProducts().filter((x) => x.category === c && p.brands.has(x.brand)).forEach((x) => p.variants.add(String(x.product)));
      variantMulti.refresh();
    }, "No categories in the picked brands");
    variantMulti = buildMulti("variant-filter", () => visibleVariants().map((x) => ({
      v: String(x.product), label: x.variant + " " + x.size, search: x.variant + " " + x.size + " " + x.platform + " " + x.category,
      html: logo(x.platform, "opt-logo") + '<span class="opt-name">' + esc(x.variant) + '</span><span class="opt-note">' + esc(x.size) + "</span>",
    })), p.variants, "variants", null, "No variants in the picked brands and categories");
    refreshProductLists();
  }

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
  // split: "share" = a total that adds up across platforms, shown as each platform's % of it
  //        (number on hover); "own" = a rate, shown as each platform's own value.
  // unit:  words written after the number, so counts say what they count.
  const SALES_CARDS = [
    { key: "gmv_mrp", label: "GMV at MRP", fmt: "money", icon: "tag", hint: "Value at full price", sum: true, split: "share",
      about: "Sum of offtake at MRP. What the sales would be worth at full price, and the base for discount %." },
    { key: "net_sales", label: "Net sales", fmt: "money", icon: "rupee", hint: "What customers paid", sum: true, split: "share",
      about: "Sum of offtake at selling price. The money customers actually paid." },
    { key: "units_sold", label: "Units sold", fmt: "whole", unit: "units sold", icon: "box", hint: "All HUFT units", sum: true, split: "share",
      about: "Sum of offtake quantity. Volume, whatever the price." },
    { key: "discount_pct", label: "Discount", fmt: "pct", icon: "percent", hint: "1 minus net sales over GMV", split: "own",
      about: "1 minus net sales over GMV at MRP, worked out from totals, never by averaging platforms." },
    { key: "aov", label: "AOV", fmt: "money", icon: "receipt", hint: "Net sales per selling city", split: "own",
      about: "Net sales over cities where HUFT sold." },
    { key: "atq", label: "ATQ", fmt: "one", unit: "units per city", icon: "layers", hint: "Units sold per selling city", split: "own",
      about: "Units sold over cities where HUFT sold." },
    { key: "platform_mix", label: "Platform mix", fmt: "pct", icon: "pie", hint: "Where HUFT units sell, % of units sold", split: "own", mixCard: true,
      caption: "Split by platform, % of units sold",
      about: "Each platform's share of HUFT units sold in the picked filters. With one platform picked, its share of HUFT units across all platforms." },
    { key: "contribution_pct", label: "HUFT share of category sales", fmt: "pct", icon: "chart", hint: "HUFT net sales over pet category sales", split: "own", flagAbove: 25,
      about: "HUFT net sales over Gobble Cube's pet category sales (its category size) on the same platform, city and date, for every city and category where the picked HUFT products are listed, as in the Excel. Values flagged Check look high against the other platforms; Gobble Cube's category size may be under-counted there." },
  ];
  const AVAIL_CARDS = [
    { key: "out_of_stock_pct", label: "Out-of-stock rate", fmt: "pct", icon: "empty", hint: "100% minus weighted OSA, on 1 Oct", split: "own", isNew: true, lowerBetter: true,
      about: "100% minus Gobble Cube's weighted OSA. With one day of data this is the share of shelf time HUFT products were out of stock, weighted by units sold. When more days arrive it can count the days out of stock." },
    { key: "weighted_osa_pct", label: "Weighted OSA", fmt: "pct", icon: "shelf", hint: "Shelf availability, weighted by units sold", split: "own",
      about: "Gobble Cube's weighted on-shelf availability, weighted by units sold, rows with a value only." },
    { key: "ds_listing_pct", label: "Dark store listing", fmt: "pct", icon: "store", hint: "Average share of dark stores listing HUFT", split: "own",
      about: "Average of Gobble Cube's dark store listing over every city and product with a value." },
  ];
  const SUPPLY_CARDS = [
    { key: "pos_raised", label: "POs raised", fmt: "whole", unit: "POs", icon: "file", hint: "By the platform", sum: true, supply: true, split: "share",
      about: "Distinct platform POs to HUFT in the picked dates and warehouse cities." },
    { key: "units_ordered", label: "Units ordered", fmt: "whole", unit: "units ordered", icon: "cart", hint: "By the platform", sum: true, supply: true, split: "share",
      about: "Units the platform ordered on its POs." },
    { key: "units_received", label: "Units received (GRN)", fmt: "whole", unit: "units received", icon: "check", hint: "At the platform warehouse", sum: true, supply: true, split: "share",
      about: "Units the platform warehouse received (GRN), from the platform PO file." },
    { key: "grn_fill_rate_pct", label: "GRN fill rate", fmt: "pct", icon: "gauge", hint: "Received over ordered, closed POs", supply: true, split: "own",
      about: "Units received over units ordered, closed POs only (received, cancelled by the platform or expired)." },
    { key: "units_lost", label: "Units lost", fmt: "whole", unit: "units lost", icon: "alert", hint: "Ordered, not received, closed POs", sum: true, supply: true, split: "share",
      about: "Units ordered minus units received, on closed POs." },
    { key: "avg_days_dispatch_to_grn", label: "Days, dispatch to GRN", fmt: "one", unit: "days", icon: "clock", hint: "HUFT invoice date to GRN date", supply: true, split: "own",
      about: "GRN date minus HUFT invoice date, averaged over every line that has both dates, 0 days too (as in the Excel)." },
  ];
  // Stock in hand (27 Dec 2026): each platform's stock file for the last day on or before the end date.
  const STOCK_CARDS = [
    { key: "stock_units", label: "Stock in hand", fmt: "whole", unit: "units", icon: "box", hint: "At the platform warehouses", sum: true, supply: true, stock: true, split: "share",
      about: "Units in stock at the platform warehouses, from each platform's stock file for the last day on or before the picked end date. Blinkit sends no stock file yet, so Blinkit stock is test data." },
    { key: "days_of_cover", label: "Days of cover", fmt: "one", unit: "days", icon: "clock", hint: "Stock over units sold a day, last 7 days", supply: true, stock: true, split: "own",
      about: "Stock in hand over the average units sold a day in the 7 days up to the stock day, on the same platform and in the cities that hold the stock." },
    { key: "oos_lines_pct", label: "Out-of-stock lines", fmt: "pct", icon: "empty", hint: "Warehouse and product lines with no stock", supply: true, stock: true, split: "own", lowerBetter: true,
      about: "Share of warehouse and product lines in the stock files that have no stock. Zepto's file is by city, so a Zepto line is a city and product." },
    { key: "open_po_units", label: "Units on open POs", fmt: "whole", unit: "units", icon: "cart", hint: "Ordered, not yet received", sum: true, supply: true, stock: true, split: "share",
      about: "Units on POs that are still open, from the stock files. Zepto's stock file has no open PO column, so Zepto shows 0 here." },
  ];
  const ALL_CARDS = SALES_CARDS.concat(AVAIL_CARDS, SUPPLY_CARDS, STOCK_CARDS);
  // Cards with a trend line (look A) or a ring or bars (look C) under the number. Stock is one day's
  // file, so it has no line. Sales and availability lines come from /home/sparks, supply's too.
  const TREND_GROUP = {};
  SALES_CARDS.concat(AVAIL_CARDS).forEach((d) => { TREND_GROUP[d.key] = d.key in { out_of_stock_pct: 1, weighted_osa_pct: 1, ds_listing_pct: 1 } ? "avail" : "sales"; });
  SUPPLY_CARDS.forEach((d) => { TREND_GROUP[d.key] = "supply"; });
  // Which way is better, for the colour of the change chip. Neutral: up is neither good nor bad.
  const LOWER_BETTER = { out_of_stock_pct: 1, units_lost: 1, avg_days_dispatch_to_grn: 1, oos_lines_pct: 1 };
  const NEUTRAL = { discount_pct: 1, platform_mix: 1 };
  // Look C: a ring for a share out of 100, small bars for everything else.
  const RING = { discount_pct: 1, platform_mix: 1, contribution_pct: 1, out_of_stock_pct: 1, weighted_osa_pct: 1, ds_listing_pct: 1, grn_fill_rate_pct: 1 };
  // Trends (site/trends.js) reuses Home's labels, formats and colours.
  window.HUFT_UI = { FMT, PLATFORM_COLOR, SALES_CARDS, AVAIL_CARDS, SUPPLY_CARDS, STOCK_CARDS, niceDate };
  // Kept as a hook for per-value card changes. The client confirmed every number, so no card carries an extra tag.
  function cardDef(def) {
    return def;
  }
  const UNIT_OF = { units_sold: "units sold", units_ordered: "units ordered", units_received: "units received", units_lost: "units lost",
    units_dispatched: "units dispatched", pos_raised: "POs", stock_units: "units", open_po_units: "units", days_of_cover: "days", cities_where_sold: "cities", atq: "units per city", avg_days_dispatch_to_grn: "days" };
  const withUnit = (key, text) => (UNIT_OF[key] && text !== dash ? text + " " + UNIT_OF[key] : text);

  // Compare rows under a card: shares of the total, or each platform's own value.
  function cmpRows(def, compare, fmt) {
    const vals = compare.map((c) => c.m[def.key]);
    const total = vals.reduce((s, v) => s + (v > 0 ? v : 0), 0);
    const shown = compare.map((c, i) => (def.split === "share" ? (total ? 100 * (vals[i] || 0) / total : null) : vals[i]));
    const max = Math.max.apply(null, shown.filter((v) => v != null).map(Math.abs).concat([0])) || 1;
    const caption = def.caption || (def.split === "share" ? "Split by platform, % of total" : "Each platform's own value");
    return '<div class="cmp"><p class="cmp-cap">' + caption + "</p>" + compare.map((c, i) => {
      const v = shown[i];
      const w = v == null ? 0 : (100 * Math.abs(v) / max);
      const text = def.split === "share" ? pct(v) : fmt(v);
      const title = def.split === "share" ? c.platform + ": " + withUnit(def.key, fmt(vals[i])) : "";
      const flag = def.flagAbove != null && vals[i] > def.flagAbove ? ' <span class="flag">Check</span>' : "";
      return '<div class="cmp-row"' + (title ? ' title="' + esc(title) + '"' : "") + '><span class="cmp-name">' + logo(c.platform) + c.platform +
        '</span><span class="cmp-bar"><span style="width:' + w.toFixed(1) + "%;background:" + PLATFORM_COLOR[c.platform] + '"></span></span>' +
        '<span class="cmp-val">' + text + flag + "</span></div>";
    }).join("") + "</div>";
  }

  function cardHtml(def, value, compare, context, unitOverride) {
    const fmt = FMT[def.fmt];
    let extra = "";
    if (compare && compare.length > 1) {
      extra = cmpRows(def, compare, fmt);
    } else if (context && !def.mixCard) {
      const base = context.m[def.key];
      if (def.sum && base) extra = '<p class="ctx">' + pct(100 * value / base) + " of " + context.label + "</p>";
      else extra = '<p class="ctx">' + context.label + ": " + withUnit(def.key, fmt(base)) + "</p>";
    }
    const unit = unitOverride != null ? unitOverride : def.unit;
    const flagged = def.flagAbove != null && compare && compare.some((c) => c.m[def.key] > def.flagAbove);
    return '<article class="card clickable" role="button" tabindex="0" data-card="' + def.key + '" aria-label="' + def.label + ', ' + fmt(value) + (unit ? " " + unit : "") + '. Show details">' +
      '<div class="card-top">' + icon(def.icon) + '<p class="card-label">' + def.label +
      (def.isNew ? ' <span class="tag tag-new">New</span>' : "") +
      '</p><span class="card-more" aria-hidden="true">Details →</span></div>' +
      '<p class="card-value"><span class="num" data-key="' + def.key + '" data-fmt="' + def.fmt + '">' + fmt(value) + "</span>" +
      (unit && value != null ? ' <span class="card-unit">' + unit + "</span>" : "") + "</p>" +
      (TREND_GROUP[def.key] ? '<div class="card-trend" data-trend="' + def.key + '"></div>' : "") +
      '<p class="card-hint">' + def.hint + (flagged ? ' · <span class="flag">Check</span> marks a value to confirm' : "") + "</p>" + extra + "</article>";
  }

  // Count numbers up from what was shown before.
  function animateValues(container, values) {
    container.querySelectorAll(".card-value .num").forEach((el) => {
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

  // ---------- charts (one widget each) ----------
  function drawPlatformChart(d) {
    const rows = d.rows;
    const total = rows.reduce((s, p) => s + p.m.net_sales, 0);
    const onlyPlat = state.picked.platforms.size === 1;
    hbars("chart-platform", rows.map((p) => ({
      label: p.platform, value: p.m.net_sales, color: PLATFORM_COLOR[p.platform], badge: logo(p.platform), active: onlyPlat,
      text: '<b class="pct-main">' + pct(total ? 100 * p.m.net_sales / total : null) + '</b> <span class="muted">' + money(p.m.net_sales) + "</span>",
      tip: tipRows(logo(p.platform) + p.platform, [["Net sales", money(p.m.net_sales)], ["Units sold", withUnit("units_sold", whole(p.m.units_sold))],
        ["Discount", pct(p.m.discount_pct)], ["Cities where sold", whole(p.m.cities_where_sold)]],
        onlyPlat ? "Click to see all platforms" : "Click to show " + p.platform + " only"),
    })), (x) => setOnlyPlatform(x.label));
  }
  function drawRegionChart(d) {
    const regions = d.rows;
    state.view.regions = regions;
    const rTotal = regions.reduce((s, r) => s + r.net, 0);
    const onlyRegion = state.picked.regions.size === 1;
    hbars("chart-region", regions.map((r) => ({
      label: r.region, value: r.net, color: REGION_COLOR[r.region], badge: swatch(REGION_COLOR[r.region]), active: onlyRegion,
      text: '<b class="pct-main">' + pct(rTotal ? 100 * r.net / rTotal : null) + '</b> <span class="muted">' + money(r.net) + "</span>",
      tip: tipRows(r.region, [["Net sales", money(r.net)], ["Units sold", withUnit("units_sold", whole(r.units))], ["Cities where sold", whole(r.cities)]],
        onlyRegion ? "Click to see all regions" : "Click to show " + r.region + " only"),
    })), (x) => setOnlyRegion(x.label));
  }
  function drawTopCities(d) {
    hbars("chart-cities", d.rows.map((c) => ({
      label: c.city, value: c.net_sales, color: REGION_COLOR[regionOf(c.city)], badge: swatch(REGION_COLOR[regionOf(c.city)]),
      text: '<b class="pct-main">' + pct(c.share_of_net_sales_pct) + '</b> <span class="muted">' + money(c.net_sales) + "</span>",
      tip: tipRows(esc(c.city), [["State", esc(stateOf(c.city))], ["Net sales", money(c.net_sales)], ["Share of net sales", pct(c.share_of_net_sales_pct)],
        ["Units sold", withUnit("units_sold", whole(c.units_sold))], ["Platforms", c.platforms.join(", ")]], "Click for this city's detail"),
    })), (x) => openCityDetail(x.label));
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
      "</td><td>" + pct(m.discount_pct) + "</td><td>" + pct(m.units_without_discount_pct) + "</td><td>" + money(m.asp) +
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
    else if (a.type === "supply") { openTab("supply", true); toast("Supply detail"); }
  }

  // ---------- detail tabs ----------
  const TABS = ["sales", "availability", "supply"];
  function openTab(name, scroll) {
    TABS.forEach((t) => {
      const b = document.getElementById("tab-" + t);
      const on = t === name;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
      document.getElementById("panel-" + t).hidden = !on;
    });
    // The card row whose detail is open says so.
    document.querySelectorAll(".band-link[data-go]").forEach((a) => {
      const on = a.dataset.go === name;
      a.classList.toggle("active", on);
      a.textContent = on ? "Showing below ↓" : a.dataset.label;
    });
    if (scroll) document.getElementById("detail").scrollIntoView({ behavior: "smooth" });
  }

  // ---------- availability detail ----------
  const OOS_ROWS_SHOWN = 15;
  const OOS_MIN_UNITS = 20;
  function drawAvailPlatforms(d) {
    const onlyPlat = state.picked.platforms.size === 1;
    const plats = d.rows.filter((p) => p.m.out_of_stock_pct != null).sort((a, b) => b.m.out_of_stock_pct - a.m.out_of_stock_pct);
    hbars("chart-oos-platform", plats.map((p) => ({
      label: p.platform, value: p.m.out_of_stock_pct, color: PLATFORM_COLOR[p.platform], badge: logo(p.platform), active: onlyPlat,
      text: '<b class="pct-main">' + pct(p.m.out_of_stock_pct) + "</b>",
      tip: tipRows(logo(p.platform) + p.platform, [["Out-of-stock rate", pct(p.m.out_of_stock_pct)], ["Weighted OSA", pct(p.m.weighted_osa_pct)],
        ["Dark store listing", pct(p.m.ds_listing_pct)]], onlyPlat ? "Click to see all platforms" : "Click to show " + p.platform + " only"),
    })), (x) => setOnlyPlatform(x.label));
    hbars("chart-listing-platform", d.rows.filter((p) => p.m.ds_listing_pct != null).sort((a, b) => b.m.ds_listing_pct - a.m.ds_listing_pct).map((p) => ({
      label: p.platform, value: p.m.ds_listing_pct, color: PLATFORM_COLOR[p.platform], badge: logo(p.platform), active: onlyPlat,
      text: '<b class="pct-main">' + pct(p.m.ds_listing_pct) + "</b>",
      tip: tipRows(logo(p.platform) + p.platform, [["Dark store listing", pct(p.m.ds_listing_pct)]], onlyPlat ? "Click to see all platforms" : "Click to show " + p.platform + " only"),
    })), (x) => setOnlyPlatform(x.label));
  }
  function drawOosRegions(d) {
    const onlyRegion = state.picked.regions.size === 1;
    hbars("chart-oos-region", d.rows.map((x) => ({
      label: x.region, value: x.m.out_of_stock_pct, color: REGION_COLOR[x.region], badge: swatch(REGION_COLOR[x.region]), active: onlyRegion,
      text: '<b class="pct-main">' + pct(x.m.out_of_stock_pct) + "</b>",
      tip: tipRows(x.region, [["Out-of-stock rate", pct(x.m.out_of_stock_pct)], ["Weighted OSA", pct(x.m.weighted_osa_pct)],
        ["Units sold", withUnit("units_sold", whole(x.m.units_sold))]], onlyRegion ? "Click to see all regions" : "Click to show " + x.region + " only"),
    })), (x) => setOnlyRegion(x.label));
  }
  // Cities with at least 20 units sold (the server's rule): tiny cities with 1 or 2 units swing to 100% and hide the real gaps.
  function drawOosTable(d) {
    state.oosRows = d.rows;
    const rows = d.rows;
    const shown = state.showAllOos ? rows : rows.slice(0, OOS_ROWS_SHOWN);
    const maxOos = rows.length ? rows[0].out_of_stock_pct : 0;
    document.querySelector("#oos-table tbody").innerHTML = shown.map((m, i) =>
      '<tr class="clickable" tabindex="0" data-city="' + esc(m.city) + '"><td>' + (i + 1) + "</td><td>" + esc(m.city) + "</td><td>" +
      swatch(REGION_COLOR[regionOf(m.city)]) + regionOf(m.city) + "</td><td>" +
      m.platforms.map((p) => '<img class="plogo" src="' + PLATFORM_LOGO[p] + '" alt="' + p + '" title="' + p + '">').join("") +
      '</td><td><div class="bar-cell"><span class="bar bar-warn"><span style="width:' + (maxOos ? 100 * m.out_of_stock_pct / maxOos : 0).toFixed(1) +
      '%"></span></span><span class="bar-num">' + pct(m.out_of_stock_pct) + "</span></div></td><td>" + pct(m.weighted_osa_pct) + "</td><td>" + pct(m.ds_listing_pct) +
      "</td><td>" + whole(m.units_sold) + "</td><td>" + money(m.net_sales) + "</td></tr>").join("");
    document.getElementById("oos-count").textContent = rows.length + " cities with " + d.min_units + "+ units sold · click a row for detail";
    const more = document.getElementById("oos-more");
    more.hidden = rows.length <= OOS_ROWS_SHOWN;
    more.textContent = state.showAllOos ? "Show top " + OOS_ROWS_SHOWN : "Show all " + rows.length + " cities";
  }

  // ---------- supply ----------
  function drawSupply(d) {
    const covered = d.covered, supplyTop = d.top;
    state.view.supplyTop = supplyTop;
    const supplyPer = {};
    d.per_platform.forEach((x) => { supplyPer[x.platform] = x.m; });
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
      (100 * v / max).toFixed(1) + '%"></span></span><span class="funnel-num">' + whole(v) + " units</span></div>").join("") +
      '<p class="funnel-note">Received is ' + pct(m.units_ordered ? 100 * m.units_received / m.units_ordered : null) + " of ordered. Dispatch is recorded only for POs dated 13 to 26 Oct.</p>";

    const tbl = document.getElementById("supply-table");
    tbl.closest(".table-wrap").hidden = !covered.length;
    tbl.querySelector("tbody").innerHTML = covered.map((p) => {
      const r = noIndent(supplyPer[p]);
      return "<tr><td>" + logo(p) + p + "</td><td>" + whole(r.pos_raised) + "</td><td>" + whole(r.units_ordered) + "</td><td>" + whole(r.units_dispatched) +
        "</td><td>" + whole(r.units_received) + "</td><td>" + pct(r.grn_fill_rate_pct) + "</td><td>" + whole(r.units_lost) + "</td><td>" + one(r.avg_days_dispatch_to_grn) + "</td></tr>";
    }).join("");
    document.getElementById("supply-range").textContent = d.po_dates
      ? "POs dated " + niceDate(d.po_dates[0]) + " to " + niceDate(d.po_dates[1]) : "No POs in the picked dates";
  }
  // Warehouse cities, by units ordered (its own widget).
  function drawWarehouses(d) {
    const covered = state.view.filters.platforms.filter((p) => state.supplyPlatforms.includes(p));
    const wh = d.rows;
    const whShown = state.showAllWh ? wh : wh.slice(0, 15);
    document.querySelector("#wh-table tbody").innerHTML = whShown.map((c, i) =>
      '<tr class="clickable" tabindex="0" data-city="' + esc(c.city) + '"><td>' + (i + 1) + "</td><td>" + esc(c.city) + "</td><td>" +
      c.platforms.map((p) => '<img class="plogo" src="' + PLATFORM_LOGO[p] + '" alt="' + p + '" title="' + p + '">').join("") +
      "</td><td>" + whole(c.pos_raised) + "</td><td>" + whole(c.units_ordered) + "</td><td>" + whole(c.units_received) + "</td><td>" +
      pct(c.grn_fill_rate_pct) + "</td><td>" + whole(c.units_lost) + "</td><td>" + one(c.avg_days_dispatch_to_grn) + "</td></tr>").join("");
    document.getElementById("wh-table").closest(".table-wrap").hidden = !covered.length;
    document.getElementById("wh-count").textContent = covered.length ? wh.length + " warehouse cities" + (wh.length > 15 ? " · top 15 shown" : "") : "";
  }

  // ---------- stock ----------
  function drawStock(d) {
    const covered = d.covered;
    const per = d.per_platform.filter((x) => x.m.stock_lines > 0);
    const compare = per.length > 1 ? per.map((x) => ({ platform: x.platform, m: x.m })) : null;
    const cards = document.getElementById("stock-cards");
    const has = d.top.stock_lines > 0;
    cards.innerHTML = has ? STOCK_CARDS.map((c) => cardHtml(c, d.top[c.key], compare, null)).join("") : "";
    animateValues(cards, d.top);
    document.getElementById("stock-empty").hidden = has || !state.view.filters.platforms.length;
    const days = per.map((x) => x.day).filter(Boolean);
    const same = days.length && days.every((x) => x === days[0]);
    document.getElementById("stock-range").textContent = !days.length ? "" : same ? "Stock on " + niceDate(days[0])
      : "Stock on " + per.map((x) => x.platform + " " + niceDate(x.day)).join(", ");
  }
  const STOCK_ROWS_SHOWN = 15;
  function drawStockTable(d) {
    state.view.stockRows = d.rows;
    const rows = state.showAllStock ? d.rows : d.rows.slice(0, STOCK_ROWS_SHOWN);
    document.querySelector("#stock-table tbody").innerHTML = rows.map((c, i) =>
      '<tr class="clickable" tabindex="0" data-city="' + esc(c.city) + '"><td>' + (i + 1) + "</td><td>" + esc(c.city) + "</td><td>" +
      c.platforms.map((p) => '<img class="plogo" src="' + PLATFORM_LOGO[p] + '" alt="' + p + '" title="' + p + '">').join("") +
      "</td><td>" + whole(c.stock_units) + "</td><td>" + one(c.days_of_cover) + "</td><td>" + pct(c.oos_lines_pct) +
      "</td><td>" + whole(c.open_po_units) + "</td><td>" + whole(c.warehouses) + "</td></tr>").join("");
    document.getElementById("stock-table").closest(".table-wrap").hidden = !d.rows.length;
    document.getElementById("stock-count").textContent = d.rows.length ? d.rows.length + " warehouse cities, by stock in hand" + (d.rows.length > STOCK_ROWS_SHOWN && !state.showAllStock ? " · top " + STOCK_ROWS_SHOWN + " shown" : "") : "";
    const more = document.getElementById("stock-more");
    more.hidden = d.rows.length <= STOCK_ROWS_SHOWN;
    more.textContent = state.showAllStock ? "Show top " + STOCK_ROWS_SHOWN : "Show all " + d.rows.length + " cities";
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
  function renderSummary(filters, parts, pieces) {
    const eff = effectiveCities().length;
    document.getElementById("filter-summary").innerHTML = '<span class="summary-label">Showing</span>' +
      parts.map((x) => '<span class="summary-chip">' + esc(x) + "</span>").join("") +
      '<span class="summary-note">' + eff + " of " + state.allCities.length + " cities in scope</span>";
    // One plain sentence for the product filter, only when it is narrowed.
    const sentence = pieces.length ? "Showing data for " + andList(pieces) + "." : "";
    document.getElementById("product-info").hidden = !sentence;
    document.getElementById("product-info-text").textContent = sentence;
    document.getElementById("mini-summary").textContent = parts.concat(pieces).join("  ·  ");
    const pill = document.getElementById("mode-pill");
    pill.innerHTML = filters.platforms.length > 1 ? "Comparing " + filters.platforms.map((x) => logo(x, "pill-logo")).join("") + filters.platforms.length + " platforms"
      : filters.platforms.length === 1 ? logo(filters.platforms[0], "pill-logo") + filters.platforms[0] + " only" : "";
  }

  // ---------- skeleton boxes while a widget loads (28 Dec 2026) ----------
  // The first time a widget loads, and when the sidebar brings you back to Home, it shows grey boxes
  // with a light moving shine in the exact layout its numbers will fill: the real card, row or table
  // markup with placeholder values, drawn as grey blocks (styles: site/look.css). So nothing jumps.
  // A filter change keeps the old numbers, faded, until the new ones land.
  const FAKE = { money: 2345678, whole: 23456, pct: 23.4, one: 23.4 };
  function skelCards(defs, plats) {
    const vals = {};
    defs.forEach((d) => { vals[d.key] = FAKE[d.fmt]; });
    const compare = plats.length > 1 ? plats.map((p) => ({ platform: p, m: vals })) : null;
    const context = plats.length === 1 ? { label: "all platforms", m: vals } : null;
    return defs.map((d) => cardHtml(d, vals[d.key], compare, context)).join("");
  }
  const skelLine = (w) => '<span class="sk sk-line" style="width:' + w + '%"></span>';
  function skelBars(n) {
    let out = "";
    for (let i = 0; i < n; i++) {
      out += '<div class="hbar"><span class="hbar-label">' + skelLine(70) + '</span><span class="hbar-track"><span class="hbar-fill sk" style="width:' +
        (88 - i * (60 / Math.max(n, 1))).toFixed(0) + '%"></span></span><span class="hbar-value">' + skelLine(80) + "</span></div>";
    }
    return out;
  }
  function skelRows(tableId, n) {
    const cols = document.querySelectorAll("#" + tableId + " thead th").length;
    let row = "<tr>";
    for (let c = 0; c < cols; c++) row += "<td>" + skelLine(c === 0 ? 40 : c === 1 ? 75 : 60) + "</td>";
    row += "</tr>";
    return new Array(Math.max(1, n) + 1).join(row);
  }
  function skelInsights() {
    return [0, 1, 2].map(() => '<article class="insight"><span class="insight-icon sk"></span><div style="flex:1">' +
      '<p class="insight-title">' + skelLine(55) + '</p><p class="insight-text">' + skelLine(95) + "<br>" + skelLine(70) + "</p></div></article>").join("");
  }
  function skelFunnel() {
    return '<p class="chart-title">Units through the flow</p>' + ["Ordered by the platform", "Dispatched by HUFT", "Received (GRN)"].map((label, i) =>
      '<div class="funnel-row"><span class="funnel-label">' + label + '</span><span class="funnel-bar"><span class="sk" style="width:' + (90 - i * 12) +
      '%"></span></span><span class="funnel-num">' + skelLine(80) + "</span></div>").join("") + '<p class="funnel-note">' + skelLine(60) + "</p>";
  }
  // Where each widget draws, and the skeleton for it. Rows follow the filters, so a table or chart
  // keeps the height it will have.
  function skeletonTargets(w) {
    const f = state.view.filters, plats = f.platforms;
    const supplyPlats = plats.filter((p) => state.supplyPlatforms.includes(p));
    const regions = state.allRegions.filter((r) => state.picked.regions.has(r)).length || 1;
    const cities = effectiveCities().length;
    const $ = (id) => document.getElementById(id), body = (id) => document.querySelector("#" + id + " tbody");
    switch (w.id) {
      case "cards": return [[$("cards"), skelCards(SALES_CARDS, plats)]];
      case "avail": return [[$("availability-cards"), skelCards(AVAIL_CARDS, plats)]];
      case "supply": return supplyPlats.length ? [[$("supply-cards"), skelCards(SUPPLY_CARDS, supplyPlats)], [$("supply-funnel"), skelFunnel()],
        [body("supply-table"), skelRows("supply-table", supplyPlats.length)]] : [];
      case "stock": return [[$("stock-cards"), skelCards(STOCK_CARDS, plats)]];
      case "insights": return [[$("insights"), skelInsights()]];
      case "chart-platform": return [[$("chart-platform"), skelBars(plats.length)]];
      case "chart-region": return [[$("chart-region"), skelBars(regions)]];
      case "chart-cities": return [[$("chart-cities"), skelBars(Math.min(10, cities))]];
      case "city-table": return [[body("city-table"), skelRows("city-table", Math.min(CITY_ROWS_SHOWN, cities))]];
      case "avail-platform": return [[$("chart-oos-platform"), skelBars(plats.length)], [$("chart-listing-platform"), skelBars(plats.length)]];
      case "avail-region": return [[$("chart-oos-region"), skelBars(regions)]];
      case "avail-cities": return [[body("oos-table"), skelRows("oos-table", Math.min(OOS_ROWS_SHOWN, cities))]];
      case "warehouses": return supplyPlats.length ? [[body("wh-table"), skelRows("wh-table", 15)]] : [];
      case "stock-table": return [[body("stock-table"), skelRows("stock-table", STOCK_ROWS_SHOWN)]];
      default: return [];
    }
  }
  function showSkeleton(w) {
    skeletonTargets(w).forEach(([el, html]) => {
      if (!el) return;
      el.innerHTML = html;
      el.classList.add("is-skel");
      el.inert = true;
      const wrap = el.closest(".table-wrap, .funnel");
      if (wrap) wrap.hidden = false;
      if (el.id === "supply-funnel") el.hidden = false;
    });
  }
  // The answer is in (or failed): the skeleton goes. A failed first load leaves the box empty, with its note.
  function clearSkeleton(w, failed) {
    let cleared = false;
    skeletonTargets(w).forEach(([el]) => {
      if (!el || !el.classList.contains("is-skel")) return;
      el.classList.remove("is-skel");
      el.inert = false;
      if (failed) { el.innerHTML = ""; cleared = true; }
    });
    return cleared;
  }

  // ---------- Home look A or C: a trend line or a ring under each card number ----------
  // A: the number lands, a small line of the picked days draws under it, then the change chip pops in.
  // C: a ring fills for shares out of 100, small bars rise for amounts, with the same chip.
  // Pick with ?look=a or ?look=c in the address (it is remembered). A is the default.
  let HOME_LOOK = "a";
  try {
    const where = location.search + "&" + location.hash.replace(/^#[^?]*\??/, "");
    HOME_LOOK = LOOK.homeLook(where, localStorage.getItem("huft-home-look"));
    if (/[?&]look=/i.test(where)) localStorage.setItem("huft-home-look", HOME_LOOK);
  } catch (e) { /* storage off */ }
  document.body.classList.add("look-" + HOME_LOOK);
  // The A and C buttons next to Top line (temporary, until one look is picked): switch and draw again.
  function setLook(look) {
    HOME_LOOK = look;
    try { localStorage.setItem("huft-home-look", look); } catch (e) { /* storage off */ }
    document.body.classList.remove("look-a", "look-c");
    document.body.classList.add("look-" + look);
    document.querySelectorAll("#look-switch [data-look]").forEach((b) => {
      const on = b.dataset.look === look;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    });
    document.querySelectorAll(".card-trend.done").forEach((slot) => { slot.classList.remove("done", "go"); slot.innerHTML = ""; });
    paintTrends();
  }
  const lookSwitch = document.getElementById("look-switch");
  if (lookSwitch) {
    lookSwitch.addEventListener("click", (e) => { const b = e.target.closest("[data-look]"); if (b) setLook(b.dataset.look); });
    lookSwitch.querySelectorAll("[data-look]").forEach((b) => { b.classList.toggle("on", b.dataset.look === HOME_LOOK); b.setAttribute("aria-pressed", String(b.dataset.look === HOME_LOOK)); });
  }
  const TONE_COLOR = { good: "var(--good)", bad: "#b5534a", flat: "var(--mark)" };
  function trendGraphic(key, series, tone) {
    if (HOME_LOOK === "c") {
      if (RING[key]) {
        const now = state.view.trendNow[key];
        const off = (1 - LOOK.ringShare(now)).toFixed(4);
        return '<svg class="trend-ring" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="12" class="ring-track"/>' +
          '<circle cx="16" cy="16" r="12" class="ring-fill" pathLength="1" style="--off:' + off + '" transform="rotate(-90 16 16)"/></svg>';
      }
      const hs = LOOK.barHeights(series, 7);
      if (!hs.length) return '<span class="trend-graphic"></span>';
      return '<span class="trend-bars" aria-hidden="true">' + hs.map((h, i) => '<i style="height:' + (100 * h).toFixed(0) + "%;--j:" + i + '"></i>').join("") + "</span>";
    }
    const sp = LOOK.sparkPath(series, 100, 26, 3);
    if (!sp) return '<span class="trend-graphic"></span>';
    const color = TONE_COLOR[tone] || TONE_COLOR.flat;
    return '<svg class="trend-spark" viewBox="0 0 100 26" preserveAspectRatio="none" aria-hidden="true">' +
      '<path class="spark-area" d="' + sp.area + '" style="fill:' + color + '"/>' +
      '<path class="spark-line" d="' + sp.line + '" pathLength="1" vector-effect="non-scaling-stroke" style="stroke:' + color + '"/></svg>';
  }
  // Fill every card's trend slot whose numbers are in. Each runs its animation once, on this load.
  function paintTrends() {
    const v = state.view, t = v && v.trend;
    if (!t) return;
    v.trendNow = Object.assign({}, v.top || {}, v.avail || {}, v.supplyTop || {});
    let i = 0;
    document.querySelectorAll(".card-trend[data-trend]:not(.done)").forEach((slot) => {
      const key = slot.dataset.trend, group = TREND_GROUP[key];
      const card = slot.closest(".cards");
      if (card && card.classList.contains("is-skel")) return;
      const prevGroup = group === "supply" ? "supply" : group;
      if (!t.sparksDone || !(prevGroup in t.prevDone)) return;
      const def = ALL_CARDS.find((d) => d.key === key);
      const series = t.sparks ? (group === "supply" ? t.sparks.supply : t.sparks.sales)[key] : null;
      const prevTop = t.prev[prevGroup];
      const now = v.trendNow[key];
      const ch = prevTop ? LOOK.change({ fmt: def.fmt, lowerBetter: !!LOWER_BETTER[key], neutral: !!NEUTRAL[key] }, now, prevTop[key]) : null;
      const word = t.prevDays === 1 ? "day" : t.prevDays + " days";
      const tip = ch ? "Against the previous " + word + " (" + rangeText(t.prevFrom, t.prevTo) + "): " + withUnit(key, FMT[def.fmt](prevTop[key])) : "";
      const chip = ch ? '<span class="chg chg-' + ch.tone + '" title="' + esc(tip) + '"><span class="sr-only">' + esc(tip) + ". Change: </span>" + ch.text + "</span>"
        : '<span class="chg chg-none"></span>';
      slot.innerHTML = trendGraphic(key, series, ch ? ch.tone : "flat") + chip;
      slot.classList.add("done");
      if (!LOOK.reduced()) { slot.style.setProperty("--i", String(i++)); slot.classList.add("go"); }
    });
  }
  // The trend lines and the previous period's cards, asked for just after the cards (their own batch,
  // so the cards never wait for them).
  function loadTrends(body, signal) {
    const v = state.view;
    const pr = LOOK.previousRange(body.from, body.to);
    const t = v.trend = { sparks: null, sparksDone: false, prev: {}, prevDone: {}, prevDays: pr.days, prevFrom: pr.from, prevTo: pr.to };
    const prevBody = Object.assign({}, body, { from: pr.from, to: pr.to });
    const has = (dates) => dates.length && pr.to >= dates[0];
    const ask = (path, group, dates) => {
      if (!has(dates)) { t.prevDone[group] = true; return; }
      API.post(path, prevBody, signal).then((d) => { t.prev[group] = d.top; }, () => {}).then(() => { if (!signal.aborted) { t.prevDone[group] = true; paintTrends(); } });
    };
    setTimeout(() => {
      if (signal.aborted) return;
      API.post("/home/sparks", body, signal).then((d) => { t.sparks = d; }, () => {}).then(() => { if (!signal.aborted) { t.sparksDone = true; paintTrends(); } });
      ask("/home/cards/sales", "sales", state.salesDates);
      ask("/home/cards/availability", "avail", state.salesDates);
      ask("/home/cards/supply", "supply", state.supplyDates);
    }, 0);
  }

  // ---------- widgets ----------
  // Each widget: its own call, its own loading state, its own error state (design section 6).
  // All calls of a click go out together; each draws the moment its answer arrives. A newer
  // click cancels the older one's calls. A widget that fails after a success keeps its old
  // numbers, tagged with the time they were last updated, and offers Retry.
  const WIDGETS = [
    { id: "cards", path: "/home/cards/sales", box: "cards", draw: drawSalesCards },
    { id: "avail", path: "/home/cards/availability", box: "availability-cards", draw: drawAvailCards },
    { id: "supply", path: "/home/cards/supply", box: "supply-cards", draw: drawSupply },
    { id: "insights", path: "/home/insights", box: "insights", draw: (d) => renderInsights(d.items) },
    { id: "chart-platform", path: "/home/charts/platforms", box: "chart-platform", draw: drawPlatformChart },
    { id: "chart-region", path: "/home/charts/regions", box: "chart-region", draw: drawRegionChart },
    { id: "chart-cities", path: "/home/charts/top-cities", box: "chart-cities", draw: drawTopCities },
    { id: "city-table", path: "/home/city-table", box: "city-table", draw: (d) => { state.view.cityRows = d.rows; renderCityTable(d.rows); } },
    { id: "avail-platform", path: "/home/availability/by-platform", box: "chart-oos-platform", draw: drawAvailPlatforms },
    { id: "avail-region", path: "/home/availability/by-region", box: "chart-oos-region", draw: drawOosRegions },
    { id: "avail-cities", path: "/home/availability/low-cities", box: "oos-table", draw: drawOosTable },
    { id: "warehouses", path: "/home/supply/by-warehouse", box: "wh-table", draw: drawWarehouses },
    { id: "stock", path: "/home/cards/stock", box: "stock-cards", draw: drawStock },
    { id: "stock-table", path: "/home/stock/by-warehouse", box: "stock-table", draw: drawStockTable },
  ];
  const lastGood = {};
  let clickCtl = null;
  const hhmm = (t) => new Date(t).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });

  // The note above a widget (an error or "old numbers"), with a Retry button.
  function widgetNote(w, html) {
    const box = document.getElementById(w.box);
    const anchor = box.closest(".table-wrap") || box;
    let note = anchor.previousElementSibling && anchor.previousElementSibling.classList.contains("w-note") ? anchor.previousElementSibling : null;
    if (!html) { if (note) note.remove(); return; }
    if (!note) {
      note = document.createElement("p");
      note.className = "w-note";
      note.setAttribute("role", "status");
      anchor.parentNode.insertBefore(note, anchor);
    }
    note.innerHTML = html + ' <button type="button" class="w-retry">Retry</button>';
    note.querySelector(".w-retry").addEventListener("click", () => runWidget(w, state.view.body, clickCtl ? clickCtl.signal : undefined));
  }
  async function runWidget(w, body, signal, skeleton) {
    const box = document.getElementById(w.box);
    if (skeleton || !lastGood[w.id]) showSkeleton(w);
    else box.classList.add("w-loading");
    box.setAttribute("aria-busy", "true");
    try {
      const data = await API.post(w.path, body, signal);
      if (signal && signal.aborted) return null;
      clearSkeleton(w, false);
      w.draw(data);
      paintTrends();
      lastGood[w.id] = Date.now();
      widgetNote(w, null);
      box.classList.remove("w-stale");
      return data;
    } catch (err) {
      if ((signal && signal.aborted) || err.name === "AbortError") return null;
      const blank = clearSkeleton(w, true);
      const why = err.status === 401 ? "Signed out." : err.status === 422 ? esc(err.message) : "Couldn't load.";
      if (lastGood[w.id] && !blank) {
        box.classList.add("w-stale");
        widgetNote(w, why + " Showing numbers from " + hhmm(lastGood[w.id]) + ", which may not match the filters.");
      } else {
        widgetNote(w, why);
      }
      return null;
    } finally {
      if (!(signal && signal.aborted)) { box.classList.remove("w-loading"); box.removeAttribute("aria-busy"); }
    }
  }
  function runWidgets(body) {
    if (clickCtl) clickCtl.abort();
    const ctl = clickCtl = new AbortController();
    const out = {};
    // Skeletons on the first load and when the sidebar brings you back (HUFT_INTRO).
    const skeleton = !!state.skeletonNext;
    state.skeletonNext = false;
    WIDGETS.forEach((w) => { out[w.id] = runWidget(w, body, ctl.signal, skeleton); });
    loadTrends(body, ctl.signal);
    return out;
  }
  // The filter body every widget sends (the API's filter format).
  function requestBody(filters) {
    return { from: filters.from, to: filters.to, platforms: filters.platforms, cities: filters.cities,
      brands: filters.products ? filters.brands : null, categories: filters.products ? filters.categories : null,
      products: filters.products ? filters.products.map(String) : null };
  }

  function drawSalesCards(d) {
    const v = state.view, filters = v.filters;
    const top = d.top, perPlatform = d.per_platform, allSales = d.all_platforms, mix = d.mix;
    v.top = top; v.perPlatform = perPlatform; v.allSales = allSales;
    // Platform mix: each platform's share of units sold. Headline = the leading platform's share;
    // with one platform picked, its share of HUFT units across all platforms.
    const mixUnit = perPlatform.length > 1 ? "on " + (mix.lead || perPlatform[0].platform) : "of HUFT units";
    const compare = filters.platforms.length > 1 ? perPlatform : null;
    const context = filters.platforms.length === 1 && !v.nothing ? { label: "all platforms", m: allSales } : null;
    const cards = document.getElementById("cards");
    cards.innerHTML = SALES_CARDS.map((x) => cardHtml(x, top[x.key], compare, context, x.mixCard ? mixUnit : null)).join("");
    animateValues(cards, top);
  }
  function drawAvailCards(d) {
    const v = state.view, filters = v.filters;
    v.avail = d.top;
    const compare = filters.platforms.length > 1 ? d.per_platform : null;
    const context = filters.platforms.length === 1 && !v.nothing ? { label: "all platforms", m: d.all_platforms } : null;
    const avail = document.getElementById("availability-cards");
    avail.innerHTML = AVAIL_CARDS.map((x) => cardHtml(cardDef(x, d.top), d.top[x.key], compare, context)).join("");
    animateValues(avail, d.top);
  }

  // ---------- render ----------
  function render() {
    const filters = currentFilters();
    const nothing = filters.platforms.length === 0 || (filters.cities && filters.cities.length === 0) ||
      (filters.products && filters.products.length === 0);
    document.getElementById("empty").hidden = !nothing;
    const parts = summaryParts(filters);
    const pieces = productPieces();
    const body = requestBody(filters);
    renderDateLine();
    // Another page is open (Trends shares the filter card): skip Home's own numbers. They are
    // asked for again when the sidebar brings you back to Home (nav.js calls HUFT_INTRO).
    if (window.HUFT_NAV && window.HUFT_NAV.current() && window.HUFT_NAV.current() !== "home") {
      state.view = Object.assign({}, state.view, { filters, nothing, summaryParts: parts, productPieces: pieces, body, stale: true });
      if (window.HUFT_TRENDS) window.HUFT_TRENDS.refresh();
      return;
    }
    const prev = state.view || {};
    state.view = { filters, nothing, summaryParts: parts, productPieces: pieces, body,
      top: prev.top, avail: prev.avail, cityRows: prev.cityRows || [], insights: prev.insights || [] };
    // Supply can't follow the product filter: say so while it is narrowed.
    document.getElementById("supply-product-note").hidden = !filters.products;
    document.getElementById("stock-product-note").hidden = !filters.products;
    renderSummary(filters, parts, pieces);
    state.view.calls = runWidgets(body);
    if (window.HUFT_TRENDS) window.HUFT_TRENDS.refresh();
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

  // Breakdown rows in fixed columns: name | bar | % | number (share), or name | bar | value (own).
  function breakdownRows(rows, fmt, share, key) {
    const total = rows.reduce((s, r) => s + (r.v > 0 ? r.v : 0), 0);
    const shown = rows.map((r) => (share ? (total && r.v != null ? 100 * r.v / total : null) : r.v));
    const max = Math.max.apply(null, shown.filter((v) => v != null).map(Math.abs).concat([0])) || 1;
    return rows.map((r, i) => {
      const v = shown[i];
      // The unit is written once in the column header (subHead), so the number column stays short.
      const full = withUnit(key, fmt(r.v));
      return '<div class="bd-row' + (share ? "" : " bd-own") + '" title="' + esc(r.name + ": " + full) + '">' +
        '<span class="bd-name">' + r.badge + "<span>" + esc(r.name) + '</span></span><span class="bd-bar"><span style="width:' +
        (v == null ? 0 : 100 * Math.abs(v) / max).toFixed(1) + "%;background:" + r.color + '"></span></span>' +
        (share ? '<span class="bd-pct">' + pct(v) + "</span>" : "") + '<span class="bd-val">' + fmt(r.v) + "</span></div>";
    }).join("");
  }
  const subHead = (title, share, key) => {
    const unit = UNIT_OF[key] || "";
    const cols = share ? "% of total · " + (unit || "value") : unit;
    return '<p class="detail-sub"><span>' + title + "</span>" + (cols ? '<span class="cols">' + cols + "</span>" : "") + "</p>";
  };

  async function openMetricDetail(key) {
    const v = state.view, f = v.filters;
    const found = ALL_CARDS.find((d) => d.key === key);
    if (!found) return;
    const def = cardDef(found, v.avail);
    const isSupply = !!def.supply;
    // Platform mix is a split of units sold: break it down as shares of units sold.
    const mk = def.mixCard ? "units_sold" : key;
    const share = def.split === "share" || !!def.mixCard;
    const fmt = def.mixCard ? FMT.whole : FMT[def.fmt];
    const unit = def.mixCard ? "" : (def.unit || "");
    const head = (value) => '<div class="detail-top">' +
        '<div class="detail-head">' + icon(def.icon) + '<div><p class="detail-kicker">' + esc(v.summaryParts.concat(isSupply ? [] : v.productPieces).join(" · ")) + "</p>" +
        '<h3 id="detail-title">' + def.label + "</h3></div></div>" +
        '<p class="detail-value">' + FMT[def.fmt](value) + (unit && value != null ? ' <span class="card-unit">' + unit + "</span>" : "") + "</p>" +
        '<p class="detail-about">' + def.about + "</p>" +
      "</div>";
    const bodyEl = document.getElementById("detail-body");
    bodyEl.innerHTML = head(null) + '<p class="chart-empty">Loading…</p>';
    openModal("detail-modal");
    let d;
    try { d = await API.post("/home/detail/metric/" + encodeURIComponent(key), v.body); }
    catch (err) { bodyEl.innerHTML = head(null) + '<p class="chart-empty">Couldn\'t load the detail. Close and try again.</p>'; return; }
    const byPlatform = d.by_platform.map((x) => ({ name: x.name, badge: logo(x.name), color: PLATFORM_COLOR[x.name], v: x.v }));
    const byRegion = d.by_region.map((x) => ({ name: x.name, badge: swatch(REGION_COLOR[x.name]), color: REGION_COLOR[x.name], v: x.v }));
    const cityVals = d.top_cities.map((x) => ({ name: x.name, badge: swatch(REGION_COLOR[regionOf(x.name)]), color: REGION_COLOR[regionOf(x.name)], v: x.v }));
    const blocks = [];
    if (byPlatform.length > 1) blocks.push('<div class="detail-block">' + subHead("By platform", share, mk) + breakdownRows(byPlatform, fmt, share, mk) + "</div>");
    if (byRegion.length > 1) blocks.push('<div class="detail-block">' + subHead("By region", share, mk) + breakdownRows(byRegion, fmt, share, mk) + "</div>");
    const topTitle = def.stock ? "Top warehouse cities by stock in hand" : isSupply ? "Top warehouse cities by units ordered" : "Top cities by net sales";
    blocks.push('<div class="detail-block detail-wide">' + subHead(topTitle, share, mk) +
      (cityVals.length ? breakdownRows(cityVals, fmt, share, mk) : '<p class="chart-empty">No cities in the picked filters.</p>') + "</div>");
    bodyEl.innerHTML = head(d.value) +
      '<div class="detail-scroll"><div class="detail-grid">' + blocks.join("") + "</div>" +
        (share ? '<p class="detail-note">Shares are of the rows in each list. "Top cities" shares are of those cities only.</p>' : "") +
        (def.stock && f.platforms.includes("Blinkit") ? '<p class="detail-note">' + logo("Blinkit") + "Blinkit sends no stock file yet, so Blinkit stock is test data.</p>" : "") +
      "</div>";
  }

  async function openCityDetail(city) {
    const bodyEl = document.getElementById("detail-body");
    bodyEl.innerHTML = '<div class="detail-top"><div class="detail-head">' + icon("pin") + '<div><h3 id="detail-title">' + esc(city) + '</h3></div></div></div><p class="chart-empty">Loading…</p>';
    openModal("detail-modal");
    let d;
    try { d = await API.post("/home/detail/city/" + encodeURIComponent(city), state.view.body); }
    catch (err) { bodyEl.innerHTML = '<p class="chart-empty">Couldn\'t load ' + esc(city) + '. Close and try again.</p>'; return; }
    const all = d.all, row = d.row;
    const per = d.per_platform.map((x) => ({ p: x.platform, m: x.m }));
    const sup = d.supply.map((x) => ({ p: x.platform, m: x.m }));
    const stk = (d.stock || []).map((x) => ({ p: x.platform, m: x.m, day: x.day }));
    const head = (cols) => "<tr><th>Platform</th>" + cols.map((c) => "<th>" + c + "</th>").join("") + "</tr>";
    document.getElementById("detail-body").innerHTML =
      '<div class="detail-top">' +
        '<div class="detail-head">' + icon("pin") + '<div><p class="detail-kicker">' + swatch(REGION_COLOR[regionOf(city)]) + esc(stateOf(city)) + " · " + regionOf(city) + " region</p>" +
        '<h3 id="detail-title">' + esc(city) + "</h3></div></div>" +
        '<div class="detail-stats">' +
          [["Net sales", money(all.net_sales)], ["Units sold", whole(all.units_sold) + " <small>units</small>"], ["Discount", pct(all.discount_pct)],
           ["Units sold without discount", pct(all.units_without_discount_pct)], ["Share of net sales", pct(row ? row.share_of_net_sales_pct : null)],
           ["Out-of-stock rate", pct(all.out_of_stock_pct)]]
            .map(([k, val]) => '<div><p class="stat-k">' + k + '</p><p class="stat-v">' + val + "</p></div>").join("") +
        "</div>" +
      "</div>" +
      '<div class="detail-scroll">' +
        (per.length ? '<p class="detail-sub"><span>Sales by platform</span></p><div class="mini-wrap"><table class="mini-table">' +
          head(["Share of net sales", "Net sales", "Units sold", "Discount", "Out of stock", "Listing"]) +
          per.map((x) => "<tr><td>" + logo(x.p) + x.p + "</td><td><b>" + pct(all.net_sales ? 100 * x.m.net_sales / all.net_sales : null) + "</b></td><td>" + money(x.m.net_sales) +
            "</td><td>" + whole(x.m.units_sold) + "</td><td>" + pct(x.m.discount_pct) +
            "</td><td>" + pct(x.m.out_of_stock_pct) + "</td><td>" + pct(x.m.ds_listing_pct) + "</td></tr>").join("") + "</table></div>" : "") +
        (sup.length ? '<p class="detail-sub"><span>Supply into this city\'s warehouses</span></p><div class="mini-wrap"><table class="mini-table">' +
          head(["POs raised", "Units ordered", "Units received", "Fill rate", "Days to GRN"]) +
          sup.map((x) => "<tr><td>" + logo(x.p) + x.p + "</td><td>" + whole(x.m.pos_raised) + "</td><td>" + whole(x.m.units_ordered) + "</td><td>" + whole(x.m.units_received) +
            "</td><td>" + pct(x.m.grn_fill_rate_pct) + "</td><td>" + one(x.m.avg_days_dispatch_to_grn) + "</td></tr>").join("") + "</table></div>" : "") +
        (stk.length ? '<p class="detail-sub"><span>Stock in this city\'s warehouses</span></p><div class="mini-wrap"><table class="mini-table">' +
          head(["Stock day", "Stock in hand", "Days of cover", "Out-of-stock lines", "Units on open POs"]) +
          stk.map((x) => "<tr><td>" + logo(x.p) + x.p + "</td><td>" + niceDate(x.day) + "</td><td>" + whole(x.m.stock_units) + "</td><td>" + one(x.m.days_of_cover) +
            "</td><td>" + pct(x.m.oos_lines_pct) + "</td><td>" + whole(x.m.open_po_units) + "</td></tr>").join("") + "</table></div>" : "") +
      "</div>";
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
    ["cards", "availability-cards", "supply-cards", "stock-cards"].forEach((id) => {
      const el = document.getElementById(id);
      el.addEventListener("click", onCard);
      el.addEventListener("keydown", onCard);
    });
    const onRow = (e) => {
      const tr = e.target.closest("tr.clickable");
      if (!tr) return;
      if (e.type === "keydown" && e.key !== "Enter") return;
      openCityDetail(tr.dataset.city);
    };
    ["#city-table tbody", "#oos-table tbody", "#wh-table tbody", "#stock-table tbody"].forEach((sel) => {
      const tbody = document.querySelector(sel);
      tbody.addEventListener("click", onRow);
      tbody.addEventListener("keydown", onRow);
    });

    // Detail tabs: click, arrow keys, and the "detail ↓" links on each card row.
    const bar = document.querySelector(".tabbar");
    bar.addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) openTab(b.dataset.tab, false); });
    bar.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const i = TABS.indexOf(document.querySelector(".tabbar .on").dataset.tab);
      const next = TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
      openTab(next, false);
      document.getElementById("tab-" + next).focus();
    });
    document.querySelectorAll("[data-go]").forEach((a) => {
      a.dataset.label = a.textContent;
      a.addEventListener("click", (e) => { e.preventDefault(); openTab(a.dataset.go, true); });
    });
    openTab("sales", false);
    document.getElementById("oos-more").addEventListener("click", () => { state.showAllOos = !state.showAllOos; drawOosTable({ rows: state.oosRows || [], min_units: 20 }); });
    document.getElementById("stock-more").addEventListener("click", () => { state.showAllStock = !state.showAllStock; drawStockTable({ rows: state.view.stockRows || [] }); });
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
    ["detail-modal"].forEach((id) =>
      document.getElementById(id).addEventListener("click", (e) => { if (e.target.id === id) closeModal(id); }));
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      ["detail-modal"].forEach((id) => { if (!document.getElementById(id).hidden) closeModal(id); });
    });
  }

  // ---------- start ----------
  // Sign in, then the four option lists (platforms, dates, locations, products). Each is kept
  // in the browser: if one call fails the page opens with the saved copy and says so.
  async function meta(name) {
    const keyName = "huft-meta-" + name;
    try {
      const d = await API.get("/meta/" + name);
      try { localStorage.setItem(keyName, JSON.stringify(d)); } catch (e) { /* storage full or off */ }
      return d;
    } catch (err) {
      const saved = localStorage.getItem(keyName);
      if (!saved) throw err;
      state.metaStale = true;
      return JSON.parse(saved);
    }
  }

  async function start() {
    let plats, dates, locs, prods;
    try {
      await API.ready();
      [plats, dates, locs, prods] = await Promise.all(["platforms", "dates", "locations", "products"].map(meta));
    } catch (err) {
      document.querySelector("main").innerHTML =
        '<p class="empty">Couldn\'t reach the dashboard service. Check that it is running (<code>python -m api.serve</code>), then reload.</p>';
      return;
    }
    // Variants, biggest net sales first; brands and categories follow the same order.
    const ns = new Map(prods.rows.map((x) => [x.product, x.net_sales]));
    const brandNs = new Map(), catNs = new Map();
    prods.rows.forEach((x) => {
      brandNs.set(x.brand, (brandNs.get(x.brand) || 0) + (ns.get(x.product) || 0));
      catNs.set(x.category, (catNs.get(x.category) || 0) + (ns.get(x.product) || 0));
    });
    state.products = prods.rows.slice().sort((a, b) =>
      brandNs.get(b.brand) - brandNs.get(a.brand) || catNs.get(b.category) - catNs.get(a.category) || (ns.get(b.product) || 0) - (ns.get(a.product) || 0));
    state.supplyPlatforms = plats.supply_platforms;
    state.salesDates = dates.sales;
    state.supplyDates = dates.supply;
    state.dates = Array.from(new Set(dates.sales.concat(dates.supply))).sort();
    state.platforms = PLATFORM_ORDER.filter((p) => plats.platforms.includes(p));
    state.geo = locs.cities;
    state.allCities = locs.all_cities.slice();
    state.allStates = Array.from(new Set(state.allCities.map(stateOf))).sort();
    state.allRegions = REGION_ORDER.filter((r) => state.allCities.some((c) => regionOf(c) === r));

    const p = state.picked;
    function selectEverything() {
      state.platforms.forEach((x) => p.platforms.add(x));
      state.allRegions.forEach((x) => p.regions.add(x));
      state.allStates.forEach((x) => p.states.add(x));
      state.allCities.forEach((x) => p.cities.add(x));
      state.products.forEach((x) => { p.brands.add(x.brand); p.categories.add(x.category); p.variants.add(String(x.product)); });
      // Home opens on the latest week, Trends on the latest month (one date picker for both pages).
      const d = pageDates(currentPage());
      p.from = d.from; p.to = d.to;
      state.datesByHand = false;
    }
    selectEverything();

    const sd = state.salesDates;
    document.getElementById("meta-sales").textContent = "Sales: " + (sd.length === 1 ? niceDate(sd[0]) + " only" : niceDate(sd[0]) + " to " + niceDate(sd[sd.length - 1]));
    document.getElementById("meta-po").textContent = "POs: " + niceDate(state.supplyDates[0]) + " to " + niceDate(state.supplyDates[state.supplyDates.length - 1]) +
      (state.metaStale ? " · options may be out of date" : "");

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
    buildProductMultis();
    wireClicks();

    document.getElementById("reset").addEventListener("click", () => {
      selectEverything();
      cal.set(p.from, p.to);
      [brandMulti, categoryMulti, variantMulti].forEach((m) => m.clearSearch());
      renderPlatformChips();
      stateMulti.clearSearch(); cityMulti.clearSearch();
      refreshLocation();
      state.showAllCities = false;
      render();
      toast("Filters reset. Showing the latest " + (currentPage() === "trends" ? "month" : "week") + ", every platform, location and product.");
    });
    document.getElementById("city-more").addEventListener("click", () => { state.showAllCities = !state.showAllCities; renderCityTable(state.view.cityRows || []); });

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
    // Deep links: #tab=availability opens a detail tab; #shot=<element id> scrolls that part to
    // the top and hides the floating bar (used to take screenshots for decks).
    const hash = new URLSearchParams(location.hash.slice(1));
    if (TABS.includes(hash.get("tab"))) openTab(hash.get("tab"), false);
    if (hash.get("shot")) {
      document.body.classList.add("shot");
      const el = document.getElementById(hash.get("shot"));
      if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 16);
    }
    window.HUFT_FIRST_RENDER_MS = performance.now();
    // Count the top cards up from zero: on first load, and when the sidebar brings you back
    // to Home (site/nav.js). Filter changes still count from the old number to the new one.
    window.HUFT_INTRO = () => {
      Object.keys(state.shown).forEach((k) => { if (state.shown[k] != null) state.shown[k] = 0; });
      state.skeletonNext = true;
      render();
    };
    if (!document.body.classList.contains("shot")) window.HUFT_INTRO();
    window.HUFT_RENDER = render;
    window.HUFT_STATE = state;
    window.HUFT_FILTERS = currentFilters;
    window.HUFT_REQUEST = requestBody;
    window.HUFT_SET_CITY = setOnlyCity;
    window.HUFT_SET_DATES = setDates;
    window.HUFT_DATE_PRESETS = datePresets;
    dataReady();
    // Signed in again after a session ended: ask for every widget again with the same filters.
    document.addEventListener("huft:signedin", () => render());
    const out = document.getElementById("side-signout");
    if (out) out.addEventListener("click", () => API.signOut());
  }

  // Trends waits for this: the option lists are loaded and the filters are set.
  function dataReady() {
    window.HUFT_FULL_MS = performance.now();
    document.dispatchEvent(new CustomEvent("huft:data"));
  }

  // Moving between Home and Trends: each opens on its own dates until you pick dates yourself.
  // Registered before trends.js's listener, so Trends draws the new dates straight away.
  document.addEventListener("huft:page", (e) => {
    const page = e.detail.page;
    if (state.datesByHand || !cal || !state.salesDates.length || (page !== "home" && page !== "trends")) return;
    const d = pageDates(page);
    if (d.from === state.picked.from && d.to === state.picked.to) return;
    state.picked.from = d.from; state.picked.to = d.to;
    cal.set(d.from, d.to);
    // Home redraws itself when it shows (HUFT_INTRO); Trends needs the new dates now.
    if (page === "trends") render();
  });

  start();
})();
