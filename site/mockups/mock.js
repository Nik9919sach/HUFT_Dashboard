// Shared parts for the two layout mock-ups. Numbers are the real 1 Oct 2026 values
// (all cities, all platforms; supply is Zepto + Instamart, all PO dates).
// Detail tabs show the layout only; their tables are filled from data when built.
(function () {
  "use strict";
  const LOGO = { Blinkit: "../img/blinkit.png", Zepto: "../img/zepto.png", Instamart: "../img/instamart.png" };
  const COLOR = { Blinkit: "#0f8a5f", Zepto: "#6b3fd4", Instamart: "#e5487f" };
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
    empty: '<path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M4 4l16 16"/>',
    file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    cart: '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l3 12h11l2-8H6"/>',
    truck: '<path d="M2 7h12v9H2zM14 10h4l3 3v3h-7"/><circle cx="6" cy="18" r="1.8"/><circle cx="17" cy="18" r="1.8"/>',
    check: '<path d="M4 4h16v16H4z"/><path d="M8 12l3 3 5-6"/>',
    gauge: '<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/>',
    alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  };
  const icon = (n) => '<span class="icon" aria-hidden="true"><svg viewBox="0 0 24 24">' + ICON[n] + "</svg></span>";
  const logo = (p) => '<img class="plogo" src="' + LOGO[p] + '" alt="">';

  // split: "share" = each platform's % of the total (absolute on hover); "own" = each platform's own value.
  const CARDS = {
    sales: [
      { label: "GMV at MRP", icon: "tag", value: "₹53,83,751", hint: "Value at full price", split: "share",
        rows: [["Blinkit", 80.9, "₹43,55,961"], ["Zepto", 12.4, "₹6,68,883"], ["Instamart", 6.7, "₹3,58,907"]] },
      { label: "Net sales", icon: "rupee", value: "₹43,11,630", hint: "What customers paid", split: "share",
        rows: [["Blinkit", 80.4, "₹34,68,249"], ["Zepto", 12.1, "₹5,20,314"], ["Instamart", 7.5, "₹3,23,068"]] },
      { label: "Units sold", icon: "box", value: "22,586", unit: "units sold", hint: "All HUFT units", split: "share",
        rows: [["Blinkit", 81.1, "18,315 units sold"], ["Zepto", 13.2, "2,978 units sold"], ["Instamart", 5.7, "1,293 units sold"]] },
      { label: "Discount", icon: "percent", value: "19.9%", hint: "1 minus net sales over GMV", split: "own",
        rows: [["Blinkit", 20.4], ["Zepto", 22.2], ["Instamart", 10.0]] },
      { label: "Units sold without discount", icon: "layers", value: "79.4%", hint: "Share of units sold at full price", est: true, split: "own",
        rows: [["Blinkit", 78.6], ["Zepto", 79.4], ["Instamart", 91.5]] },
      { label: "AOV", icon: "receipt", value: "₹15,969", hint: "Net sales per selling city", est: true, split: "own", fmt: "money",
        rows: [["Blinkit", 12990], ["Zepto", 13341], ["Instamart", 6731]] },
      { label: "Platform mix", icon: "pie", value: "81.1%", unit: "on Blinkit", hint: "Where HUFT units sell, % of units sold", split: "share", mix: true,
        rows: [["Blinkit", 81.1, "18,315 units sold"], ["Zepto", 13.2, "2,978 units sold"], ["Instamart", 5.7, "1,293 units sold"]] },
      { label: "HUFT share of category sales", icon: "chart", value: "9.3%", hint: "HUFT net sales over pet category sales", est: true, split: "own",
        rows: [["Blinkit", 10.0], ["Zepto", 4.8], ["Instamart", 30.8, null, "Check"]] },
    ],
    availability: [
      { label: "Out-of-stock rate", icon: "empty", value: "18.6%", hint: "100% minus weighted OSA, on 1 Oct", split: "own", lowGood: true, isNew: true,
        rows: [["Blinkit", 18.2], ["Zepto", 18.3], ["Instamart", 24.9]] },
      { label: "Weighted OSA", icon: "shelf", value: "81.4%", hint: "Shelf availability, weighted by units sold", split: "own",
        rows: [["Blinkit", 81.8], ["Zepto", 81.7], ["Instamart", 75.1]] },
      { label: "Dark store listing", icon: "store", value: "61.2%", hint: "Average share of dark stores listing HUFT", split: "own",
        rows: [["Blinkit", 67.6], ["Zepto", 32.4], ["Instamart", 27.6]] },
    ],
    supply: [
      { label: "POs raised", icon: "file", value: "276", hint: "By the platform", split: "share",
        rows: [["Zepto", 38.4, "106 POs"], ["Instamart", 61.6, "170 POs"]] },
      { label: "Units ordered", icon: "cart", value: "1,56,422", unit: "units ordered", hint: "By the platform", split: "share",
        rows: [["Zepto", 66.7, "1,04,347 units"], ["Instamart", 33.3, "52,075 units"]] },
      { label: "Units received (GRN)", icon: "check", value: "36,150", unit: "units received", hint: "At the platform warehouse", split: "share",
        rows: [["Zepto", 44.1, "15,938 units"], ["Instamart", 55.9, "20,212 units"]] },
      { label: "GRN fill rate", icon: "gauge", value: "76.4%", hint: "Received over ordered, closed POs", split: "own",
        rows: [["Zepto", 79.2], ["Instamart", 74.3]] },
      { label: "Units lost", icon: "alert", value: "11,008", unit: "units lost", hint: "Ordered, not received, closed POs", split: "share",
        rows: [["Zepto", 38.1, "4,195 units"], ["Instamart", 61.9, "6,813 units"]] },
      { label: "Days, dispatch to GRN", icon: "clock", value: "10.4", unit: "days", hint: "HUFT invoice date to GRN date", split: "own", fmt: "days",
        rows: [["Zepto", 7.3], ["Instamart", 11.8]] },
    ],
  };

  function fmtOwn(v, card) {
    if (card.fmt === "money") return "₹" + v.toLocaleString("en-IN");
    if (card.fmt === "days") return v.toFixed(1) + " days";
    return v.toFixed(1) + "%";
  }

  function card(c, compact) {
    const max = Math.max.apply(null, c.rows.map((r) => r[1]));
    const rows = c.rows.map((r) => {
      const [p, v, abs, flag] = r;
      const shown = c.split === "share" ? v.toFixed(1) + "%" : fmtOwn(v, c);
      const width = c.split === "share" ? v : (100 * v / max);
      return '<div class="cmp-row"' + (abs ? ' title="' + p + ": " + abs + '"' : "") + '><span class="cmp-name">' + logo(p) + p +
        '</span><span class="cmp-bar"><span style="width:' + width.toFixed(1) + "%;background:" + COLOR[p] + '"></span></span>' +
        '<span class="cmp-val">' + shown + (flag ? ' <span class="flag">' + flag + "</span>" : "") + "</span></div>";
    }).join("");
    const caption = c.split === "share" ? "Split by platform, % of total" : "Each platform's own value";
    return '<article class="card' + (compact ? " card-compact" : "") + '">' +
      '<div class="card-top">' + icon(c.icon) + '<p class="card-label">' + c.label +
      (c.est ? ' <span class="tag">Estimate</span>' : "") + (c.isNew ? ' <span class="tag tag-new">New</span>' : "") + "</p></div>" +
      '<p class="card-value">' + c.value + (c.unit ? ' <span class="card-unit">' + c.unit + "</span>" : "") + "</p>" +
      '<p class="card-hint">' + c.hint + "</p>" +
      '<div class="cmp"><p class="cmp-cap">' + caption + "</p>" + rows + "</div></article>";
  }

  function cards(group, compact) { return CARDS[group].map((c) => card(c, compact)).join(""); }

  // Detail panels, one per area. Real numbers where we have them; layout-only rows are marked.
  const bar = (label, pct, color, val) => '<div class="hbar"><span class="hbar-label">' + label + '</span><span class="hbar-track"><span class="hbar-fill" style="width:' +
    pct + "%;background:" + color + '"></span></span><span class="hbar-value">' + val + "</span></div>";
  const placeholderRows = (n, cols) => Array.from({ length: n }, () => "<tr>" + Array.from({ length: cols }, (_, i) =>
    "<td>" + (i === 0 ? '<span class="ph" style="width:' + (60 + Math.random() * 40).toFixed(0) + 'px"></span>' : '<span class="ph"></span>') + "</td>").join("") + "</tr>").join("");

  const DETAIL = {
    sales:
      '<div class="insights">' +
        '<article class="insight insight-watch"><div><p class="insight-title">Discounts differ a lot <span class="insight-tag">Watch</span></p><p class="insight-text">Zepto gives 22.2% off MRP against 10.0% on Instamart.</p></div></article>' +
        '<article class="insight insight-watch"><div><p class="insight-title">Check Instamart category size <span class="insight-tag">Watch</span></p><p class="insight-text">Instamart\'s share of category sales is 30.8%, far above the rest.</p></div></article>' +
        '<article class="insight insight-info"><div><p class="insight-title">Blinkit leads net sales</p><p class="insight-text">Blinkit brings 80.4% of net sales in the picked filters.</p></div></article>' +
      "</div>" +
      '<div class="chart-grid">' +
        '<figure class="panel chart-card"><figcaption><span class="chart-title">Net sales by platform, % of total</span></figcaption>' +
          bar(logo("Blinkit") + "Blinkit", 100, COLOR.Blinkit, "80.4%") + bar(logo("Zepto") + "Zepto", 15, COLOR.Zepto, "12.1%") + bar(logo("Instamart") + "Instamart", 9.3, COLOR.Instamart, "7.5%") + "</figure>" +
        '<figure class="panel chart-card"><figcaption><span class="chart-title">Net sales by region, % of total</span></figcaption>' +
          bar("North", 100, "#2a78d6", "36.0%") + bar("South", 86.5, "#d3622a", "31.2%") + bar("West", 67.7, "#a93fb0", "24.4%") + bar("East", 20.5, "#1b9e8f", "7.4%") + "</figure>" +
      "</div>" +
      '<div class="panel table-wrap"><table><thead><tr><th>City</th><th>Region</th><th>Net sales</th><th>Share of net sales</th><th>Units sold</th><th>Units sold without discount</th></tr></thead><tbody>' +
        "<tr><td>Bengaluru</td><td>South</td><td>₹7,12,136</td><td>16.5%</td><td>3,325 units sold</td><td>…%</td></tr>" +
        "<tr><td>Mumbai</td><td>West</td><td>₹4,77,712</td><td>11.1%</td><td>… units sold</td><td>…%</td></tr>" +
        "<tr><td>Delhi</td><td>North</td><td>₹4,41,738</td><td>10.2%</td><td>2,274 units sold</td><td>…%</td></tr>" +
      "</tbody></table></div>",
    availability:
      '<div class="chart-grid">' +
        '<figure class="panel chart-card"><figcaption><span class="chart-title">Out-of-stock rate by platform</span><span class="chart-sub">Lower is better</span></figcaption>' +
          bar(logo("Instamart") + "Instamart", 100, COLOR.Instamart, "24.9%") + bar(logo("Zepto") + "Zepto", 73.5, COLOR.Zepto, "18.3%") + bar(logo("Blinkit") + "Blinkit", 73.1, COLOR.Blinkit, "18.2%") + "</figure>" +
        '<figure class="panel chart-card"><figcaption><span class="chart-title">Dark store listing by platform</span></figcaption>' +
          bar(logo("Blinkit") + "Blinkit", 100, COLOR.Blinkit, "67.6%") + bar(logo("Zepto") + "Zepto", 47.9, COLOR.Zepto, "32.4%") + bar(logo("Instamart") + "Instamart", 40.8, COLOR.Instamart, "27.6%") + "</figure>" +
      "</div>" +
      '<div class="panel table-wrap"><p class="layout-note">Layout only: cities with the highest out-of-stock rate, filled from data when built.</p><table><thead><tr><th>City</th><th>Platform</th><th>Out-of-stock rate</th><th>Weighted OSA</th><th>Dark store listing</th><th>Units sold</th></tr></thead><tbody>' +
        placeholderRows(4, 6) + "</tbody></table></div>",
    supply:
      '<div class="panel funnel"><p class="chart-title">Units through the flow (Zepto and Instamart)</p>' +
        '<div class="funnel-row"><span class="funnel-label">Ordered by the platform</span><span class="funnel-bar"><span style="width:100%"></span></span><span class="funnel-num">1,56,422 units</span></div>' +
        '<div class="funnel-row"><span class="funnel-label">Dispatched by HUFT</span><span class="funnel-bar"><span style="width:35.7%"></span></span><span class="funnel-num">55,844 units</span></div>' +
        '<div class="funnel-row"><span class="funnel-label">Received (GRN)</span><span class="funnel-bar"><span style="width:23.1%"></span></span><span class="funnel-num">36,150 units</span></div>' +
      "</div>" +
      '<div class="panel table-wrap"><table><thead><tr><th>Platform</th><th>POs raised</th><th>Units ordered</th><th>Units received</th><th>GRN fill rate</th><th>Units lost</th><th>Days to GRN</th></tr></thead><tbody>' +
        "<tr><td>" + logo("Zepto") + "Zepto</td><td>106</td><td>1,04,347 units</td><td>15,938 units</td><td>79.2%</td><td>4,195 units</td><td>7.3 days</td></tr>" +
        "<tr><td>" + logo("Instamart") + "Instamart</td><td>170</td><td>52,075 units</td><td>20,212 units</td><td>74.3%</td><td>6,813 units</td><td>11.8 days</td></tr>" +
      "</tbody></table></div>" +
      '<div class="panel table-wrap"><p class="layout-note">Layout only: warehouse cities by units ordered, filled from data when built.</p><table><thead><tr><th>Warehouse city</th><th>Platform</th><th>POs</th><th>Units ordered</th><th>Fill rate</th><th>Days to GRN</th></tr></thead><tbody>' +
        placeholderRows(3, 6) + "</tbody></table></div>",
  };

  // Simple tab switcher: buttons with data-tab inside [data-tabs], panels with data-panel.
  function wireTabs(root) {
    root.querySelectorAll("[data-tabs]").forEach((group) => {
      const scope = group.closest("[data-tab-scope]") || root;
      group.addEventListener("click", (e) => {
        const b = e.target.closest("[data-tab]");
        if (!b) return;
        group.querySelectorAll("[data-tab]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", String(x === b)); });
        scope.querySelectorAll("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== b.dataset.tab; });
      });
    });
  }

  // Header and filter bar, as on the live page (static here).
  function shell(which) {
    const other = which === "A" ? "B" : "A";
    return '<div class="mock-banner">Layout mock-up ' + which + ". Card numbers are the real 1 Oct values; detail tabs show the layout. " +
      '<a href="layout-' + other.toLowerCase() + '.html">Compare with layout ' + other + "</a></div>" +
      '<header class="hero"><div class="hero-inner"><div class="brand"><img class="brand-logo" src="../img/huft.svg" alt="HUFT"><div>' +
      '<p class="eyebrow">Heads Up For Tails</p><h1>Quick commerce dashboard</h1><p class="hero-sub">HUFT sales, availability and supply on Blinkit, Zepto and Instamart</p></div></div>' +
      '<div class="hero-meta"><span class="meta-chip"><span class="dot dot-sales"></span>Sales: 1 Oct 2026 only</span><span class="meta-chip"><span class="dot dot-po"></span>POs: 9 Sept 2026 to 25 Oct 2026</span></div></div></header>' +
      '<main id="mock-main"><section class="filter-card static-filters"><div class="filter-grid">' +
      '<div class="field field-date"><span class="field-label">Date range</span><div class="cal"><button type="button" class="cal-btn"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg><span class="cal-text">9 Sept 2026  –  25 Oct 2026</span><span class="cal-days">47 days</span></button></div></div>' +
      '<div class="field field-chips"><span class="field-label">Platform</span><div class="chips"><span class="chip on">All</span>' +
      ["Blinkit", "Zepto", "Instamart"].map((p) => '<span class="chip chip-logo on"><img class="chip-img" src="' + LOGO[p] + '" alt="">' + p + "</span>").join("") + "</div></div>" +
      '<div class="field field-chips"><span class="field-label">Region</span><div class="chips"><span class="chip on">All</span>' +
      [["North", "#2a78d6"], ["South", "#d3622a"], ["East", "#1b9e8f"], ["West", "#a93fb0"]].map(([r, c]) => '<span class="chip on"><span class="dot" style="background:' + c + '"></span>' + r + "</span>").join("") + "</div></div>" +
      '<div class="field field-multi"><span class="field-label">State</span><div class="multi"><summary>All states</summary></div></div>' +
      '<div class="field field-multi"><span class="field-label">City</span><div class="multi"><summary>All cities</summary></div></div>' +
      '<span class="reset">Reset</span></div></section>';
  }

  window.MOCK = { cards, DETAIL, wireTabs, logo, shell };
})();
