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
  // Columns listed in data.lists are stored as numbers pointing into those lists.
  function toRecords(data, dateColumn) {
    const cols = data.columns;
    const dc = dateColumn || "date";
    const lists = data.lists || {};
    const decode = cols.map(function (c) { return lists[c] || null; });
    return data.rows.map(function (r) {
      const o = {};
      for (let i = 0; i < cols.length; i++) o[cols[i]] = decode[i] ? decode[i][r[i]] : r[i];
      o.date = o[dc];
      return o;
    });
  }

  // ---------- sales store: sales rows + product list + listing + category size ----------
  // Built once from the page files (docs/product-filter-plan.md). Every sales function below
  // also accepts a plain list of rows, the old way, where listing and size sit on the rows.
  const groupKey = function (brand, category) { return brand + "\u0001" + category; };
  function makeSales(files) {
    const products = toRecords(files.products);
    const byProduct = new Map(products.map(function (p) { return [p.product, p]; }));
    const rows = toRecords(files.sales);
    rows.forEach(function (r) { const p = byProduct.get(r.product); r.category = p ? p.category : ""; r.group = p ? p.group : -1; });
    const listing = files.listing ? toRecords(files.listing) : null;
    if (listing) listing.forEach(function (r) { r.gkey = groupKey(r.brand, r.category); });
    const groupProducts = new Map();
    products.forEach(function (p) {
      p.gkey = groupKey(p.brand, p.category);
      if (!groupProducts.has(p.group)) groupProducts.set(p.group, []);
      groupProducts.get(p.group).push(p);
    });
    return { rows: rows, products: products, byProduct: byProduct, groupProducts: groupProducts,
      listing: listing, sizes: files.sizes ? toRecords(files.sizes) : null };
  }
  const storeOf = function (x) { return Array.isArray(x) ? { rows: x, listing: null, sizes: null } : x; };

  // filters: { platforms: [..] or null, cities: [..] or null, products: [variant numbers] or null,
  //            brands: [..] or null, categories: [..] or null (only used for listing),
  //            from: "YYYY-MM-DD" or null, to: ... }
  // null means "no filter". An empty list means "nothing picked". Rows without a product
  // (supply, listing, size) are not touched by the product filter.
  function applyFilters(records, filters) {
    const f = filters || {};
    const p = f.platforms ? new Set(f.platforms) : null;
    const c = f.cities ? new Set(f.cities) : null;
    const v = f.products ? new Set(f.products) : null;
    return records.filter(function (r) {
      if (p && !p.has(r.platform)) return false;
      if (c && !c.has(r.city)) return false;
      if (v && r.product !== undefined && !v.has(r.product)) return false;
      if (f.from && r.date < f.from) return false;
      if (f.to && r.date > f.to) return false;
      return true;
    });
  }
  const withoutProducts = function (filters) { return Object.assign({}, filters, { products: null, brands: undefined, categories: undefined }); };

  // The rows behind a view: sales rows, listing rows (or null: use the sales rows' own
  // listing, an estimate) and category size rows.
  function parts(storeOrRows, filters) {
    const s = storeOf(storeOrRows);
    const f = filters || {};
    const rows = applyFilters(s.rows, f);
    let listing = null, estimate = false;
    if (s.listing) {
      if (!f.products) {
        listing = applyFilters(s.listing, f);
      } else {
        // Whole brand x category groups picked: the exact Excel rule over listing.json.
        // Single variants picked inside a group: listing of the selling rows (estimate).
        const picked = new Set(f.products);
        const plats = f.platforms ? new Set(f.platforms) : null;
        const groups = new Set(), keys = new Set();
        f.products.forEach(function (n) { const p = s.byProduct.get(n); if (p) { groups.add(p.group); keys.add(p.gkey); } });
        groups.forEach(function (g) {
          const all = s.groupProducts.get(g).filter(function (p) { return !plats || plats.has(p.platform); });
          if (!all.every(function (p) { return picked.has(p.product); })) estimate = true;
        });
        // f.brands / f.categories (null = not narrowed) say which brands and categories are picked,
        // so a whole brand also counts its categories that never sold, as the Excel rule does.
        if (!estimate) {
          const scoped = f.brands !== undefined || f.categories !== undefined;
          const b = f.brands ? new Set(f.brands) : null, c = f.categories ? new Set(f.categories) : null;
          listing = applyFilters(s.listing, withoutProducts(f)).filter(function (r) {
            return scoped ? (!b || b.has(r.brand)) && (!c || c.has(r.category)) : keys.has(r.gkey);
          });
        }
      }
    }
    let sizes = null;
    if (s.sizes) {
      // Category size only where the picked products sold (same platform, city, date, category).
      const sold = new Set();
      rows.forEach(function (r) { if (r.units > 0) sold.add(r.date + "|" + r.platform + "|" + r.city + "|" + r.category); });
      sizes = applyFilters(s.sizes, withoutProducts(f)).filter(function (r) { return sold.has(r.date + "|" + r.platform + "|" + r.city + "|" + r.category); });
    }
    return { rows: rows, listing: listing, sizes: sizes, listingEstimate: estimate };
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
      t.category_size_sp += r.category_size_sp || 0;
      t.osa_x_units += r.osa_x_units || 0;
      t.osa_units += r.osa_units || 0;
      t.listing_sum += r.listing_sum || 0;
      t.listing_count += r.listing_count || 0;
      if (r.units > 0) cities.add(r.city);
    });
    t.cities_where_sold = cities.size;
    return t;
  }

  // Totals for a view, with listing and category size from their own files when there are any.
  function totalsOf(pt) {
    const t = totals(pt.rows);
    if (pt.listing) {
      t.listing_sum = 0; t.listing_count = 0;
      pt.listing.forEach(function (r) { t.listing_sum += r.listing_sum; t.listing_count += r.listing_count; });
    }
    if (pt.sizes) {
      t.category_size_sp = 0;
      pt.sizes.forEach(function (r) { t.category_size_sp += r.category_size_sp; });
    }
    t.listing_estimate = pt.listingEstimate;
    return t;
  }

  // Totals per platform or per city in one pass over each list.
  function groupedTotals(pt, key) {
    const split = function (list) { return list ? groupBy(list, key) : null; };
    const rows = split(pt.rows), listing = split(pt.listing), sizes = split(pt.sizes);
    const out = new Map();
    rows.forEach(function (r, k) {
      out.set(k, totalsOf({ rows: r, listing: listing ? (listing.get(k) || []) : null,
        sizes: sizes ? (sizes.get(k) || []) : null, listingEstimate: pt.listingEstimate }));
    });
    return out;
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
      // True when single variants are picked: listing then covers only the rows that sold.
      ds_listing_estimate: !!t.listing_estimate,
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
  // HUFT units on the same platforms and dates, across all cities and all products.
  function topLine(records, filters) {
    const m = metricsFromTotals(totalsOf(parts(records, filters)));
    const base = totals(applyFilters(storeOf(records).rows, Object.assign({}, filters, { cities: null, products: null })));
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
    const pt = parts(records, filters);
    const all = totals(pt.rows);
    const out = [];
    groupedTotals(pt, "platform").forEach(function (t, platform) {
      const m = metricsFromTotals(t);
      m.platform = platform;
      m.share_of_units_pct = ratio(m.units_sold, all.units, 100);
      out.push(m);
    });
    out.sort(function (a, b) { return b.net_sales - a.net_sales; });
    return out;
  }

  // One row per city that sold, sorted by net sales, with each city's share of net sales.
  function cityTable(records, filters) {
    const pt = parts(records, filters);
    const all = totals(pt.rows);
    const byCity = groupBy(pt.rows, "city");
    const out = [];
    groupedTotals(pt, "city").forEach(function (t, city) {
      if (t.units <= 0) return;
      const rows = byCity.get(city);
      const m = metricsFromTotals(t);
      m.city = city;
      m.platforms = Array.from(new Set(rows.filter(function (r) { return r.units > 0; }).map(function (r) { return r.platform; }))).sort();
      m.share_of_net_sales_pct = ratio(m.net_sales, all.net_sales, 100);
      out.push(m);
    });
    out.sort(function (a, b) { return b.net_sales - a.net_sales; });
    return out;
  }

  // Platform mix: each platform's share of units sold.
  // Several platforms picked: shares among the picked ones, headline = the leader's share.
  // One platform picked: its share of units across allPlatforms (same other filters).
  function platformMix(records, filters, allPlatforms) {
    const picked = filters.platforms || [];
    const per = picked.map((p) => ({ platform: p, units: topLine(records, Object.assign({}, filters, { platforms: [p] })).units_sold }));
    const shares = {};
    if (per.length > 1) {
      const total = per.reduce((s, p) => s + p.units, 0);
      per.forEach((p) => { shares[p.platform] = total ? 100 * p.units / total : null; });
      if (!total) return { shares: shares, headline: null, lead: null, scope: "picked" };
      const lead = per.reduce((a, b) => (b.units > a.units ? b : a));
      return { shares: shares, headline: shares[lead.platform], lead: lead.platform, scope: "picked" };
    }
    const all = topLine(records, Object.assign({}, filters, { platforms: allPlatforms.slice() })).units_sold;
    const one = per.length ? per[0] : null;
    const value = one && all ? 100 * one.units / all : null;
    if (one) shares[one.platform] = value;
    return { shares: shares, headline: value, lead: value == null ? null : one.platform, scope: "all" };
  }

  global.HUFTMetrics = {
    toRecords: toRecords,
    makeSales: makeSales,
    applyFilters: applyFilters,
    totals: totals,
    metricsFromTotals: metricsFromTotals,
    topLine: topLine,
    platformMix: platformMix,
    platformTable: platformTable,
    cityTable: cityTable,
    supplyTotals: supplyTotals,
    supplyTopLine: supplyTopLine,
    supplyPlatformTable: supplyPlatformTable,
    supplyCityTable: supplyCityTable,
  };
})(typeof window !== "undefined" ? window : globalThis);
