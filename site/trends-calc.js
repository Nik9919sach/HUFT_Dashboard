// Trends page: the small sums the page does on numbers the API already gave it.
// No drawing and no data fetching here, so every function can be tested on its own
// (site/trends-calc-tests.js, in a browser or in Node).
// None of these work out a metric: net sales, discount, AOV and the rest come from the API,
// which uses Home's formulas. The one exception is averagePeriod, which divides sums of the
// API's own per period values (never an average of ratios).
(function (global) {
  "use strict";

  const DAY_MS = 86400000;
  const LOW_DAYS_FOR_BAND = 7;    // fewer shown periods than this: no usual range on discount
  const BREAKS = [[480, "xs"], [768, "sm"], [1024, "md"], [1600, "lg"]];

  const finite = (v) => v != null && typeof v === "number" && isFinite(v);
  const toMs = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
  const addDays = (iso, n) => new Date(toMs(iso) + n * DAY_MS).toISOString().slice(0, 10);
  const dayCount = (a, b) => Math.round((toMs(b) - toMs(a)) / DAY_MS) + 1;

  // ---------- dates ----------
  const PRESET_DAYS = { "7d": 7, "14d": 14, "30d": 30, "90d": 90 };
  // Last 7, 14, 30 or 90 days, ending on the last sales date, never before the first. "all": every sales date.
  function presetRange(id, salesDates) {
    if (!salesDates || !salesDates.length) return null;
    const sorted = salesDates.slice().sort();
    const last = sorted[sorted.length - 1], first = sorted[0];
    if (id === "all") return { from: first, to: last };
    const from = addDays(last, -(PRESET_DAYS[id] - 1));
    return { from: from < first ? first : from, to: last };
  }
  // Show by that fits a range: by day up to a month, by week up to about three months, then by month.
  const autoGrain = (days) => (days <= 31 ? "day" : days < 90 ? "week" : "month");
  // The same number of days, just before.
  function previousRange(from, to) {
    const n = dayCount(from, to);
    return { from: addDays(from, -n), to: addDays(from, -1) };
  }
  const hasPrevious = (salesDates, prevFrom) => !!(salesDates && salesDates.length) && salesDates.slice().sort()[0] <= prevFrom;

  // ---------- series ----------
  // Trailing average over w values. lead: the values just before, so the first days get a
  // full window too. null where the window is short or holds a missing value.
  function movingAverage(values, w, lead) {
    const all = (lead || []).concat(values);
    const off = all.length - values.length;
    return values.map((_, i) => {
      const j = off + i;
      if (j < w - 1) return null;
      let sum = 0;
      for (let k = j - w + 1; k <= j; k++) { if (!finite(all[k])) return null; sum += all[k]; }
      return sum / w;
    });
  }
  // The trailing w-day average for each day key, by calendar day: byDay maps a date to its value
  // (the days before the range included). A day missing from the window gives no average.
  function movingAverageByDate(keys, byDay, w) {
    return keys.map((k) => {
      let sum = 0;
      for (let i = 0; i < w; i++) { const v = byDay.get(addDays(k, -i)); if (!finite(v)) return null; sum += v; }
      return sum / w;
    });
  }
  // "4 to 17 Dec 2026", "20 Nov to 3 Dec 2026". omitYear: leave out that year when both ends are in it.
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dayLabel = (iso) => +iso.slice(8, 10) + " " + MON[+iso.slice(5, 7) - 1];
  function rangeText(from, to, omitYear) {
    const yf = from.slice(0, 4), yt = to.slice(0, 4);
    const tail = (y) => (omitYear != null && String(omitYear) === y ? "" : " " + y);
    if (from === to) return dayLabel(from) + tail(yt);
    if (yf !== yt) return dayLabel(from) + " " + yf + " to " + dayLabel(to) + " " + yt;
    if (from.slice(5, 7) === to.slice(5, 7)) return +from.slice(8, 10) + " to " + dayLabel(to) + tail(yt);
    return dayLabel(from) + " to " + dayLabel(to) + tail(yt);
  }
  // The previous period's value under each current period. Daily: by date, offset days back,
  // so a missing day stays empty. Weekly and monthly: by position.
  // perDay: the values add up over days (net sales, GMV, units). Then on weekly and monthly a
  // previous period with a different number of days is scaled to the current period's days
  // (its average per day times the current days), so a part month is compared fairly with a
  // full one. Ratios and counts of cities are never scaled.
  function alignPrevious(curPeriods, prevPeriods, prevValues, grain, offsetDays, perDay) {
    if (grain === "day") {
      const byKey = new Map(prevPeriods.map((p, i) => [p.key, prevValues[i]]));
      return curPeriods.map((p) => { const v = byKey.get(addDays(p.key, -offsetDays)); return finite(v) ? v : null; });
    }
    return curPeriods.map((p, i) => {
      const v = prevValues[i], q = prevPeriods[i];
      if (!finite(v)) return null;
      if (!perDay || !q || !p.from || !p.to || !q.from || !q.to) return v;
      const a = dayCount(p.from, p.to), b = dayCount(q.from, q.to);
      return a === b ? v : (v / b) * a;
    });
  }
  // True when alignPrevious scaled at least one period (a part period against one of other length).
  function scaledAny(curPeriods, prevPeriods, grain) {
    if (grain === "day") return false;
    return curPeriods.some((p, i) => { const q = prevPeriods[i]; return !!(q && p.from && q.from && dayCount(p.from, p.to) !== dayCount(q.from, q.to)); });
  }
  // The days a whole week or month holds, for its table row ("1 to 31 Oct", "30 Nov to 6 Dec").
  // Days and part periods need none: their label already names the days.
  function periodDates(p, grain) {
    if (grain === "day" || p.part || !p.from || !p.to || p.from === p.to) return "";
    return p.from.slice(5, 7) === p.to.slice(5, 7) ? +p.from.slice(8, 10) + " to " + dayLabel(p.to) : dayLabel(p.from) + " to " + dayLabel(p.to);
  }
  // A part period's label says which days it holds: "Dec 2026, 1 to 29", "Week of 28 Dec, 28 to 29 Dec".
  // A full period keeps its own label.
  function partLabel(p, grain) {
    if (!p.part || grain === "day" || !p.from || !p.to) return p.label;
    const d = (iso) => String(+iso.slice(8, 10));
    if (grain === "month") return p.label + ", " + (p.from === p.to ? d(p.from) : d(p.from) + " to " + d(p.to));
    return p.label + ", " + (p.from === p.to ? dayLabel(p.from) : (p.from.slice(5, 7) === p.to.slice(5, 7) ? d(p.from) : dayLabel(p.from)) + " to " + dayLabel(p.to));
  }

  // ---------- usual range ----------
  function percentile(values, p) {
    const xs = values.filter(finite).sort((a, b) => a - b);
    if (!xs.length) return null;
    const h = (xs.length - 1) * p, lo = Math.floor(h);
    return lo + 1 < xs.length ? xs[lo] + (h - lo) * (xs[lo + 1] - xs[lo]) : xs[lo];
  }
  function usualBand(values, minCount) {
    if (values.filter(finite).length < (minCount || LOW_DAYS_FOR_BAND)) return null;
    return { lo: percentile(values, 0.25), hi: percentile(values, 0.75) };
  }
  const aboveBand = (values, band) => (band ? values.map((v, i) => (finite(v) && v > band.hi ? i : -1)).filter((i) => i >= 0) : []);

  // ---------- movers ----------
  // Net sales by city now and before. A city missing from one period counts as zero there.
  // Kept when either period reaches min. Top n risers and top n fallers.
  function rankMovers(nowRows, prevRows, opts) {
    const min = opts && opts.min != null ? opts.min : 0, n = (opts && opts.n) || 8;
    const map = new Map();
    const at = (city) => map.get(city) || map.set(city, { city: city, now: 0, prev: 0 }).get(city);
    (nowRows || []).forEach((r) => { at(r.city).now = r.net_sales || 0; });
    (prevRows || []).forEach((r) => { at(r.city).prev = r.net_sales || 0; });
    const rows = Array.from(map.values()).filter((r) => Math.max(r.now, r.prev) >= min)
      .map((r) => ({ city: r.city, now: r.now, prev: r.prev, change: r.now - r.prev, pct: r.prev > 0 ? (100 * (r.now - r.prev)) / r.prev : null }));
    const byName = (a, b) => (a.city < b.city ? -1 : a.city > b.city ? 1 : 0);
    return {
      risers: rows.filter((r) => r.change > 0).sort((a, b) => b.change - a.change || byName(a, b)).slice(0, n),
      fallers: rows.filter((r) => r.change < 0).sort((a, b) => a.change - b.change || byName(a, b)).slice(0, n),
    };
  }

  // ---------- heatmap ----------
  // One scale for all shown cells, rounded out to fives. bin(v): 0 (lightest) to steps-1, -1 for no value.
  // Heatmap cell text. Wide cells show one decimal. Narrow cells show a whole number, but a value on the
  // wrong side of the low line never rounds onto the line (79.6 under an 80% line reads 79, not 80).
  function cellLabel(v, low, wide) {
    if (v == null || !isFinite(v)) return "";
    if (wide) return (Math.round(v * 10) / 10).toFixed(1);
    let r = Math.round(v);
    if (low && low.below != null && v < low.below && r >= low.below) r = Math.floor(v);
    if (low && low.above != null && v > low.above && r <= low.above) r = Math.ceil(v);
    return String(r);
  }

  // Width of one heatmap cell: as wide as the space allows, never wider than the card. Below 4 px the grid scrolls.
  // Custom dates kept inside the data, so a range past the last day never compares a few days with many.
  function clampToData(from, to, dates) {
    const d = dates || [];
    if (!d.length) return { from: from, to: to, clamped: false, none: true };
    const first = d[0], last = d[d.length - 1];
    if (from > last || to < first) return { from: from, to: to, clamped: false, none: true };
    const a = from < first ? first : from, b = to > last ? last : to;
    return { from: a, to: b, clamped: a !== from || b !== to, none: false };
  }
  // The note under the tree. Quiet when net sales held steady (within 2%), as the headline says.
  function treeNote(pathLen, ratio) {
    if (pathLen < 2 || !finite(ratio) || Math.abs(ratio - 1) < 0.02) return null;
    return "The orange path shows where most of the " + (ratio > 1 ? "rise" : "fall") + " came from.";
  }
  // One line a screen reader says for a time chart.
  function lineSummary(name, labels, values, fmt) {
    const pts = [];
    (values || []).forEach((v, i) => { if (finite(v)) pts.push({ v: v, l: labels[i] }); });
    if (!pts.length) return name + ": no numbers in the picked dates.";
    const hi = pts.reduce((a, b) => (b.v > a.v ? b : a)), lo = pts.reduce((a, b) => (b.v < a.v ? b : a));
    const f = pts[0], l = pts[pts.length - 1];
    return name + " from " + fmt(f.v) + " on " + f.l + " to " + fmt(l.v) + " on " + l.l + ". Highest " + fmt(hi.v) + " on " + hi.l + ", lowest " + fmt(lo.v) + " on " + lo.l + ".";
  }
  // Cities that moved, one list: the biggest rise first, the biggest fall last.
  function moverList(risers, fallers) {
    return (risers || []).slice().concat((fallers || []).slice().reverse());
  }
  // The change scale: always holds zero and every change, on round steps of 1, 2 or 5.
  function changeDomain(changes) {
    const v = (changes || []).filter(finite);
    if (!v.length) return { lo: -1, hi: 1, ticks: [0] };
    const min = Math.min(0, Math.min.apply(null, v)), max = Math.max(0, Math.max.apply(null, v));
    const raw = (max - min) / 5 || 1, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 5, 10].map((m) => m * mag).find((x) => x >= raw);
    const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
    const ticks = [];
    for (let t = lo; t <= hi + step / 2; t += step) ticks.push(Math.round(t / step) * step);
    return { lo: lo, hi: hi, ticks: ticks };
  }
  function heatCellWidth(inner, labelW, n) {
    if (!n) return 0;
    return Math.max(12, Math.floor((inner - labelW) / n));
  }

  function heatScale(values, steps) {
    const xs = values.filter(finite);
    const k = steps || 7;
    if (!xs.length) return { lo: null, hi: null, steps: k, bin: () => -1 };
    let lo = Math.floor(Math.min.apply(null, xs) / 5) * 5, hi = Math.ceil(Math.max.apply(null, xs) / 5) * 5;
    if (hi === lo) hi = lo + 5;
    return { lo: lo, hi: hi, steps: k, bin: (v) => (finite(v) ? Math.max(0, Math.min(k - 1, Math.floor(((v - lo) / (hi - lo)) * k))) : -1) };
  }

  // ---------- change badges ----------
  // def: { fmt, neutral, lowerBetter }. Percentages change in points, the rest in %.
  function change(def, a, b) {
    if (!finite(a) || !finite(b)) return null;
    const points = def.fmt === "pct";
    if (!points && b === 0) return null;
    const diff = points ? a - b : (100 * (a - b)) / Math.abs(b);
    if (!finite(diff)) return null;
    if (Math.abs(diff) < 0.05) return { text: "No change", tone: "flat", diff: diff };
    const up = diff > 0;
    const tone = def.neutral ? "flat" : up === !def.lowerBetter ? "good" : "bad";
    return { text: (up ? "▲ " : "▼ ") + Math.abs(diff).toFixed(1) + (points ? " pts" : "%"), tone: tone, diff: diff };
  }

  // ---------- the net sales tree ----------
  // Net sales = Orders x AOV, AOV = ASP x ATQ, so the log changes add up. At each fork the path
  // takes the part that moved most in the same direction as its parent.
  const logChange = (now, prev, k) => (finite(now[k]) && finite(prev[k]) && now[k] > 0 && prev[k] > 0 ? Math.log(now[k] / prev[k]) : null);
  function pickPart(parent, parts) {
    const ok = parts.filter((p) => p.d != null);
    if (!ok.length) return null;
    const same = ok.filter((p) => parent == null || Math.sign(p.d) === Math.sign(parent) || p.d === 0);
    const pool = same.length ? same : ok;
    return pool.reduce((a, b) => (Math.abs(b.d) > Math.abs(a.d) ? b : a));
  }
  function treePath(now, prev) {
    if (!now || !prev) return [];
    const dNet = logChange(now, prev, "net_sales");
    if (dNet == null) return [];
    const first = pickPart(dNet, [{ k: "orders", d: logChange(now, prev, "cities_where_sold") }, { k: "aov", d: logChange(now, prev, "aov") }]);
    if (!first) return ["net"];
    if (first.k === "orders") return ["net", "orders"];
    const second = pickPart(first.d, [{ k: "asp", d: logChange(now, prev, "asp") }, { k: "atq", d: logChange(now, prev, "atq") }]);
    return second ? ["net", "aov", second.k] : ["net", "aov"];
  }

  // ---------- average period (the opened Orders, AOV, ATQ and ASP charts) ----------
  // From sums of the per period values, never by averaging ratios.
  function averagePeriod(key, s) {
    const net = s.net_sales || [], units = s.units_sold || [], cities = s.cities_where_sold || [];
    let n = 0, sn = 0, su = 0, sc = 0;
    cities.forEach((c, i) => {
      if (!finite(c) || c <= 0) return;
      n++; sc += c; sn += finite(net[i]) ? net[i] : 0; su += finite(units[i]) ? units[i] : 0;
    });
    if (!n) return null;
    if (key === "orders") return sc / n;
    if (key === "aov") return sn / sc;
    if (key === "atq") return su / sc;
    if (key === "asp") return su ? sn / su : null;
    return sn / n;
  }

  // ---------- headline cards ----------
  // Three sentences in words: net sales and what drove it, discount, stock. No numbers that the
  // tiles or the tree show. in: { now, prev, platformsNow, platformsPrev, days, off }.
  const DRIVER = {
    orders: { up: "more orders", down: "fewer orders", sayUp: "More cities bought HUFT", sayDown: "Fewer cities bought HUFT", other: "the number of orders" },
    atq: { up: "bigger orders", down: "smaller orders", sayUp: "Each order had more units", sayDown: "Each order had fewer units", other: "units per order" },
    asp: { up: "higher prices", down: "lower prices", sayUp: "Each unit sold for more", sayDown: "Each unit sold for less", other: "prices per unit" },
  };
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const joinAnd = (list) => (list.length < 2 ? list.join("") : list.slice(0, -1).join(", ") + " and " + list[list.length - 1]);
  function netHeadline(now, prev, days) {
    if (!(prev.net_sales > 0)) {
      if (now.net_sales > 0) return { tone: "info", icon: "crown", title: "Net sales started", text: "There were no sales in the previous " + days + " days." };
      return { tone: "info", icon: "crown", title: "No sales in either period", text: "Try a longer range or all cities." };
    }
    const chg = now.net_sales / prev.net_sales - 1;
    if (!finite(chg) || Math.abs(chg) < 0.02) return { tone: "info", icon: "crown", title: "Net sales held steady", text: "Within 2% of the previous " + days + " days." };
    const path = treePath(now, prev);
    const k = path[path.length - 1];
    const d = DRIVER[k];
    const word = chg > 0 ? "rose" : "fell";
    if (!d) return { tone: "info", icon: "crown", title: "Net sales " + word, text: "Compared with the previous " + days + " days." };
    const up = logChange(now, prev, k === "orders" ? "cities_where_sold" : k) > 0;
    const others = Object.keys(DRIVER).filter((x) => x !== k).map((x) => DRIVER[x].other);
    return { tone: "info", icon: "crown", title: "Net sales " + word + ", mostly through " + (up ? d.up : d.down),
      text: (up ? d.sayUp : d.sayDown) + ". " + cap(joinAnd(others)) + " moved less." };
  }
  function discountHeadline(now, prev, pn, pp, days) {
    const d = now.discount_pct - prev.discount_pct;
    if (!finite(d) || Math.abs(d) < 0.5) return { tone: "info", icon: "percent", title: "Discount held steady", text: "Within half a point of the previous " + days + " days." };
    const before = new Map(pp.map((p) => [p.platform, p.m.discount_pct]));
    const moves = pn.filter((p) => finite(p.m.discount_pct) && finite(before.get(p.platform)))
      .map((p) => ({ name: p.platform, d: p.m.discount_pct - before.get(p.platform) }));
    const most = moves.length > 1 ? moves.reduce((a, b) => (Math.abs(b.d) > Math.abs(a.d) ? b : a)) : null;
    return { tone: "info", icon: "percent", title: "Discount went " + (d > 0 ? "up" : "down"),
      text: most ? most.name + " moved it the most." : "Compared with the previous " + days + " days." };
  }
  function stockHeadline(pn, pp) {
    const before = new Map(pp.map((p) => [p.platform, p.m.weighted_osa_pct]));
    const moves = pn.filter((p) => finite(p.m.weighted_osa_pct) && finite(before.get(p.platform)))
      .map((p) => ({ name: p.platform, d: p.m.weighted_osa_pct - before.get(p.platform) }));
    if (!moves.length) return { tone: "info", icon: "shelf", title: "No stock data to compare", text: "Weighted OSA is missing in one of the two periods." };
    const fell = moves.filter((m) => m.d <= -1).sort((a, b) => a.d - b.d);
    if (fell.length) {
      const rest = moves.filter((m) => m.d > -1).map((m) => m.name);
      const text = fell.length > 1 ? "It slipped on " + joinAnd(fell.slice(1).map((m) => m.name)) + " too." : rest.length ? joinAnd(rest) + " held." : "Compared with the previous period.";
      return { tone: "watch", icon: "shelf", title: "Stock slipped on " + fell[0].name, text: text };
    }
    if (moves.every((m) => m.d >= 1)) {
      return { tone: "info", icon: "shelf", title: "Stock improved" + (moves.length === 1 ? " on " + moves[0].name : ""),
        text: moves.length === 1 ? "Weighted OSA rose." : "Weighted OSA rose on every picked platform." };
    }
    const rose = moves.filter((m) => m.d >= 1).sort((a, b) => b.d - a.d);
    if (rose.length) {
      return { tone: "info", icon: "shelf", title: "Stock improved on " + joinAnd(rose.map((m) => m.name)),
        text: joinAnd(moves.filter((m) => m.d < 1).map((m) => m.name)) + " held." };
    }
    return { tone: "info", icon: "shelf", title: "Stock held steady", text: "Weighted OSA stayed within a point on " + (moves.length === 1 ? moves[0].name : "every platform") + "." };
  }
  function headlines(x) {
    // Nothing to compare: one quiet line, not a card.
    if (x.off) return [{ note: true, tone: "info", title: "Compare is off", text: "Compare is off, so changes are hidden. Turn it back on to see what changed." }];
    if (!x.now || !x.prev) return [{ note: true, tone: "info", title: "Nothing to compare yet", text: "There is nothing earlier to compare with for the previous " + x.days + " days yet, so changes are hidden." }];
    return [netHeadline(x.now, x.prev, x.days), discountHeadline(x.now, x.prev, x.platformsNow || [], x.platformsPrev || [], x.days),
      stockHeadline(x.platformsNow || [], x.platformsPrev || [])];
  }

  // ---------- layout helpers ----------
  function sizeClass(w) {
    for (let i = 0; i < BREAKS.length; i++) if (w < BREAKS[i][0]) return BREAKS[i][1];
    return "xl";
  }
  // Show every k-th axis label so labels sit at least minGap px apart.
  const labelEvery = (n, width, minGap) => Math.max(1, Math.ceil((n * (minGap || 56)) / Math.max(width, 1)));
  function labelPoints(values) {
    let hi = -1, lo = -1, last = -1;
    values.forEach((v, i) => {
      if (!finite(v)) return;
      if (hi < 0 || v > values[hi]) hi = i;
      if (lo < 0 || v < values[lo]) lo = i;
      last = i;
    });
    return { hi: hi, lo: lo, last: last };
  }
  // Labels at the line ends: keep them gap px apart, inside [top, bottom], in the given order.
  function spreadLabels(ys, gap, top, bottom) {
    const order = ys.map((y, i) => ({ y: y, i: i })).sort((a, b) => a.y - b.y);
    for (let k = 1; k < order.length; k++) if (order[k].y - order[k - 1].y < gap) order[k].y = order[k - 1].y + gap;
    const over = order.length ? order[order.length - 1].y - bottom : 0;
    if (over > 0) {
      order[order.length - 1].y = bottom;
      for (let k = order.length - 2; k >= 0; k--) if (order[k + 1].y - order[k].y < gap) order[k].y = order[k + 1].y - gap;
    }
    order.forEach((o) => { if (o.y < top) o.y = top; });
    const out = [];
    order.forEach((o) => { out[o.i] = o.y; });
    return out;
  }

  // ---------- numbers ----------
  const grouped = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const upTo2 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
  // Axis and label numbers: lakh (L) and crore (Cr), ₹ for money. Full numbers stay in tooltips and tables.
  function shortNum(v, money) {
    if (!finite(v)) return "–";
    const sign = v < 0 ? "-" : "", a = Math.abs(v), r = money ? "₹" : "";
    if (a >= 1e7) return sign + r + upTo2.format(a / 1e7) + " Cr";
    if (a >= 1e5) return sign + r + upTo2.format(a / 1e5) + " L";
    return sign + r + grouped.format(a);
  }

  // ---------- table view and Copy data ----------
  const cell = (s) => String(s).replace(/[\t\r\n]+/g, " ");
  function tableOf(periods, series, fmt, firstCol) {
    return {
      header: [firstCol || "Day"].concat(series.map((s) => cell(s.name) + (s.unit ? " (" + s.unit + ")" : ""))),
      rows: periods.map((p, i) => [cell(p.label) + (p.dates ? ", " + p.dates : "") + (p.part ? " (part)" : "")].concat(series.map((s) => cell((s.fmt || fmt)(s.values[i]))))),
    };
  }
  const tsv = (t) => [t.header].concat(t.rows).map((r) => r.map(cell).join("\t")).join("\n");

  // ---------- platform mix ----------
  // Bands for a 100% stack, one list per period. One platform picked: its share of all platforms,
  // with the rest as Other platforms. A period with no value has no bands.
  function stackShares(names, shares) {
    const n = Math.max.apply(null, names.map((p) => (shares[p] || []).length).concat([0]));
    const out = [];
    for (let i = 0; i < n; i++) {
      const vals = names.map((p) => (shares[p] || [])[i]);
      if (!vals.some(finite)) { out.push([]); continue; }
      let y = 0;
      const bands = names.map((p, j) => { const v = finite(vals[j]) ? vals[j] : 0; const b = { name: p, y0: y, y1: y + v }; y += v; return b; });
      if (names.length === 1 && y < 100) bands.push({ name: "Other platforms", y0: y, y1: 100 });
      out.push(bands);
    }
    return out;
  }

  global.HUFTTrendCalc = {
    DAY_MS: DAY_MS, LOW_DAYS_FOR_BAND: LOW_DAYS_FOR_BAND,
    addDays: addDays, dayCount: dayCount, autoGrain: autoGrain, presetRange: presetRange, previousRange: previousRange, hasPrevious: hasPrevious,
    movingAverage: movingAverage, movingAverageByDate: movingAverageByDate, rangeText: rangeText, dayLabel: dayLabel, alignPrevious: alignPrevious, scaledAny: scaledAny, partLabel: partLabel, periodDates: periodDates, percentile: percentile, usualBand: usualBand, aboveBand: aboveBand,
    rankMovers: rankMovers, heatScale: heatScale, cellLabel: cellLabel, heatCellWidth: heatCellWidth, clampToData: clampToData, moverList: moverList, changeDomain: changeDomain, treeNote: treeNote, lineSummary: lineSummary, change: change, treePath: treePath, averagePeriod: averagePeriod,
    headlines: headlines, sizeClass: sizeClass, labelEvery: labelEvery, labelPoints: labelPoints, spreadLabels: spreadLabels,
    shortNum: shortNum, tableOf: tableOf, tsv: tsv, stackShares: stackShares,
  };
})(typeof window !== "undefined" ? window : globalThis);
