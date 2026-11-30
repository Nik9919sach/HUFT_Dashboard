// Page 1: wires the filter bar to the cards and tables. All maths lives in metrics.js.
(function () {
  "use strict";
  const M = window.HUFTMetrics;
  const CITY_ROWS_SHOWN = 25;

  const state = {
    records: [],
    supply: [],
    supplyPlatforms: [],
    salesDates: [],
    supplyDates: [],
    dates: [],
    platforms: [],
    cities: [],
    picked: { platforms: new Set(), cities: new Set(), from: null, to: null },
    showAllCities: false,
  };

  // ---------- number formats (Indian grouping) ----------
  const inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec1 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const dash = "–";
  const money = (v) => (v == null ? dash : "₹" + inr0.format(Math.round(v)));
  const whole = (v) => (v == null ? dash : inr0.format(Math.round(v)));
  const one = (v) => (v == null ? dash : dec1.format(v));
  const pct = (v) => (v == null ? dash : dec1.format(v) + "%");

  function niceDate(iso) {
    const d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  }

  // ---------- filters ----------
  function currentFilters() {
    const p = state.picked;
    return {
      platforms: Array.from(p.platforms),
      cities: p.cities.size === state.cities.length ? null : Array.from(p.cities),
      from: p.from,
      to: p.to,
    };
  }

  function fillDateSelects() {
    const from = document.getElementById("date-from");
    const to = document.getElementById("date-to");
    [from, to].forEach((sel) => {
      sel.innerHTML = "";
      state.dates.forEach((d) => sel.add(new Option(niceDate(d), d)));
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

  function buildMulti(rootId, options, pickedSet, allLabel, noun) {
    const root = document.getElementById(rootId);
    const box = root.querySelector(".multi-options");
    const label = root.querySelector(".multi-label");
    const search = root.querySelector(".multi-search");

    box.innerHTML = "";
    options.forEach((value) => {
      const row = document.createElement("label");
      row.className = "multi-option";
      row.dataset.value = value.toLowerCase();
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = value;
      cb.checked = pickedSet.has(value);
      cb.addEventListener("change", () => {
        if (cb.checked) pickedSet.add(value); else pickedSet.delete(value);
        updateLabel();
        render();
      });
      row.append(cb, document.createTextNode(" " + value));
      box.append(row);
    });

    function visibleBoxes() {
      return Array.from(box.querySelectorAll(".multi-option")).filter((r) => !r.hidden).map((r) => r.querySelector("input"));
    }

    root.querySelectorAll(".multi-actions button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const on = btn.dataset.action === "all";
        visibleBoxes().forEach((cb) => {
          cb.checked = on;
          if (on) pickedSet.add(cb.value); else pickedSet.delete(cb.value);
        });
        updateLabel();
        render();
      });
    });

    if (search) {
      search.addEventListener("input", () => {
        const q = search.value.trim().toLowerCase();
        box.querySelectorAll(".multi-option").forEach((r) => { r.hidden = q !== "" && !r.dataset.value.includes(q); });
      });
    }

    function updateLabel() {
      const n = pickedSet.size;
      if (n === options.length) label.textContent = allLabel;
      else if (n === 0) label.textContent = "None picked";
      else if (n <= 2) label.textContent = Array.from(pickedSet).join(", ");
      else label.textContent = n + " " + noun;
    }

    function sync() {
      box.querySelectorAll("input").forEach((cb) => { cb.checked = pickedSet.has(cb.value); });
      if (search) { search.value = ""; box.querySelectorAll(".multi-option").forEach((r) => { r.hidden = false; }); }
      updateLabel();
    }

    updateLabel();
    return { sync };
  }

  // Close an open dropdown when clicking elsewhere.
  document.addEventListener("click", (e) => {
    document.querySelectorAll("details.multi[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; });
  });

  // ---------- rendering ----------
  const CARDS = [
    { key: "gmv_mrp", label: "GMV at MRP", fmt: money, hint: "Value at full price" },
    { key: "net_sales", label: "Net sales", fmt: money, hint: "What customers paid" },
    { key: "units_sold", label: "Units sold", fmt: whole, hint: "All HUFT units" },
    { key: "discount_pct", label: "Discount", fmt: pct, hint: "1 minus net sales over GMV" },
    { key: "aov", label: "AOV", fmt: money, hint: "Net sales per selling city", estimate: true },
    { key: "atq", label: "ATQ", fmt: one, hint: "Units per selling city", estimate: true },
    { key: "share_of_units_pct", label: "Share of HUFT units", fmt: pct, hint: "Picked cities over all cities" },
    { key: "contribution_pct", label: "Contribution to category", fmt: pct, hint: "Net sales over category size" },
  ];

  function renderCards(m) {
    const box = document.getElementById("cards");
    box.innerHTML = CARDS.map((c) =>
      '<article class="card">' +
        '<p class="card-label">' + c.label + (c.estimate ? ' <span class="tag">Estimate</span>' : "") + "</p>" +
        '<p class="card-value">' + c.fmt(m[c.key]) + "</p>" +
        '<p class="card-hint">' + c.hint + "</p>" +
      "</article>"
    ).join("");
  }

  function platformRow(name, m, cls) {
    return '<tr class="' + (cls || "") + '">' +
      "<td>" + name + "</td>" +
      "<td>" + money(m.gmv_mrp) + "</td>" +
      "<td>" + money(m.net_sales) + "</td>" +
      "<td>" + pct(m.discount_pct) + "</td>" +
      "<td>" + whole(m.units_sold) + "</td>" +
      "<td>" + whole(m.units_without_discount) + "</td>" +
      "<td>" + money(m.asp) + "</td>" +
      "<td>" + whole(m.cities_where_sold) + "</td>" +
      "<td>" + pct(m.share_of_units_pct) + "</td>" +
      "<td>" + pct(m.contribution_pct) + "</td>" +
      "<td>" + pct(m.weighted_osa_pct) + "</td>" +
      "<td>" + pct(m.ds_listing_pct) + "</td>" +
    "</tr>";
  }

  function card(label, value, hint, tag) {
    return '<article class="card">' +
      '<p class="card-label">' + label + (tag ? ' <span class="tag">' + tag + "</span>" : "") + "</p>" +
      '<p class="card-value">' + value + "</p>" +
      (hint ? '<p class="card-hint">' + hint + "</p>" : "") +
    "</article>";
  }

  function renderAvailability(top) {
    document.getElementById("availability-cards").innerHTML =
      card("Weighted OSA", pct(top.weighted_osa_pct), "Shelf availability, weighted by units sold") +
      card("Dark store listing", pct(top.ds_listing_pct), "Average share of dark stores listing HUFT");
  }

  function renderSupply(filters) {
    const picked = filters.platforms;
    const covered = picked.filter((p) => state.supplyPlatforms.includes(p));
    const left = picked.filter((p) => !state.supplyPlatforms.includes(p));
    const notice = document.getElementById("supply-notice");
    const parts = [];
    if (left.length) parts.push(left.join(", ") + " supply isn't in this view yet. It needs the fill rate scorecards and comes next.");
    if (!covered.length && picked.length) parts.push("Pick Zepto or Instamart to see supply numbers.");
    notice.textContent = parts.join(" ");
    notice.hidden = parts.length === 0;

    const sf = Object.assign({}, filters, { platforms: covered });
    const m = M.supplyTopLine(state.supply, sf);
    document.getElementById("supply-cards").innerHTML =
      card("POs raised", whole(m.pos_raised), whole(m.po_lines) + " PO lines") +
      card("Units ordered", whole(m.units_ordered), "By the platform") +
      card("Units dispatched by HUFT", whole(m.units_dispatched), "From HUFT's indent file") +
      card("Units received (GRN)", whole(m.units_received), "By the platform warehouse") +
      card("GRN fill rate", pct(m.grn_fill_rate_pct), "Received over ordered, closed POs") +
      card("Units lost", whole(m.units_lost), "Ordered but not received, closed POs") +
      card("Avg days, dispatch to GRN", one(m.avg_days_dispatch_to_grn), "HUFT invoice date to GRN date") +
      card("Platforms covered", covered.length ? covered.join(", ") : dash, "Blinkit comes next");

    const max = Math.max(m.units_ordered, m.units_dispatched, m.units_received, 1);
    const steps = [
      ["Ordered", m.units_ordered],
      ["Dispatched by HUFT", m.units_dispatched],
      ["Received (GRN)", m.units_received],
    ];
    document.getElementById("supply-funnel").innerHTML = steps.map(([label, v]) =>
      '<div class="funnel-row"><span class="funnel-label">' + label + '</span>' +
      '<span class="funnel-bar"><span style="width:' + (100 * v / max).toFixed(1) + '%"></span></span>' +
      '<span class="funnel-num">' + whole(v) + "</span></div>"
    ).join("");

    const rows = M.supplyPlatformTable(state.supply, sf);
    document.querySelector("#supply-table tbody").innerHTML = rows.map((r) =>
      "<tr><td>" + r.platform + "</td><td>" + whole(r.pos_raised) + "</td><td>" + whole(r.units_ordered) +
      "</td><td>" + whole(r.units_dispatched) + "</td><td>" + whole(r.units_received) + "</td><td>" +
      pct(r.grn_fill_rate_pct) + "</td><td>" + whole(r.units_lost) + "</td><td>" + one(r.avg_days_dispatch_to_grn) +
      "</td></tr>"
    ).join("");

    const inRange = state.supplyDates.filter((d) => (!filters.from || d >= filters.from) && (!filters.to || d <= filters.to));
    document.getElementById("supply-range").textContent = inRange.length
      ? "POs dated " + niceDate(inRange[0]) + " to " + niceDate(inRange[inRange.length - 1])
      : "No POs in the picked dates";
  }

  function renderPlatformTable(filters, top) {
    const rows = M.platformTable(state.records, filters);
    const table = document.getElementById("platform-table");
    table.querySelector("tbody").innerHTML = rows.map((m) => platformRow(m.platform, m)).join("");
    const total = Object.assign({}, top, { share_of_units_pct: rows.length ? 100 : null });
    table.querySelector("tfoot").innerHTML = rows.length > 1 ? platformRow("All picked platforms", total, "total") : "";
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  }

  function renderCityTable(filters) {
    const rows = M.cityTable(state.records, filters);
    const shown = state.showAllCities ? rows : rows.slice(0, CITY_ROWS_SHOWN);
    const maxShare = rows.length ? rows[0].share_of_net_sales_pct : 0;
    document.querySelector("#city-table tbody").innerHTML = shown.map((m, i) =>
      "<tr>" +
        "<td>" + (i + 1) + "</td>" +
        "<td>" + escapeHtml(m.city) + "</td>" +
        '<td class="muted">' + m.platforms.join(", ") + "</td>" +
        "<td>" + money(m.net_sales) + "</td>" +
        "<td>" + whole(m.units_sold) + "</td>" +
        "<td>" + pct(m.discount_pct) + "</td>" +
        "<td>" + whole(m.units_without_discount) + "</td>" +
        "<td>" + money(m.asp) + "</td>" +
        '<td class="bar-col"><div class="bar-cell"><span class="bar"><span style="width:' + (maxShare ? (100 * m.share_of_net_sales_pct / maxShare) : 0).toFixed(1) + '%"></span></span>' +
          '<span class="bar-num">' + pct(m.share_of_net_sales_pct) + "</span></div></td>" +
      "</tr>"
    ).join("");
    document.getElementById("city-count").textContent = rows.length + (rows.length === 1 ? " city" : " cities");
    const more = document.getElementById("city-more");
    more.hidden = rows.length <= CITY_ROWS_SHOWN;
    more.textContent = state.showAllCities ? "Show top " + CITY_ROWS_SHOWN : "Show all " + rows.length + " cities";
  }

  // ---------- charts: one measure per chart, one hue, values written on the bars ----------
  function hbars(id, items, tipFor) {
    const box = document.getElementById(id);
    if (!items.length) {
      box.innerHTML = '<p class="chart-empty">No sales in the picked filters.</p>';
      return;
    }
    const max = Math.max.apply(null, items.map((d) => d.value)) || 1;
    box.innerHTML = items.map((d, i) =>
      '<div class="hbar" tabindex="0" data-i="' + i + '">' +
        '<span class="hbar-label">' + escapeHtml(d.label) + "</span>" +
        '<span class="hbar-track"><span class="hbar-fill" style="width:' + Math.max(0.5, 100 * d.value / max).toFixed(2) + '%"></span></span>' +
        '<span class="hbar-value">' + d.text + "</span>" +
      "</div>"
    ).join("");
    const tip = document.getElementById("tooltip");
    box.querySelectorAll(".hbar").forEach((el) => {
      const show = () => {
        tip.innerHTML = tipFor(items[+el.dataset.i]);
        tip.hidden = false;
        const r = el.getBoundingClientRect();
        tip.style.left = Math.min(window.innerWidth - 240, r.left + r.width * 0.45) + "px";
        tip.style.top = (r.top + window.scrollY - tip.offsetHeight - 6) + "px";
      };
      const hide = () => { tip.hidden = true; };
      el.addEventListener("mouseenter", show);
      el.addEventListener("focus", show);
      el.addEventListener("mouseleave", hide);
      el.addEventListener("blur", hide);
    });
  }

  function tipRows(title, rows) {
    return '<p class="tip-title">' + escapeHtml(title) + "</p>" +
      rows.map(([k, v]) => '<p class="tip-row"><span>' + k + "</span><span>" + v + "</span></p>").join("");
  }

  function renderCharts(filters) {
    const plats = M.platformTable(state.records, filters);
    const total = plats.reduce((s, p) => s + p.net_sales, 0);
    hbars("chart-platform", plats.map((p) => ({
      label: p.platform, value: p.net_sales, m: p,
      text: money(p.net_sales) + ' <span class="muted">' + pct(total ? 100 * p.net_sales / total : null) + "</span>",
    })), (d) => tipRows(d.label, [
      ["Net sales", money(d.m.net_sales)], ["Units sold", whole(d.m.units_sold)],
      ["Discount", pct(d.m.discount_pct)], ["Cities where sold", whole(d.m.cities_where_sold)],
    ]));

    const cities = M.cityTable(state.records, filters).slice(0, 10);
    hbars("chart-cities", cities.map((c) => ({
      label: c.city, value: c.net_sales, m: c, text: money(c.net_sales),
    })), (d) => tipRows(d.label, [
      ["Net sales", money(d.m.net_sales)], ["Share of net sales", pct(d.m.share_of_net_sales_pct)],
      ["Units sold", whole(d.m.units_sold)], ["Platforms", d.m.platforms.join(", ")],
    ]));
  }

  function render() {
    const filters = currentFilters();
    const nothing = filters.platforms.length === 0 || (filters.cities && filters.cities.length === 0);
    document.getElementById("empty").hidden = !nothing;
    const top = M.topLine(state.records, filters);
    renderCards(top);
    renderCharts(filters);
    renderPlatformTable(filters, top);
    renderCityTable(filters);
    renderAvailability(top);
    renderSupply(filters);
  }

  // ---------- start ----------
  async function start() {
    let data, supplyData;
    try {
      const [a, b] = await Promise.all([
        fetch("summaries/sales.json", { cache: "no-store" }),
        fetch("summaries/supply.json", { cache: "no-store" }),
      ]);
      if (!a.ok || !b.ok) throw new Error("missing file");
      data = await a.json();
      supplyData = await b.json();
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
    state.platforms = data.platforms;
    state.cities = Array.from(new Set(data.cities.concat(supplyData.cities))).sort();

    const plat = new Set(state.platforms);
    const cities = new Set(state.cities);
    state.picked.platforms = plat;
    state.picked.cities = cities;
    state.picked.from = state.dates[0];
    state.picked.to = state.dates[state.dates.length - 1];

    const order = ["Blinkit", "Zepto", "Instamart"];
    const platformOptions = state.platforms.slice().sort((a, b) => order.indexOf(a) - order.indexOf(b));
    fillDateSelects();
    const platformMulti = buildMulti("platform-filter", platformOptions, plat, "All platforms", "platforms");
    const cityMulti = buildMulti("city-filter", state.cities, cities, "All cities", "cities");

    const sd = state.salesDates;
    document.getElementById("data-note").textContent =
      sd.length === 1
        ? "Sales data available for " + niceDate(sd[0]) + " only"
        : "Sales data from " + niceDate(sd[0]) + " to " + niceDate(sd[sd.length - 1]);

    document.getElementById("reset").addEventListener("click", () => {
      state.platforms.forEach((p) => plat.add(p));
      state.cities.forEach((c) => cities.add(c));
      state.picked.from = state.dates[0];
      state.picked.to = state.dates[state.dates.length - 1];
      document.getElementById("date-from").value = state.picked.from;
      document.getElementById("date-to").value = state.picked.to;
      platformMulti.sync();
      cityMulti.sync();
      state.showAllCities = false;
      render();
    });

    document.getElementById("city-more").addEventListener("click", () => {
      state.showAllCities = !state.showAllCities;
      render();
    });

    render();
    // For the speed test: time from page start to the first full render.
    window.HUFT_FIRST_RENDER_MS = performance.now();
    window.HUFT_RENDER = render;
  }

  start();
})();
