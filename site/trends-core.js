// Trends page logic: split the chosen dates into days, weeks or months, then work out
// Home's metrics for each period. No drawing here. Every ratio comes from HUFTMetrics,
// which works it out from totals, never by averaging ratios.
(function (global) {
  "use strict";

  const MIN_MONTHS = 3;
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

  function salesSeries(store, filters, periodList, allPlatforms) {
    const M = global.HUFTMetrics;
    return periodList.map((period) => {
      const f = within(filters, period);
      const top = M.topLine(store, f);
      const perPlatform = {};
      (filters.platforms || []).forEach((p) => { perPlatform[p] = M.topLine(store, Object.assign({}, f, { platforms: [p] })); });
      return { period: period, top: top.units_sold > 0 ? top : null, perPlatform: perPlatform, mix: M.platformMix(store, f, allPlatforms) };
    });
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
