// Trends page logic: split the chosen dates into days, weeks or months, then work out
// Home's metrics for each period. No drawing here. Every ratio comes from HUFTMetrics,
// which works it out from totals, never by averaging ratios.
(function (global) {
  "use strict";

  // Monthly works for any range that holds data (22 Dec 2026). A month cut short is a part month.
  // api/metrics.py MIN_MONTHS must stay the same (tests/api/test_monthly_view.py checks it).
  const MIN_MONTHS = 1;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAY_MS = 86400000;

  const toMs = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
  const fromMs = (ms) => new Date(ms).toISOString().slice(0, 10);
  const dayLabel = (iso) => String(+iso.slice(8, 10)) + " " + MONTHS[+iso.slice(5, 7) - 1];

  // The calendar period (key, label, first day, last day) that holds one date.
  function calendarOf(iso, grain) {
    if (grain === "day") return { key: iso, label: dayLabel(iso), start: iso, end: iso };
    if (grain === "week") {
      const ms = toMs(iso);
      const sinceMonday = (new Date(ms).getUTCDay() + 6) % 7;
      const start = fromMs(ms - sinceMonday * DAY_MS);
      return { key: start, label: "Week of " + dayLabel(start), start: start, end: fromMs(toMs(start) + 6 * DAY_MS) };
    }
    const y = +iso.slice(0, 4), m = +iso.slice(5, 7);
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
    const mm = iso.slice(5, 7);
    return { key: iso.slice(0, 7), label: MONTHS[m - 1] + " " + y, start: iso.slice(0, 7) + "-01", end: iso.slice(0, 7) + "-" + String(last).padStart(2, "0") };
  }

  // Periods that hold at least one of the dates inside [from, to]. Each period is clipped to
  // [from, to] and to the first and last of the dates; part is true when that cut it short.
  function periods(dates, grain, from, to) {
    const inside = dates.filter((d) => d >= from && d <= to).sort();
    const first = dates.length ? dates.reduce((a, b) => (b < a ? b : a)) : null;
    const last = dates.length ? dates.reduce((a, b) => (b > a ? b : a)) : null;
    const seen = new Map();
    inside.forEach((d) => { const c = calendarOf(d, grain); if (!seen.has(c.key)) seen.set(c.key, c); });
    return Array.from(seen.values()).map((c) => {
      const pf = [c.start, from, first].reduce((a, b) => (b > a ? b : a));
      const pt = [c.end, to, last].reduce((a, b) => (b < a ? b : a));
      return { key: c.key, label: c.label, from: pf, to: pt, part: pf > c.start || pt < c.end };
    });
  }

  function monthsCovered(dates) {
    return new Set(dates.map((d) => d.slice(0, 7))).size;
  }

  const within = (filters, period) => Object.assign({}, filters, { from: period.from, to: period.to });

  // Periods already worked out are kept per store and filters, so going back to a grain or
  // filter seen before does no work again (the rows never change once loaded).
  const seriesCache = new WeakMap();
  const CACHE_MAX = 2000;
  function salesSeries(store, filters, periodList, allPlatforms) {
    let cache = seriesCache.get(store);
    if (!cache || cache.size > CACHE_MAX) { cache = new Map(); seriesCache.set(store, cache); }
    return periodList.map((period) => {
      const key = JSON.stringify([within(filters, period), allPlatforms]);
      if (!cache.has(key)) cache.set(key, salesOfPeriod(store, filters, period, allPlatforms));
      return Object.assign({ period: period }, cache.get(key));
    });
  }
  // Each period works on only its own rows (HUFTMetrics.sliceDates, which groups the rows by
  // date once and keeps that), so the time follows the rows in the period, not all rows.
  // The values are the same as HUFTMetrics on the whole store with the period as the date range.
  function salesOfPeriod(store, filters, period, allPlatforms) {
    const M = global.HUFTMetrics;
    const f = within(filters, period);
    const top = M.topLine(M.sliceDates(store, period.from, period.to, filters.platforms), f);
    const perPlatform = {};
    (filters.platforms || []).forEach((p) => {
      perPlatform[p] = M.topLine(M.sliceDates(store, period.from, period.to, [p]), Object.assign({}, f, { platforms: [p] }));
    });
    // Platform mix from the units above (Home's own rule in HUFTMetrics.platformMixOf). One
    // platform picked: its share of units on every platform, from the sales rows alone.
    const mix = M.platformMixOf(filters.platforms || [], (p) => perPlatform[p].units_sold, () => {
      const salesOnly = { rows: M.sliceDates(store.rows || store, period.from, period.to).rows, listing: null, sizes: null };
      return M.topLine(salesOnly, Object.assign({}, f, { platforms: allPlatforms.slice() })).units_sold;
    });
    return { top: top.units_sold > 0 ? top : null, perPlatform: perPlatform, mix: mix };
  }

  function supplySeries(records, filters, periodList, supplyPlatforms) {
    const M = global.HUFTMetrics;
    const platforms = (filters.platforms || supplyPlatforms).filter((p) => supplyPlatforms.indexOf(p) >= 0);
    return periodList.map((period) => {
      const f = Object.assign(within(filters, period), { platforms: platforms });
      const perPlatform = {};
      platforms.forEach((p) => { perPlatform[p] = M.supplyTopLine(records, Object.assign({}, f, { platforms: [p] })); });
      return { period: period, top: M.supplyTopLine(records, f), perPlatform: perPlatform };
    });
  }

  global.HUFTTrends = {
    MIN_MONTHS: MIN_MONTHS,
    periods: periods,
    monthsCovered: monthsCovered,
    salesSeries: salesSeries,
    supplySeries: supplySeries,
  };
})(typeof window !== "undefined" ? window : globalThis);
