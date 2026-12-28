// Loading look and motion for every page (28 Dec 2026): the grey skeleton boxes shown while numbers
// load, the Home card trend lines (look A) and rings and bars (look C), and the dates each page opens on.
// Plain functions only, so Node can test them (tests/js/run-look-tests.js). Drawing stays in each page.
// Every animation runs once per load, in under about a second, and none runs when the device asks
// for reduced motion (or in screenshot mode).
(function (g) {
  "use strict";
  const finite = (v) => typeof v === "number" && isFinite(v);

  function reduced() {
    try {
      if (g.document && g.document.body && g.document.body.classList.contains("shot")) return true;
      return !!(g.matchMedia && g.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (e) { return false; }
  }

  // ---------- Home card look: A (trend line and change chip) or C (rings and bars) ----------
  // ?look=c or ?look=a in the address picks one and remembers it; otherwise the last pick, or A.
  function homeLook(search, stored) {
    const m = /[?&]look=([ac])\b/i.exec(search || "");
    if (m) return m[1].toLowerCase();
    return stored === "c" ? "c" : "a";
  }

  // ---------- dates ----------
  const DAY = 86400000;
  const toMs = (iso) => Date.parse(iso + "T00:00:00Z");
  const toIso = (ms) => new Date(ms).toISOString().slice(0, 10);
  const addDays = (iso, n) => toIso(toMs(iso) + n * DAY);
  const dayCount = (a, b) => Math.round((toMs(b) - toMs(a)) / DAY) + 1;
  // The same number of days just before the picked ones.
  function previousRange(from, to) {
    const n = dayCount(from, to);
    return { from: addDays(from, -n), to: addDays(from, -1), days: n };
  }
  // Home opens on the latest week: the 7 days that end on the last sales day.
  function latestWeek(salesDates) {
    const sd = salesDates || [];
    if (!sd.length) return null;
    const last = sd[sd.length - 1], from = addDays(last, -6);
    return { from: from < sd[0] ? sd[0] : from, to: last };
  }
  // Trends opens on the latest month: the calendar month of the last sales day, from its 1st.
  // When that month has fewer than 7 days of sales so far, the last 30 days instead.
  function latestMonth(salesDates) {
    const sd = salesDates || [];
    if (!sd.length) return null;
    const last = sd[sd.length - 1], start = last.slice(0, 7) + "-01";
    const inMonth = sd.filter((d) => d >= start && d <= last).length;
    let from = inMonth >= 7 ? start : addDays(last, -29);
    if (from < sd[0]) from = sd[0];
    return { from: from, to: last };
  }

  // ---------- change chip ----------
  // def: { fmt, lowerBetter, neutral }. Points for a %, otherwise % change. Same rule as Trends' badges.
  function change(def, now, prev) {
    if (!finite(now) || !finite(prev)) return null;
    const points = def.fmt === "pct";
    if (!points && prev === 0) return null;
    const diff = points ? now - prev : (100 * (now - prev)) / Math.abs(prev);
    if (!finite(diff)) return null;
    if (Math.abs(diff) < 0.05) return { text: "No change", tone: "flat", diff: diff };
    const up = diff > 0;
    const tone = def.neutral ? "flat" : up === !def.lowerBetter ? "good" : "bad";
    const size = Math.abs(diff);
    return { text: (up ? "▲ " : "▼ ") + (size >= 100 ? Math.round(size) : size.toFixed(1)) + (points ? " pts" : "%"), tone: tone, diff: diff };
  }

  // ---------- small shapes ----------
  // A line through the values in a W x H box (gaps stay gaps), and the area under it.
  function sparkPath(values, W, H, pad) {
    const p = pad == null ? 2 : pad;
    const vals = (values || []).map((v) => (finite(v) ? v : null));
    const xs = vals.filter((v) => v != null);
    if (xs.length < 2) return null;
    let lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs);
    if (hi === lo) { lo -= 1; hi += 1; }
    const n = vals.length;
    const X = (i) => (n > 1 ? (i * W) / (n - 1) : W / 2);
    const Y = (v) => p + (H - 2 * p) * (1 - (v - lo) / (hi - lo));
    let d = "", pen = false, first = -1, last = -1;
    vals.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += (pen ? " L" : (d ? " M" : "M")) + X(i).toFixed(2) + "," + Y(v).toFixed(2);
      pen = true;
      if (first < 0) first = i;
      last = i;
    });
    const area = d + " L" + X(last).toFixed(2) + "," + H + " L" + X(first).toFixed(2) + "," + H + " Z";
    return { line: d, area: area, x: X(last), y: Y(vals[last]) };
  }
  // The last n values as bar heights from 0.12 to 1 (look C). A gap is a short stub.
  function barHeights(values, n) {
    const vals = (values || []).slice(-(n || 7));
    const xs = vals.filter(finite);
    if (!xs.length) return [];
    const hi = Math.max.apply(null, xs.map(Math.abs)) || 1;
    return vals.map((v) => (finite(v) ? Math.max(0.12, Math.abs(v) / hi) : 0.06));
  }
  // A ring's filled share for a % (0 to 100), clamped.
  const ringShare = (v) => (finite(v) ? Math.max(0, Math.min(1, v / 100)) : 0);

  const api = { reduced, homeLook, previousRange, latestWeek, latestMonth, change, sparkPath, barHeights, ringShare, addDays, dayCount };
  g.HUFTLook = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
