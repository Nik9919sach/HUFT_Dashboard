// Page 1: wires the filter bar to the cards and tables. All maths lives in metrics.js.
(function () {
  "use strict";
  const M = window.HUFTMetrics;
  const CITY_ROWS_SHOWN = 25;

  const state = {
    records: [],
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
    "</tr>";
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

  function render() {
    const filters = currentFilters();
    const nothing = filters.platforms.length === 0 || (filters.cities && filters.cities.length === 0);
    document.getElementById("empty").hidden = !nothing;
    const top = M.topLine(state.records, filters);
    renderCards(top);
    renderPlatformTable(filters, top);
    renderCityTable(filters);
  }

  // ---------- start ----------
  async function start() {
    let data;
    try {
      const res = await fetch("summaries/sales.json", { cache: "no-store" });
      if (!res.ok) throw new Error(res.status + " " + res.statusText);
      data = await res.json();
    } catch (err) {
      document.querySelector("main").innerHTML =
        '<p class="empty">Couldn\'t load the data file summaries/sales.json. Run <code>python -m pipeline.build</code> from the project root, then reload.</p>';
      return;
    }
    state.records = M.toRecords(data);
    state.dates = data.dates;
    state.platforms = data.platforms;
    state.cities = data.cities;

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

    document.getElementById("data-note").textContent =
      state.dates.length === 1
        ? "Sales data available for " + niceDate(state.dates[0]) + " only"
        : "Sales data from " + niceDate(state.dates[0]) + " to " + niceDate(state.dates[state.dates.length - 1]);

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
  }

  start();
})();
