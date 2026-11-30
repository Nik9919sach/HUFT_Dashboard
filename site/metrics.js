// Page 1 metrics in the browser. Mirrors pipeline/formulas.py.
// Rows come from summaries/sales.json: one row per date x platform x city, additive columns only.
// Every ratio is worked out from totals after filtering, never by averaging ratios.
(function (global) {
  "use strict";

  function ratio(top, bottom, scale) {
    if (!bottom) return null;
    return (scale || 1) * top / bottom;
  }

  // Turn the compact JSON (columns + rows as lists) into objects.
  function toRecords(data) {
    const cols = data.columns;
    return data.rows.map(function (r) {
      const o = {};
      for (let i = 0; i < cols.length; i++) o[cols[i]] = r[i];
      return o;
    });
  }

  // filters: { platforms: [..] or null, cities: [..] or null, from: "YYYY-MM-DD" or null, to: ... }
  // null means "no filter". An empty list means "nothing picked".
  function applyFilters(records, filters) {
    const f = filters || {};
    const p = f.platforms ? new Set(f.platforms) : null;
    const c = f.cities ? new Set(f.cities) : null;
    return records.filter(function (r) {
      if (p && !p.has(r.platform)) return false;
      if (c && !c.has(r.city)) return false;
      if (f.from && r.date < f.from) return false;
      if (f.to && r.date > f.to) return false;
      return true;
    });
  }

  function totals(records) {
    const t = { gmv: 0, net_sales: 0, units: 0, units_without_discount: 0, category_size_sp: 0 };
    const cities = new Set();
    records.forEach(function (r) {
      t.gmv += r.gmv;
      t.net_sales += r.net_sales;
      t.units += r.units;
      t.units_without_discount += r.units_without_discount;
      t.category_size_sp += r.category_size_sp;
      if (r.units > 0) cities.add(r.city);
    });
    t.cities_where_sold = cities.size;
    return t;
  }

  function metricsFromTotals(t) {
    return {
      gmv_mrp: t.gmv,
      net_sales: t.net_sales,
      discount_pct: t.gmv ? 100 * (1 - t.net_sales / t.gmv) : null,
      units_sold: t.units,
      units_without_discount: t.units_without_discount,
      asp: ratio(t.net_sales, t.units),
      cities_where_sold: t.cities_where_sold,
      atq: ratio(t.units, t.cities_where_sold),
      aov: ratio(t.net_sales, t.cities_where_sold),
      contribution_pct: ratio(t.net_sales, t.category_size_sp, 100),
    };
  }

  // Top line for the filters. Share of HUFT units = units in the filter over all
  // HUFT units on the same platforms and dates, across all cities.
  function topLine(records, filters) {
    const picked = applyFilters(records, filters);
    const m = metricsFromTotals(totals(picked));
    const base = totals(applyFilters(records, Object.assign({}, filters, { cities: null })));
    m.share_of_units_pct = ratio(m.units_sold, base.units, 100);
    return m;
  }

  function groupBy(records, key) {
    const groups = new Map();
    records.forEach(function (r) {
      if (!groups.has(r[key])) groups.set(r[key], []);
      groups.get(r[key]).push(r);
    });
    return groups;
  }

  // One row per platform in the filter, plus share of units across the picked platforms.
  function platformTable(records, filters) {
    const picked = applyFilters(records, filters);
    const all = totals(picked);
    const out = [];
    groupBy(picked, "platform").forEach(function (rows, platform) {
      const m = metricsFromTotals(totals(rows));
      m.platform = platform;
      m.share_of_units_pct = ratio(m.units_sold, all.units, 100);
      out.push(m);
    });
    out.sort(function (a, b) { return b.net_sales - a.net_sales; });
    return out;
  }

  // One row per city that sold, sorted by net sales, with each city's share of net sales.
  function cityTable(records, filters) {
    const picked = applyFilters(records, filters);
    const all = totals(picked);
    const out = [];
    groupBy(picked, "city").forEach(function (rows, city) {
      const t = totals(rows);
      if (t.units <= 0) return;
      const m = metricsFromTotals(t);
      m.city = city;
      m.platforms = Array.from(new Set(rows.filter(function (r) { return r.units > 0; }).map(function (r) { return r.platform; }))).sort();
      m.share_of_net_sales_pct = ratio(m.net_sales, all.net_sales, 100);
      out.push(m);
    });
    out.sort(function (a, b) { return b.net_sales - a.net_sales; });
    return out;
  }

  global.HUFTMetrics = {
    toRecords: toRecords,
    applyFilters: applyFilters,
    totals: totals,
    metricsFromTotals: metricsFromTotals,
    topLine: topLine,
    platformTable: platformTable,
    cityTable: cityTable,
  };
})(typeof window !== "undefined" ? window : globalThis);
