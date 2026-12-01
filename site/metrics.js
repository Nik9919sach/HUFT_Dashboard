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
  // dateColumn: the column the date filter uses ("date" for sales, "po_date" for supply).
  function toRecords(data, dateColumn) {
    const cols = data.columns;
    const dc = dateColumn || "date";
    return data.rows.map(function (r) {
      const o = {};
      for (let i = 0; i < cols.length; i++) o[cols[i]] = r[i];
      o.date = o[dc];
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
    const t = {
      gmv: 0, net_sales: 0, units: 0, units_without_discount: 0, category_size_sp: 0,
      osa_x_units: 0, osa_units: 0, listing_sum: 0, listing_count: 0,
    };
    const cities = new Set();
    records.forEach(function (r) {
      t.gmv += r.gmv;
      t.net_sales += r.net_sales;
      t.units += r.units;
      t.units_without_discount += r.units_without_discount;
      t.category_size_sp += r.category_size_sp;
      t.osa_x_units += r.osa_x_units || 0;
      t.osa_units += r.osa_units || 0;
      t.listing_sum += r.listing_sum || 0;
      t.listing_count += r.listing_count || 0;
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
      weighted_osa_pct: ratio(t.osa_x_units, t.osa_units),
      ds_listing_pct: ratio(t.listing_sum, t.listing_count),
      units_without_discount_pct: ratio(t.units_without_discount, t.units, 100),
      // Out-of-stock rate: 100% minus weighted OSA (one day of data: share of shelf time, not days).
      out_of_stock_pct: t.osa_units ? 100 - t.osa_x_units / t.osa_units : null,
    };
  }

  // ---------- supply flow (rows from summaries/supply.json) ----------
  function supplyTotals(records) {
    const t = {
      pos_raised: 0, po_lines: 0, units_ordered: 0, units_dispatched: 0, units_received: 0,
      closed_ordered: 0, closed_received: 0, units_lost: 0, days_sum: 0, days_lines: 0,
    };
    records.forEach(function (r) {
      Object.keys(t).forEach(function (k) { t[k] += r[k]; });
    });
    return t;
  }

  function supplyMetricsFromTotals(t) {
    return {
      pos_raised: t.pos_raised,
      po_lines: t.po_lines,
      units_ordered: t.units_ordered,
      units_dispatched: t.units_dispatched,
      units_received: t.units_received,
      grn_fill_rate_pct: ratio(t.closed_received, t.closed_ordered, 100),
      units_lost: t.units_lost,
      avg_days_dispatch_to_grn: ratio(t.days_sum, t.days_lines),
    };
  }

  function supplyTopLine(records, filters) {
    return supplyMetricsFromTotals(supplyTotals(applyFilters(records, filters)));
  }

  function supplyPlatformTable(records, filters) {
    const out = [];
    groupBy(applyFilters(records, filters), "platform").forEach(function (rows, platform) {
      const m = supplyMetricsFromTotals(supplyTotals(rows));
      m.platform = platform;
      out.push(m);
    });
    out.sort(function (a, b) { return b.units_ordered - a.units_ordered; });
    return out;
  }

  // One row per warehouse city, sorted by units ordered.
  function supplyCityTable(records, filters) {
    const out = [];
    groupBy(applyFilters(records, filters), "city").forEach(function (rows, city) {
      const m = supplyMetricsFromTotals(supplyTotals(rows));
      m.city = city;
      m.platforms = Array.from(new Set(rows.map(function (r) { return r.platform; }))).sort();
      out.push(m);
    });
    out.sort(function (a, b) { return b.units_ordered - a.units_ordered; });
    return out;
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
    supplyTotals: supplyTotals,
    supplyTopLine: supplyTopLine,
    supplyPlatformTable: supplyPlatformTable,
    supplyCityTable: supplyCityTable,
  };
})(typeof window !== "undefined" ? window : globalThis);
