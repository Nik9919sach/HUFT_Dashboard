// Trends page drawing: React + Recharts (site/vendor/), written with htm so no build step is needed.
// trends.js owns the data (API calls) and the controls. This file only draws what it is given.
//   HUFTTrendView.headlines(el, props)  up to four headline cards (api/insights.py), in Home's insight style
//   HUFTTrendView.kpis(el, props)       four tiles: GMV at MRP, Units sold, Discount, Weighted OSA
//   HUFTTrendView.tree(el, props)       the net sales tree as boxes, a click opens one metric's chart
//   HUFTTrendView.mix(el, p)            platform mix, 100% stacked area of unit share
//   HUFTTrendView.discount(el, p)       discount lines with the usual range band
//   HUFTTrendView.supply(el, p)         ordered vs received with the gap, fill rate under it
//   HUFTTrendView.heat(el, p)           availability heatmap, platform rows (plain SVG)
//   HUFTTrendView.movers(el, p)         cities that moved, dumbbells (plain SVG)
// Every point, cell and table value is the API's number for that period. The 7-day average, the
// usual range and the average day are the only things worked out here (site/trends-calc.js).
(function () {
  "use strict";
  const R = window.React, RD = window.ReactDOM, RC = window.Recharts, C = window.HUFTTrendCalc;
  const html = window.htm.bind(R.createElement);
  const { useState, useRef, useEffect, useLayoutEffect, useMemo, memo } = R;
  const { ComposedChart, Line, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceArea, ReferenceLine, ReferenceDot, Customized } = RC;

  // ---------- colours (styles.css --chart-*, with the same values as fallbacks) ----------
  const css = (name, fallback) => {
    try { return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback; } catch (e) { return fallback; }
  };
  const CH = {
    main: css("--chart-main", "#d8692e"), soft: css("--chart-main-soft", "#f0bf9f"), ghost: css("--chart-ghost", "#9a958e"),
    good: css("--chart-good", "#3d8a6a"), bad: css("--chart-bad", "#b5534a"), loss: css("--chart-loss", "rgba(181, 83, 74, 0.13)"),
    band: css("--chart-band", "rgba(216, 105, 46, 0.10)"), ink: css("--ink", "#151515"), text2: css("--text-2", "#5c5c5c"),
    grid: css("--chart-grid", "#ebe9e5"), line2: css("--chart-line2", "#d6d3cd"), surface: "#ffffff",
    font: "Rubik, system-ui, sans-serif",
    platform: { Blinkit: "#2e7a5e", Zepto: "#8473c6", Instamart: "#d27a97", "Other platforms": "#d6d3cd" },
    metric: { net: "#d8692e", orders: "#4a76b0", aov: "#3f8f8a", asp: "#a7832e", atq: "#8a74c4",
      gmv_mrp: "#d8692e", units_sold: "#4a76b0", discount_pct: "#a7832e", weighted_osa_pct: "#3f8f8a" },
    heat: ["#eef2f6", "#d6e0ea", "#b8c9da", "#96afc6", "#7593b0", "#587896", "#3e5d79"],
  };
  const MOTION = !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const ANIM_MS = 800;              // Recharts' own line and area draws, kept under a second
  const SYNC = "huft-trends";       // hover a day on one time chart, every time chart shows it
  const TICK = { fontSize: 12, fill: CH.text2, fontFamily: CH.font };

  // ---------- formats (Home's, Indian grouping) ----------
  const inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec1 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const ok = (v) => v != null && isFinite(v);
  const F = (window.HUFT_UI && window.HUFT_UI.FMT) || {
    money: (v) => (ok(v) ? "₹" + inr0.format(Math.round(v)) : "–"), whole: (v) => (ok(v) ? inr0.format(Math.round(v)) : "–"),
    one: (v) => (ok(v) ? dec1.format(v) : "–"), pct: (v) => (ok(v) ? dec1.format(v) + "%" : "–"),
  };
  const AXIS = {
    money: (v) => C.shortNum(v, true), whole: (v) => C.shortNum(v, false),
    one: (v) => (Math.abs(v) >= 1e5 ? C.shortNum(v, false) : dec1.format(v)), pct: (v) => (Number.isInteger(v) ? inr0 : dec1).format(v) + "%",
  };
  const lastOf = (vals) => { for (let i = (vals || []).length - 1; i >= 0; i--) if (ok(vals[i])) return vals[i]; return null; };

  // ---------- shared hover day (Recharts charts sync themselves; the heatmap listens here) ----------
  const hover = { label: null, subs: new Set(), set(l) { if (l === this.label) return; this.label = l; this.subs.forEach((f) => f(l)); } };
  function useHoverLabel() {
    const [l, setL] = useState(hover.label);
    useEffect(() => { hover.subs.add(setL); return () => { hover.subs.delete(setL); }; }, []);
    return l;
  }
  const chartHover = { onMouseMove: (s) => hover.set(s && s.isTooltipActive ? s.activeLabel : null), onMouseLeave: () => hover.set(null) };

  // ---------- size hook: each chart lays itself out from its own width ----------
  function useSize() {
    const ref = useRef(null);
    const [w, setW] = useState(0);
    useLayoutEffect(() => {
      const el = ref.current;
      if (!el) return undefined;
      const read = () => { const n = Math.floor(el.getBoundingClientRect().width); setW((o) => (o === n ? o : n)); };
      read();
      if (!window.ResizeObserver) { window.addEventListener("resize", read); return () => window.removeEventListener("resize", read); }
      const ro = new ResizeObserver(read);
      ro.observe(el);
      return () => ro.disconnect();
    }, []);
    return [ref, w];
  }

  // ---------- small parts ----------
  function Skeleton({ h }) {
    return html`<div className="tr-skel" style=${{ height: (h || 200) + "px" }} aria-hidden="true"></div>`;
  }
  function LegendKey({ kind, color, width }) {
    if (kind === "dash") return html`<span className="tl-key tl-key-dash"></span>`;
    if (kind === "box") return html`<span className="tl-key tl-key-box" style=${{ background: color }}></span>`;
    if (kind === "hatch") return html`<span className="tl-key tl-key-box tl-key-hatch"></span>`;
    if (kind === "dot") return html`<span className="tl-key tl-key-dot" style=${{ background: color }}></span>`;
    if (kind === "ring") return html`<span className="tl-key tl-key-ring"></span>`;
    if (kind === "outline") return html`<span className="tl-key tl-key-box" style=${{ background: "none", border: "2px solid " + color }}></span>`;
    return html`<span className="tl-key" style=${{ background: color, height: (width || 2) + "px" }}></span>`;
  }
  // items: { id, name, kind, color, width, toggle }. A toggle item turns its series on and off.
  function Legend({ id, items, hidden, onToggle }) {
    if (!items || !items.length) return null;
    return html`<div className="tl" data-el=${id + "-legend"} role="group" aria-label="Series">
      ${items.map((it) => {
        const off = hidden && hidden.has(it.id);
        if (!it.toggle) return html`<span className="tl-one" key=${it.id}><${LegendKey} ...${it} />${it.name}</span>`;
        return html`<button type="button" key=${it.id} className=${"tl-btn" + (off ? " off" : "")} aria-pressed=${!off}
          title=${(off ? "Show " : "Hide ") + it.name} onClick=${() => onToggle(it.id)}><${LegendKey} ...${it} />${it.name}</button>`;
      })}
    </div>`;
  }
  function useHidden() {
    const [hidden, set] = useState(() => new Set());
    const toggle = (k) => set((h) => { const n = new Set(h); if (n.has(k)) n.delete(k); else n.add(k); return n; });
    return [hidden, toggle];
  }
  function Table({ table }) {
    return html`<div className="tv-wrap"><table className="tv">
      <thead><tr>${table.header.map((h, i) => html`<th scope="col" key=${i}>${h}</th>`)}</tr></thead>
      <tbody>${table.rows.map((r, i) => html`<tr key=${i}>${r.map((c, j) => (j === 0 ? html`<th scope="row" key=${j}>${c}</th>` : html`<td key=${j}>${c}</td>`))}</tr>`)}</tbody>
    </table></div>`;
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      try {
        const ta = document.createElement("textarea");
        ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select();
        const done = document.execCommand("copy");
        document.body.removeChild(ta);
        return done;
      } catch (e2) { return false; }
    }
  }

  // One chart card: title, subtitle, Table and Copy data, legend, body by state, footnote.
  // st: { status: "loading" | "ok" | "error" | "empty", stale, error, onRetry, emptyText }.
  function Card({ id, title, sub, table, st, legend, switches, foot, h, className, head, children }) {
    const [asTable, setAsTable] = useState(false);
    const [copied, setCopied] = useState(false);
    const s = st || { status: "ok" };
    const okNow = s.status === "ok" || (s.status === "loading" && s.stale);
    const copy = async () => {
      const done = await copyText(C.tsv(table));
      setCopied(done ? "Copied" : "Couldn't copy");
      setTimeout(() => setCopied(false), 1600);
    };
    let body;
    if (s.status === "loading" && !s.stale) body = html`<div data-el=${id + "-skeleton"} aria-busy="true"><${Skeleton} h=${h} /><span className="sr-only">Loading</span></div>`;
    else if (s.status === "error") body = html`<div className="chart-empty tr-state" data-el=${id + "-error"} style=${{ minHeight: (h || 160) + "px" }}>
      <span>${s.error || "Couldn't load this chart."}</span>${s.onRetry ? html` <button type="button" className="tv-toggle" onClick=${s.onRetry}>Retry</button>` : null}</div>`;
    else if (s.status === "empty") body = html`<p className="chart-empty tr-state" data-el=${id + "-empty"} style=${{ minHeight: (h || 160) + "px" }}>${s.emptyText || "No data for the picked dates and filters."}</p>`;
    else body = asTable && table ? html`<div data-el=${id + "-table"}><${Table} table=${table} /></div>` : children;
    return html`<figure className=${"panel trend-card" + (s.stale && s.status === "loading" ? " w-stale" : "") + (className ? " " + className : "")} id=${id} data-el=${id} aria-busy=${s.status === "loading"}>
      <figcaption>
        <div className="tc-head"><span className="chart-title" data-el=${id + "-title"}>${title}</span>
          <span className="tc-tools" data-el=${id + "-tools"}>
            ${table && okNow ? html`<button type="button" className="tv-toggle" data-el=${id + "-table-toggle"} aria-pressed=${asTable} onClick=${() => setAsTable(!asTable)}>Table</button>
              <button type="button" className="tv-toggle" data-el=${id + "-copy"} onClick=${copy} aria-live="polite">${copied || "Copy data"}</button>` : null}${head}</span></div>
        ${sub ? html`<span className="chart-sub" data-el=${id + "-sub"}>${sub}</span>` : null}
      </figcaption>
      ${switches || null}
      ${okNow && !asTable ? legend : null}
      ${body}
      ${foot ? html`<p className="footnote tr-foot" data-el=${id + "-foot"}>${foot}</p>` : null}
    </figure>`;
  }
  // A row of in-card switches (OSA, OOS, Listing and the like).
  function Switch({ id, label, options, value, onPick }) {
    return html`<div className="tr-seg" role="group" aria-label=${label} data-el=${id}>
      ${options.map((o) => html`<button type="button" key=${o.id} className="tv-toggle" aria-pressed=${o.id === value} onClick=${() => onPick(o.id)}>${o.label}</button>`)}
    </div>`;
  }

  // ---------- tooltip ----------
  function Tip(props) {
    const { active, payload, lines, grain } = props;
    if (!active || !payload || !payload.length) return null;
    const row = payload[0].payload;
    const part = row.part ? (grain === "week" ? "part week" : grain === "month" ? "part month" : "") : "";
    const shown = lines.filter((l) => !l.noTip && !l.hide && row[l.key] != null);
    return html`<div className="tt">
      <div className="tt-head">${row.label}${part ? html` <span className="tt-part">(${part})</span>` : null}</div>
      ${shown.map((l) => html`<div className=${"tt-row" + (l.strong ? " tt-avg" : "")} key=${l.key}>
        <span className="tt-key" style=${{ background: l.dash ? "none" : l.color, borderTop: l.dash ? "2px dashed " + l.color : "none" }}></span>
        <strong className="tt-val">${(l.fmt || F.money)(row[l.key])}</strong>
        <span className="tt-name">${l.dash && row.prevLabel ? l.name + ", " + row.prevLabel : l.name}</span></div>`)}
      ${(props.extra || []).map((x) => (row[x.key] != null ? html`<div className="tt-row" key=${x.key}><span className="tt-key" style=${{ background: "none" }}></span>
        <strong className="tt-val">${x.fmt(row[x.key])}</strong><span className="tt-name">${x.name}</span></div>` : null))}
    </div>`;
  }

  // ---------- labels inside a chart ----------
  // Point labels on chosen indices of one line (high, low, last).
  const pointLabel = (marks, fmt, color) => function PointLabel(p) {
    const { x, y, index, value } = p;
    if (value == null || x == null || !marks.has(index)) return null;
    const below = marks.get(index) === "lo";
    return html`<text x=${x} y=${below ? y + 18 : y - 10} textAnchor="middle" fontSize=${12} fontWeight=${500} fontFamily=${CH.font} fill=${color || CH.ink}
      className="tr-plabel" paintOrder="stroke" stroke=${CH.surface} strokeWidth=${3}>${fmt(value)}</text>`;
  };
  function marksOf(values) {
    const lp = C.labelPoints(values);
    const m = new Map();
    if (lp.hi >= 0) m.set(lp.hi, "hi");
    if (lp.lo >= 0 && lp.lo !== lp.hi) m.set(lp.lo, "lo");
    if (lp.last >= 0 && !m.has(lp.last)) m.set(lp.last, "last");
    return m;
  }
  // Names (and values) at the right end of each line, pushed apart so they never overlap.
  function EndLabels(props) {
    const items = props.formattedGraphicalItems || [];
    const want = props.ends || [];
    const offset = props.offset || {};
    const found = [];
    want.forEach((e) => {
      const g = items.find((it) => it && it.item && it.item.props && it.item.props.dataKey === e.key);
      const pts = g && g.props && g.props.points ? g.props.points.filter((p) => p.y != null && isFinite(p.y) && p.value != null) : [];
      if (!pts.length) return;
      const p = pts[pts.length - 1];
      // A stacked area's label sits in the middle of its band.
      let y = p.y;
      if (e.band && Array.isArray(p.value) && g.props.baseLine) {
        const base = Array.isArray(g.props.baseLine) ? g.props.baseLine[g.props.points.indexOf(p)] : null;
        if (base && isFinite(base.y)) y = (p.y + base.y) / 2;
      }
      found.push({ e: e, x: p.x, y: y });
    });
    if (!found.length) return null;
    const ys = C.spreadLabels(found.map((f) => f.y), 15, (offset.top || 0) + 6, (offset.top || 0) + (offset.height || 0));
    return html`<g className="tr-ends">${found.map((f, i) => html`<text key=${f.e.key} x=${f.x + 8} y=${ys[i] + 4} fontSize=${12} fontFamily=${CH.font}
      fontWeight=${f.e.strong ? 500 : 400} fill=${f.e.ink ? CH.ink : CH.text2}>${f.e.text}</text>`)}</g>`;
  }

  // A point's dot. A part week or part month is drawn lighter, so a short period never reads as a full one.
  const partDot = (color) => (props) => {
    const { cx, cy, payload, index } = props;
    if (cx == null || cy == null || !isFinite(cx) || !isFinite(cy)) return html`<g key=${"d" + index}></g>`;
    const part = !!(payload && payload.part);
    return html`<circle key=${"d" + index} cx=${cx} cy=${cy} r=${3.5} fill=${color} fillOpacity=${part ? 0.35 : 1}
      stroke=${part ? color : CH.surface} strokeWidth=${1.5} className=${part ? "tr-dot-part" : "tr-dot"} />`;
  };

  // ---------- look B (28 Dec 2026): the line draws, the area fills, a dot runs to the latest point ----------
  // Runs once per load on the opened chart's main line (runner: { key, sig, color, text }).
  // Plain SVG on top of the chart, so Recharts redrawing on hover never cuts it short.
  const SVGNS = "http://www.w3.org/2000/svg";
  function runIn(root, runner) {
    if (!root) return;
    const svg = root.querySelector("svg.recharts-surface");
    const line = root.querySelector(".tr-run-line .recharts-line-curve");
    const old = root.querySelector(".tr-runner");
    if (old) old.remove();
    if (!svg || !line || !line.getTotalLength) return;
    const L = line.getTotalLength();
    if (!L) return;
    const MS = 700;
    line.style.transition = "none";
    line.style.strokeDasharray = L + " " + L;
    line.style.strokeDashoffset = String(L);
    line.getBoundingClientRect();
    line.style.transition = "stroke-dashoffset " + MS + "ms ease-out";
    line.style.strokeDashoffset = "0";
    const area = root.querySelector(".tr-run-area");
    if (area) { area.classList.remove("go"); area.getBoundingClientRect(); area.classList.add("go"); }
    const r = svg.getBoundingClientRect(), pr = root.getBoundingClientRect();
    const ov = document.createElementNS(SVGNS, "svg");
    ov.setAttribute("class", "tr-runner");
    ov.setAttribute("aria-hidden", "true");
    ov.setAttribute("width", String(r.width));
    ov.setAttribute("height", String(r.height));
    ov.style.left = (r.left - pr.left) + "px";
    ov.style.top = (r.top - pr.top) + "px";
    ov.style.width = r.width + "px";
    ov.style.height = r.height + "px";
    const dot = document.createElementNS(SVGNS, "circle");
    dot.setAttribute("r", "5");
    dot.setAttribute("fill", runner.color);
    dot.setAttribute("stroke", CH.surface);
    dot.setAttribute("stroke-width", "2");
    ov.appendChild(dot);
    root.appendChild(ov);
    const t0 = performance.now();
    const step = (now) => {
      if (!ov.isConnected) return;
      const k = Math.min(1, (now - t0) / MS), e = 1 - Math.pow(1 - k, 2);
      const pt = line.getPointAtLength(L * e);
      dot.setAttribute("cx", String(pt.x));
      dot.setAttribute("cy", String(pt.y));
      if (k < 1) { requestAnimationFrame(step); return; }
      line.style.transition = ""; line.style.strokeDasharray = ""; line.style.strokeDashoffset = "";
      if (!runner.text) return;
      // The latest value, in a small dark label beside the dot, kept inside the chart.
      const g = document.createElementNS(SVGNS, "g");
      g.setAttribute("class", "tr-runner-tip");
      const rect = document.createElementNS(SVGNS, "rect"), text = document.createElementNS(SVGNS, "text");
      text.textContent = runner.text;
      g.appendChild(rect); g.appendChild(text); ov.appendChild(g);
      const tw = (text.getComputedTextLength ? text.getComputedTextLength() : 7 * runner.text.length) + 16, th = 22;
      let x = pt.x - tw - 10;
      if (x < 4) x = Math.min(r.width - tw - 4, pt.x + 10);
      let y = pt.y - th - 8;
      if (y < 0) y = pt.y + 10;
      rect.setAttribute("x", String(x)); rect.setAttribute("y", String(y)); rect.setAttribute("width", String(tw)); rect.setAttribute("height", String(th)); rect.setAttribute("rx", "5");
      text.setAttribute("x", String(x + 8)); text.setAttribute("y", String(y + 15));
      requestAnimationFrame(() => g.classList.add("on"));
    };
    requestAnimationFrame(step);
  }

  // ---------- one time chart (Recharts) ----------
  // lines: { key, name, color, width, dash, dots, values, fmt, area, stroke, opacity, labels, labelFmt, hide, noTip, strong }
  function TimeChart({ id, periods, lines, width, height, axisFmt, yDomain, band, refLine, markers, ends, grain, extraTip, stack, rightPad, runner }) {
    const plotRef = useRef(null), ran = useRef({ sig: null, w: 0 });
    const run = runner && MOTION ? runner : null;
    useEffect(() => {
      if (!run || !width || width < 40) return undefined;
      const seen = ran.current;
      if (seen.sig === run.sig) {
        // Same numbers, new width (a resize): the chart redrew, so the dot's label would sit wrong.
        if (seen.w !== width) { const ov = plotRef.current && plotRef.current.querySelector(".tr-runner"); if (ov) ov.remove(); seen.w = width; }
        return undefined;
      }
      const raf = requestAnimationFrame(() => { ran.current = { sig: run.sig, w: width }; runIn(plotRef.current, run); });
      return () => cancelAnimationFrame(raf);
    }, [run && run.sig, width]);
    const data = useMemo(() => periods.map((p, i) => {
      const row = { label: p.label, part: !!p.part, prevLabel: p.prevLabel };
      lines.forEach((l) => { row[l.key] = l.values[i] == null ? null : l.values[i]; });
      (extraTip || []).forEach((x) => { row[x.key] = x.values[i] == null ? null : x.values[i]; });
      return row;
    }), [periods, lines, extraTip]);
    if (!width || width < 40) return html`<div style=${{ height: height + "px" }}></div>`;
    const every = C.labelEvery(periods.length, width - 80, 58);
    const right = rightPad != null ? rightPad : ends && ends.length ? 84 : 16;
    // What a screen reader says: the main line's first, last, high and low. Arrow keys then step through the days.
    const shown = lines.filter((l) => !l.hide && !l.noTip);
    const main = shown.find((l) => l.strong) || shown[0];
    const summary = main ? C.lineSummary(main.name, periods.map((p) => p.label), main.values, main.fmt || axisFmt) +
      (shown.length > 1 ? " Also shows " + shown.filter((l) => l !== main).map((l) => l.name).join(", ") + "." : "") : "No lines to show.";
    return html`<div className="tr-plot" data-el=${id + "-plot"} role="group" aria-label=${summary} ref=${plotRef}>
      <${ComposedChart} width=${width} height=${height} data=${data} margin=${{ top: 18, right: right, bottom: 4, left: 0 }} accessibilityLayer=${true}
        title=${summary}
        syncId=${SYNC} syncMethod="value" ...${chartHover}>
        <${CartesianGrid} vertical=${false} stroke=${CH.grid} />
        <${XAxis} dataKey="label" interval=${every - 1} tickLine=${false} axisLine=${{ stroke: CH.line2 }} tickMargin=${8} tick=${TICK} padding=${{ left: 8, right: 8 }} />
        <${YAxis} width=${64} tickLine=${false} axisLine=${false} tickCount=${5} tickFormatter=${axisFmt} domain=${yDomain || ["auto", "auto"]} tick=${TICK} />
        ${band ? html`<${ReferenceArea} y1=${band.lo} y2=${band.hi} fill=${CH.band} fillOpacity=${1} stroke="none" ifOverflow="extendDomain" />` : null}
        ${refLine ? html`<${ReferenceLine} y=${refLine.y} stroke=${CH.bad} strokeDasharray="4 4" strokeWidth=${2} ifOverflow="extendDomain"
          label=${{ value: refLine.label, position: "insideTopRight", fill: CH.bad, fontSize: 12, fontFamily: CH.font }} />` : null}
        <${Tooltip} content=${html`<${Tip} lines=${lines} grain=${grain} extra=${extraTip} />`} cursor=${{ stroke: CH.line2, strokeWidth: 1 }} isAnimationActive=${false} />
        ${run ? lines.filter((l) => l.key === run.key && !l.hide).map((l) => html`<${Area} key=${"run-" + l.key} dataKey=${l.key} type="linear" stroke="none"
              fill=${l.color} fillOpacity=${0.1} isAnimationActive=${false} connectNulls=${false} activeDot=${false} className="tr-run-area" legendType="none" />`) : null}
        ${lines.map((l) => (l.area
          ? html`<${Area} key=${l.key} dataKey=${l.key} type="linear" stroke=${l.stroke || "none"} strokeWidth=${l.width || 0} fill=${l.color} fillOpacity=${l.opacity == null ? 1 : l.opacity}
              stackId=${stack ? "s" : undefined} hide=${!!l.hide} isAnimationActive=${MOTION} animationDuration=${ANIM_MS} connectNulls=${false} activeDot=${false} name=${l.name} />`
          : html`<${Line} key=${l.key} dataKey=${l.key} type="linear" stroke=${l.color} strokeWidth=${l.width || 2} strokeDasharray=${l.dash ? "5 4" : undefined}
              dot=${l.dots ? partDot(l.color) : false} activeDot=${l.noTip ? false : { r: 4.5, stroke: CH.surface, strokeWidth: 2 }}
              className=${run && l.key === run.key ? "tr-run-line" : undefined}
              hide=${!!l.hide} isAnimationActive=${MOTION && !(run && l.key === run.key)} animationDuration=${ANIM_MS} connectNulls=${false} name=${l.name} strokeLinejoin="round"
              label=${l.labels ? pointLabel(l.labels, l.labelFmt || axisFmt, l.labelColor) : false} />`))}
        ${(markers || []).map((m) => html`<${ReferenceDot} key=${"m" + m.i} x=${periods[m.i].label} y=${m.y} r=${5} fill=${m.color || CH.main} stroke=${CH.surface} strokeWidth=${2} ifOverflow="visible" />`)}
        ${ends && ends.length ? html`<${Customized} component=${html`<${EndLabels} ends=${ends} />`} />` : null}
      </${ComposedChart}>
    </div>`;
  }

  // ---------- headline cards and KPI tiles (plain markup, Home's classes) ----------
  const ICON = {
    crown: html`<svg viewBox="0 0 24 24"><path d="M3 8l4 4 5-7 5 7 4-4-2 11H5z" /></svg>`,
    percent: html`<svg viewBox="0 0 24 24"><path d="M5 19L19 5" /><circle cx="7" cy="7" r="2.2" /><circle cx="17" cy="17" r="2.2" /></svg>`,
    shelf: html`<svg viewBox="0 0 24 24"><path d="M3 4h18M3 12h18M3 20h18" /><path d="M6 4v4h4V4M13 12v4h5v-4" /></svg>`,
    pie: html`<svg viewBox="0 0 24 24"><path d="M12 3v9h9" /><path d="M20.5 15A9 9 0 1 1 9 3.5" /></svg>`,
    store: html`<svg viewBox="0 0 24 24"><path d="M4 10v10h16V10" /><path d="M3 4h18l-1 6H4z" /><path d="M10 20v-5h4v5" /></svg>`,
    truck: html`<svg viewBox="0 0 24 24"><path d="M2 7h12v9H2zM14 10h4l3 3v3h-7" /><circle cx="6" cy="18" r="1.8" /><circle cx="17" cy="18" r="1.8" /></svg>`,
    alert: html`<svg viewBox="0 0 24 24"><path d="M12 3l10 18H2z" /><path d="M12 10v5M12 18v.5" /></svg>`,
    pin: html`<svg viewBox="0 0 24 24"><path d="M12 21s-7-6.5-7-12a7 7 0 0 1 14 0c0 5.5-7 12-7 12z" /><circle cx="12" cy="9" r="2.5" /></svg>`,
    map: html`<svg viewBox="0 0 24 24"><path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z" /><path d="M9 3v15M15 6v15" /></svg>`,
  };
  function Headlines({ items, status, error, onRetry }) {
    if (!items && status === "error") return html`<div className="insights" data-el="tr-headlines"><p className="chart-empty tr-state" data-el="tr-headlines-error">
      ${"Couldn't load the headlines. " + (error || "")}${onRetry ? html` <button type="button" className="tv-toggle" onClick=${onRetry}>Retry</button>` : null}</p></div>`;
    if (items && !items.length) return html`<div className="insights tr-note-wrap" data-el="tr-headlines">
      <p className="tr-note" data-el="tr-headline-note"><span className="tr-note-dot" aria-hidden="true"></span>Nothing stands out for the picked filters.</p></div>`;
    if (!items) return html`<div className="insights" data-el="tr-headlines" aria-busy=${status === "loading"}>${[0, 1, 2, 3].map((i) => html`<div className="insight tr-skel-insight" key=${i}></div>`)}</div>`;
    return html`<div className="insights" data-el="tr-headlines">${items.map((x, i) => html`<article className=${"insight insight-" + x.tone} key=${i} data-el=${"tr-headline-" + i}>
      <span className="insight-icon" aria-hidden="true">${ICON[x.icon] || ICON.crown}</span>
      <div><p className="insight-title">${x.title}${x.tone === "watch" ? html` <span className="insight-tag">Watch</span>` : null}</p>
        <p className="insight-text">${x.text}</p></div></article>`)}</div>`;
  }

  // A small line with the previous period dashed under it, drawn at its real width so the labels stay sharp.
  // The highest and lowest day are marked and named. Plain SVG: tiny, and no axis.
  function Spark({ cur, prev, color, labels, fmt, mini }) {
    const [ref, W] = useSize();
    const H = mini ? 30 : 72, top = mini ? 3 : 18, bottom = mini ? 3 : 18;
    const vals = cur || [];
    const all = vals.concat(prev || []).filter(ok);
    const box = (body) => html`<span ref=${ref} className="kpi-spark-box">${W > 40 ? html`<svg className="kpi-spark" width=${W} height=${H} aria-hidden="true">${body}</svg>` : null}</span>`;
    if (all.length < 2) return box(null);
    const lo = Math.min.apply(null, all), hi = Math.max.apply(null, all), pad = (hi - lo) * 0.08 || 1;
    const n = Math.max(vals.length, (prev || []).length);
    const X = (i) => (n > 1 ? 4 + (i * (W - 8)) / (n - 1) : W / 2);
    const Y = (v) => top + (H - top - bottom) * (1 - (v - lo + pad) / (hi - lo + 2 * pad));
    const path = (list) => {
      let d = "", pen = false;
      list.forEach((v, i) => { if (!ok(v)) { pen = false; return; } d += (pen ? " L" : " M") + X(i).toFixed(1) + "," + Y(v).toFixed(1); pen = true; });
      return d.trim();
    };
    const line = path(vals);
    const firstI = vals.findIndex(ok), lastI = vals.length - 1 - vals.slice().reverse().findIndex(ok);
    const area = line && firstI >= 0 ? line + " L" + X(lastI).toFixed(1) + "," + (H - bottom + 4) + " L" + X(firstI).toFixed(1) + "," + (H - bottom + 4) + " Z" : "";
    const lp = C.labelPoints(vals);
    const anchor = (i) => (X(i) < 70 ? "start" : X(i) > W - 70 ? "end" : "middle");
    const mark = (i, above) => (i < 0 ? null : html`<g key=${above ? "hi" : "lo"}>
      <circle cx=${X(i)} cy=${Y(vals[i])} r="3.5" fill=${color} stroke="#ffffff" strokeWidth="1.5" />
      <text x=${X(i)} y=${above ? Y(vals[i]) - 8 : Y(vals[i]) + 16} textAnchor=${anchor(i)} fontSize="12" fontFamily=${CH.font} fill=${CH.text2}>${(fmt ? fmt(vals[i]) : vals[i]) + (labels && labels[i] ? ", " + labels[i] : "")}</text></g>`);
    return box(html`
      ${area ? html`<path d=${area} fill=${color} fillOpacity="0.10" stroke="none" />` : null}
      ${prev ? html`<path d=${path(prev)} fill="none" stroke=${CH.ghost} strokeWidth="2" strokeDasharray="3 3" />` : null}
      <path className="kpi-spark-line" d=${line} fill="none" stroke=${color} strokeWidth="2" strokeLinejoin="round" />
      ${mini ? null : mark(lp.hi, true)}${mini || lp.lo === lp.hi ? null : mark(lp.lo, false)}`);
  }
  // items: { key, label, value, unit, badge, note, spark: { cur, prev }, stale, prevText }
  function Tiles({ items, compareText, open, onOpen, chart }) {
    return html`<div data-el="tr-kpis-wrap"><div className="kpi-strip" data-el="tr-kpis">${items.map((t) => {
      const on = open === t.key;
      return html`<button type="button" key=${t.key} id=${"tr-kpi-" + t.key} data-el=${"tr-kpi-" + t.key}
        className=${"panel kpi tr-kpi" + (on ? " on" : "") + (t.stale ? " w-stale" : "")} aria-pressed=${on} aria-controls=${on && chart ? "tr-kpi-open" : undefined}
        onClick=${() => onOpen && onOpen(on ? null : t.key)}
        title=${(t.prevText ? "Previous period " + t.prevText + ". " : "") + (on ? "Click to close its chart." : "Click to see its chart.")}>
      <span className="kpi-label">${t.label}</span>
      <span className="kpi-value" data-el=${"tr-kpi-" + t.key + "-value"}>${t.value === "…" ? html`<span className="sk-num" aria-label="Loading"></span>` : t.value}</span><span className="kpi-unit">${t.unit}</span>
      <span className="kpi-foot">${t.badge ? html`<span className=${"kpi-badge " + t.badge.tone}>${t.badge.text}</span><span className="kpi-note">${compareText}</span>`
        : html`<span className="kpi-note">${t.note || ""}</span>`}</span>
      <span data-el=${"tr-kpi-" + t.key + "-spark"}>${t.value === "…" && !t.spark ? html`<span className="kpi-spark-box"><span className="tr-skel" style=${{ display: "block", height: "64px" }}></span></span>`
        : html`<${Spark} cur=${t.spark && t.spark.cur} prev=${t.spark && t.spark.prev} labels=${t.spark && t.spark.labels}
        fmt=${t.spark && t.spark.fmt} color=${CH.metric[t.key] || CH.main} />`}</span>
      <span className="tr-open-hint" aria-hidden="true">${on ? "Close chart" : "Open chart"}</span>
    </button>`;
    })}</div>
    ${chart && open ? html`<${OpenChart} o=${chart} place="kpi" onClose=${() => onOpen(null)} />` : null}</div>`;
  }

  // ---------- the net sales tree ----------
  const TREE = ["net", "orders", "aov", "asp", "atq"];
  const KIDS = [["net", ["orders", "aov"]], ["aov", ["asp", "atq"]]];
  function Box({ b, open, onOpen, style, compact, skel }) {
    const on = open === b.key;
    const wait = skel || b.value === "…";
    return html`<button type="button" className=${"panel kpi tr-box" + (on ? " on" : "")} style=${style} data-el=${"tr-tree-box-" + b.key}
        aria-pressed=${on} aria-controls=${on ? "tr-tree-open" : undefined} onClick=${() => onOpen(on ? null : b.key)}>
      <span className="kpi-label">${b.label}</span>
      <span className="kpi-value" data-el=${"tr-tree-box-" + b.key + "-value"}>${wait ? html`<span className="sk-num"></span>` : b.value}</span><span className="kpi-unit">${b.unit}</span>
      <span className="kpi-foot">${b.badge ? html`<span className=${"kpi-badge " + b.badge.tone}>${b.badge.text}</span><span className="kpi-note">${b.compareText}</span>`
        : html`<span className="kpi-note">${b.note || ""}</span>`}</span>
      ${compact ? null : wait && !b.spark ? html`<span className="kpi-spark-box"><span className="tr-skel" style=${{ display: "block", height: "26px" }}></span></span>`
        : html`<${Spark} cur=${b.spark && b.spark.cur} prev=${b.spark && b.spark.prev} color=${CH.metric[b.key]} mini=${true} />`}
      <span className="tr-open-hint">${on ? "Showing below. Click again to close" : "Click to see each " + (b.grainWord || "day")}</span>
    </button>`;
  }
  function TreeLayout({ boxes, path, open, onOpen, width, grow, skel }) {
    const hot = new Set(path);
    const cls = (base) => base + (grow ? " grow" : "") + (skel ? " is-skel" : "");
    const at = (k) => ({ "--i": TREE.indexOf(k) });
    if (width < 760) {
      const pair = (a, b) => html`<div className="tr-tree-pair">${[a, b].map((k) => html`<${Box} key=${k} b=${boxes[k]} open=${open} onOpen=${onOpen} compact=${width < 420} style=${at(k)} skel=${skel} />`)}</div>`;
      return html`<div className=${cls("tr-tree tr-tree-stack")} data-el="tr-tree-boxes">
        <${Box} b=${boxes.net} open=${open} onOpen=${onOpen} style=${at("net")} skel=${skel} />
        <p className=${"tr-eq" + (hot.has("orders") || hot.has("aov") ? " hot" : "")} data-el="tr-tree-link-net">Net sales = Orders × AOV</p>
        ${pair("orders", "aov")}
        <p className=${"tr-eq" + (hot.has("asp") || hot.has("atq") ? " hot" : "")} data-el="tr-tree-link-aov">AOV = ASP × ATQ</p>
        ${pair("asp", "atq")}
      </div>`;
    }
    const bw = Math.min(260, Math.floor((width - 64) / 3)), bh = 196, gap = 60;
    const pos = { net: [width / 2 - bw / 2, 0], orders: [width * 0.25 - bw / 2, bh + gap], aov: [width * 0.7 - bw / 2, bh + gap],
      asp: [width * 0.58 - bw / 2, 2 * (bh + gap)], atq: [width * 0.84 - bw / 2, 2 * (bh + gap)] };
    // Keep every box on the page, and keep the two children of AOV apart.
    TREE.forEach((k) => { pos[k][0] = Math.max(0, Math.min(width - bw, pos[k][0])); });
    if (pos.atq[0] < pos.asp[0] + bw + 24) { pos.atq[0] = Math.min(width - bw, pos.asp[0] + bw + 24); pos.asp[0] = Math.min(pos.asp[0], pos.atq[0] - bw - 24); }
    const H = 3 * bh + 2 * gap + 4;
    const mid = (k) => [pos[k][0] + bw / 2, pos[k][1]];
    const links = [];
    KIDS.forEach(([parent, kids]) => {
      const [px, py0] = mid(parent), py = py0 + bh, ys = py + gap / 2;
      kids.forEach((k) => {
        const [kx, ky] = mid(k), on = hot.has(parent) && hot.has(k);
        links.push(html`<path key=${parent + k} data-el=${"tr-tree-link-" + parent + "-" + k} className=${on ? "hot" : ""} d=${"M" + px + "," + py + " V" + ys + " H" + kx + " V" + ky}
          fill="none" stroke=${on ? CH.main : CH.line2} strokeWidth=${on ? 2.5 : 2} />`);
      });
      const gx = (pos[kids[0]][0] + bw + pos[kids[1]][0]) / 2;
      links.push(html`<text key=${parent + "x"} x=${gx} y=${pos[kids[0]][1] + bh / 2 + 7} textAnchor="middle" fontSize="22" fill=${CH.text2} fontFamily=${CH.font}>×</text>`);
    });
    return html`<div className=${cls("tr-tree")} data-el="tr-tree-boxes" style=${{ position: "relative", height: H + "px" }}>
      <svg width=${width} height=${H} className="tr-tree-links" aria-hidden="true">${links}</svg>
      ${TREE.map((k) => html`<${Box} key=${k} b=${boxes[k]} open=${open} onOpen=${onOpen} skel=${skel}
        style=${{ position: "absolute", left: Math.round(pos[k][0]) + "px", top: pos[k][1] + "px", width: bw + "px", height: bh + "px", "--i": TREE.indexOf(k) }} />`)}
    </div>`;
  }
  // The opened chart: one metric for every period, the previous period dashed.
  // o: { key, title, sub, unit, summary, note, periods, values, prevValues, avgValues, fmt, axisFmt, grain, st, compare, prevName }
  function OpenChart({ o, onClose, place }) {
    const at = place === "kpi" ? "tr-kpi-open" : "tr-tree-open";
    const cid = (place === "kpi" ? "tr-kpi-open-" : "tr-open-") + o.key;
    const [ref, w] = useSize();
    const [hidden, toggle] = useHidden();
    const isNet = o.key === "net";
    const hero = isNet && !!o.avgValues;
    const small = w < 560;
    const color = CH.metric[o.key];
    const lines = [];
    if (o.compare) lines.push({ key: "prev", name: o.prevName, color: CH.ghost, width: 2, dash: true, values: o.prevValues, fmt: o.fmt, hide: hidden.has("prev") });
    if (hero) {
      lines.push({ key: "day", name: "Each day", color: CH.soft, width: 2, values: o.values, fmt: o.fmt, hide: hidden.has("day") });
      lines.push({ key: "avg", name: "7-day average", color: CH.main, width: 3.5, values: o.avgValues, fmt: o.fmt, strong: true, hide: hidden.has("avg") });
    } else {
      // With look B the running dot names the latest value, so the line's own "last" label steps aside.
      const marks = marksOf(o.values);
      if (MOTION) marks.forEach((v, k) => { if (v === "last") marks.delete(k); });
      lines.push({ key: "day", name: isNet ? "Net sales" : o.title.replace(/ each (day|week|month)$/, ""), color: color, width: 3, dots: !small && o.values.length <= 31,
        values: o.values, fmt: o.fmt, labels: marks, labelFmt: o.axisFmt, hide: hidden.has("day"), strong: true });
    }
    // Net sales: mark the best and the worst day on the daily line.
    const markers = [];
    if (hero && !hidden.has("day")) {
      const lp = C.labelPoints(o.values);
      if (lp.hi >= 0) markers.push({ i: lp.hi, y: o.values[lp.hi], color: CH.good });
      if (lp.lo >= 0 && lp.lo !== lp.hi) markers.push({ i: lp.lo, y: o.values[lp.lo], color: CH.bad });
    }
    const legend = hero
      ? [{ id: "avg", name: "7-day average", color: CH.main, width: 4, toggle: true }, { id: "day", name: "Each day", color: CH.soft, width: 2, toggle: true }]
      : [{ id: "day", name: "This period", color: color, width: 3, toggle: !!o.compare }];
    if (hero && !hidden.has("day")) legend.push({ id: "hl", name: "Best and worst day", kind: "dot", color: CH.good });
    if (o.compare) legend.push({ id: "prev", name: o.prevName, kind: "dash", toggle: true });
    const series = [{ name: o.colName || o.title, unit: o.unit, values: o.values, fmt: o.fmt }];
    if (hero) series.push({ name: "7-day average", unit: o.unit, values: o.avgValues, fmt: o.fmt });
    if (o.compare) series.push({ name: o.prevName, unit: o.unit, values: o.prevValues, fmt: o.fmt });
    const table = C.tableOf(o.periods, series, o.fmt, o.grain === "day" ? "Day" : o.grain === "week" ? "Week" : "Month");
    const ends = o.compare && !hidden.has("prev") && !isNet && ok(lastOf(o.prevValues)) ? [{ key: "prev", text: o.axisFmt(lastOf(o.prevValues)) }] : null;
    // Look B: the main line (the 7-day average on net sales) draws, its area fills, a dot runs to the latest value.
    const runKey = hero ? "avg" : "day";
    const runVals = hero ? o.avgValues : o.values;
    let lastI = -1;
    (runVals || []).forEach((v, i) => { if (ok(v)) lastI = i; });
    const runner = o.st && o.st.status === "ok" && lastI >= 0 && !hidden.has(runKey) ? {
      key: runKey, color: hero ? CH.main : color,
      sig: [o.key, o.grain, (o.periods[0] || {}).label, o.periods.length, (runVals || []).join(",")].join("|"),
      text: o.periods[lastI].label + ": " + o.fmt(runVals[lastI]) } : null;
    const close = html`<button type="button" className="tr-x" data-el=${at + "-close"} onClick=${onClose} aria-label=${"Close the " + o.title + " chart"}>Close ×</button>`;
    return html`<div id=${at} data-el=${at} className="tr-open" ref=${ref}>
      <${Card} id=${cid} title=${o.title} sub=${o.sub} table=${table} st=${o.st} h=${small ? 240 : 300}
        className="drill-card" head=${close}
        legend=${html`<${Legend} id=${cid} items=${legend} hidden=${hidden} onToggle=${toggle} />`}
        switches=${o.summary ? html`<p className="tr-sum" data-el=${at + "-summary"}>${o.summary}</p>` : null}
        foot=${o.note}>
        <${TimeChart} id=${cid} periods=${o.periods} lines=${lines} width=${w - 36} height=${small ? 240 : isNet ? 320 : 280} axisFmt=${o.axisFmt}
          markers=${markers} ends=${ends} grain=${o.grain} rightPad=${ends ? 70 : 24} runner=${runner} />
      </${Card}>
    </div>`;
  }

  function Tree({ boxes, path, open, onOpen, chart, st, note, sub, anim }) {
    const [ref, w] = useSize();
    const s = st || { status: "ok" };
    // The boxes grow in, top box first, once each time new numbers land (anim counts finished loads).
    const [grow, setGrow] = useState(false);
    const grown = useRef(null);
    useEffect(() => {
      if (s.status !== "ok" || anim == null || grown.current === anim) return;
      grown.current = anim;
      if (!MOTION) return;
      setGrow(true);
      setTimeout(() => setGrow(false), 1100);
    }, [s.status, anim]);
    let body;
    // Loading: the same five boxes, grey, where the numbers will be.
    if (s.status === "loading" && !s.stale) body = w >= 40 ? html`<div data-el="tr-tree-skeleton" aria-busy="true" aria-hidden="true" style=${{ pointerEvents: "none" }}>
        <${TreeLayout} boxes=${boxes} path=${[]} open=${null} onOpen=${() => {}} width=${Math.max(0, w - 36)} skel=${true} /></div>`
      : html`<div data-el="tr-tree-skeleton" aria-busy="true"><${Skeleton} h=${620} /></div>`;
    else if (s.status === "error") body = html`<div className="chart-empty tr-state" data-el="tr-tree-error" style=${{ minHeight: "200px" }}>${s.error || "Couldn't load the tree."}
      ${s.onRetry ? html` <button type="button" className="tv-toggle" onClick=${s.onRetry}>Retry</button>` : null}</div>`;
    else if (s.status === "empty") body = html`<p className="chart-empty tr-state" data-el="tr-tree-empty" style=${{ minHeight: "160px" }}>${s.emptyText}</p>`;
    else body = html`<div className=${s.status === "loading" ? "w-stale" : ""}><${TreeLayout} boxes=${boxes} path=${path} open=${open} onOpen=${onOpen} width=${Math.max(0, w - 36)} grow=${grow} />
      ${note ? html`<p className="drv-note" data-el="tr-tree-sentence">${note}</p>` : null}</div>`;
    return html`<div data-el="tr-tree" ref=${ref}>
      <figure className="panel trend-card tr-tree-card" id="tr-tree-card">
        <figcaption><div className="tc-head"><span className="chart-title" data-el="tr-tree-title">What drove net sales?</span></div>
          <span className="chart-sub" data-el="tr-tree-sub">${sub}</span></figcaption>
        ${body}
      </figure>
      ${chart && open && s.status !== "empty" ? html`<${OpenChart} o=${chart} onClose=${() => onOpen(null)} />` : null}
    </div>`;
  }

  // ---------- platform mix ----------
  // p: { periods, names, shares: { name: [] }, solo, st, grain, grainCol }
  function Mix({ p }) {
    const [ref, w] = useSize();
    const [hidden, toggle] = useHidden();
    const names = p.solo ? p.names.concat(["Other platforms"]) : p.names;
    const lines = names.map((n) => ({ key: "m_" + n, name: n, color: CH.platform[n] || CH.line2, area: true, opacity: n === "Other platforms" ? 0.6 : 0.78,
      stroke: CH.surface, width: 1.5, fmt: F.pct,
      values: n === "Other platforms" ? (p.shares[p.names[0]] || []).map((v) => (ok(v) ? Math.max(0, 100 - v) : null)) : p.shares[n] || [], hide: hidden.has(n) }));
    const table = C.tableOf(p.periods, lines.map((l) => ({ name: l.name, unit: "%", values: l.values, fmt: F.pct })), F.pct, p.grainCol);
    const ends = w >= 420 ? lines.filter((l) => !l.hide).map((l) => ({ key: l.key, text: l.name === "Other platforms" ? "Others" : l.name, ink: true, band: true })) : null;
    return html`<div ref=${ref} data-el="tr-mix-wrap"><${Card} id="tr-mix" title="Which platform sold the most?"
      sub=${p.solo ? "Share of HUFT units sold on all platforms, %" : "Share of units sold across the picked platforms, %"}
      table=${table} st=${p.st} h=${250}
      legend=${html`<${Legend} id="tr-mix" items=${names.map((n) => ({ id: n, name: n, kind: "box", color: CH.platform[n], toggle: names.length > 1 }))} hidden=${hidden} onToggle=${toggle} />`}>
      <${TimeChart} id="tr-mix" periods=${p.periods} lines=${lines} width=${w - 36} height=${250} axisFmt=${AXIS.pct} yDomain=${[0, 100]} stack=${true}
        ends=${ends} grain=${p.grain} />
    </${Card}></div>`;
  }

  // ---------- discount ----------
  // p: { periods, combined, combinedName, platforms: [{ name, values }], st, grain, grainCol }
  function Discount({ p }) {
    const [ref, w] = useSize();
    const [hidden, toggle] = useHidden();
    const lines = [];
    p.platforms.forEach((s) => lines.push({ key: "d_" + s.name, name: s.name, color: CH.platform[s.name], width: 2, values: s.values, fmt: F.pct, hide: hidden.has(s.name) }));
    lines.push({ key: "d_all", name: p.combinedName, color: CH.main, width: 3, values: p.combined, fmt: F.pct, strong: true, hide: hidden.has("all") });
    const band = hidden.has("all") ? null : C.usualBand(p.combined, C.LOW_DAYS_FOR_BAND);
    const above = band ? C.aboveBand(p.combined, band).map((i) => ({ i: i, y: p.combined[i], color: CH.main })) : [];
    const legendItems = [{ id: "all", name: p.combinedName, color: CH.main, width: 3, toggle: p.platforms.length > 0 }]
      .concat(p.platforms.map((s) => ({ id: s.name, name: s.name, color: CH.platform[s.name], width: 2, toggle: true })));
    if (band) legendItems.push({ id: "band", name: "Usual range", kind: "box", color: CH.band });
    if (above.length) legendItems.push({ id: "above", name: "Above the usual range", kind: "dot", color: CH.main });
    const table = C.tableOf(p.periods, lines.slice().reverse().map((l) => ({ name: l.name, unit: "%", values: l.values, fmt: F.pct })), F.pct, p.grainCol);
    const ends = w >= 420 ? lines.filter((l) => !l.hide).map((l) => ({ key: l.key, text: l.strong ? "All picked" : l.name, ink: !!l.strong, strong: !!l.strong })) : null;
    const sub = band ? "% of GMV at MRP. The shaded band is the usual range, the middle half of the periods shown." : "% of GMV at MRP";
    const shown = p.combined.filter(ok).length;
    const foot = !band && shown && !hidden.has("all") ? "Fewer than " + C.LOW_DAYS_FOR_BAND + " periods shown, so there is no usual range yet." : null;
    return html`<div ref=${ref} data-el="tr-discount-wrap"><${Card} id="tr-discount" title="Was discount unusual?" sub=${sub} table=${table} st=${p.st} h=${250} foot=${foot}
      legend=${html`<${Legend} id="tr-discount" items=${legendItems} hidden=${hidden} onToggle=${toggle} />`}>
      <${TimeChart} id="tr-discount" periods=${p.periods} lines=${lines} width=${w - 36} height=${250} axisFmt=${AXIS.pct}
        band=${band} markers=${above} ends=${ends} grain=${p.grain} />
    </${Card}></div>`;
  }

  // ---------- supply ----------
  // p: { periods, choices, pick, onPick, ordered, received, lost, fill, lowFill, st, grain, sub, foot }
  function Supply({ p }) {
    const [ref, w] = useSize();
    const [hidden, toggle] = useHidden();
    const gap = p.ordered.map((o, i) => (ok(o) && ok(p.received[i]) ? [Math.min(o, p.received[i]), Math.max(o, p.received[i])] : null));
    const lines = [
      { key: "s_gap", name: "Not received yet or lost", color: CH.loss, area: true, opacity: 1, values: gap, noTip: true, hide: hidden.has("gap") },
      { key: "s_ord", name: "Units ordered", color: CH.ink, width: 2, values: p.ordered, fmt: F.whole, hide: hidden.has("ord") },
      { key: "s_rec", name: "Units received", color: CH.main, width: 3, values: p.received, fmt: F.whole, strong: true, hide: hidden.has("rec") },
    ];
    const extra = [{ key: "x_lost", name: "Units lost, closed POs", values: p.lost, fmt: F.whole }, { key: "x_fill", name: "Fill rate, closed POs", values: p.fill, fmt: F.pct }];
    const fillLines = [{ key: "f", name: "Fill rate, closed POs", color: CH.ink, width: 2, values: p.fill, fmt: F.pct, dots: p.periods.length <= 31 }];
    const low = p.fill.map((v, i) => (ok(v) && v < p.lowFill ? { i: i, y: v, color: CH.bad } : null)).filter(Boolean);
    const table = C.tableOf(p.periods, [{ name: "Units ordered", unit: "units", values: p.ordered, fmt: F.whole }, { name: "Units received", unit: "units", values: p.received, fmt: F.whole },
      { name: "Units lost, closed POs", unit: "units", values: p.lost, fmt: F.whole }, { name: "Fill rate, closed POs", unit: "%", values: p.fill, fmt: F.pct }], F.whole, p.grain === "week" ? "PO week" : p.grain === "month" ? "PO month" : "PO date");
    const fillVals = p.fill.filter(ok);
    const lo = fillVals.length ? Math.max(0, Math.min(p.lowFill - 5, Math.floor(Math.min.apply(null, fillVals) / 5) * 5)) : 0;
    return html`<div ref=${ref} data-el="tr-supply-wrap"><${Card} id="tr-supply" title="Did we receive what we ordered?" sub=${p.sub} table=${table} st=${p.st} h=${330}
      switches=${p.choices.length > 1 ? html`<${Switch} id="tr-supply-switch" label="Supply platform" options=${p.choices} value=${p.pick} onPick=${p.onPick} />` : null}
      legend=${html`<${Legend} id="tr-supply" hidden=${hidden} onToggle=${toggle} items=${[{ id: "ord", name: "Units ordered", color: CH.ink, width: 2, toggle: true },
        { id: "rec", name: "Units received", color: CH.main, width: 3, toggle: true }, { id: "gap", name: "Not received yet or lost", kind: "box", color: CH.loss, toggle: true }]} />`}
      foot=${p.foot}>
      <${TimeChart} id="tr-supply" periods=${p.periods} lines=${lines} width=${w - 36} height=${w < 560 ? 200 : 220} axisFmt=${AXIS.whole}
        grain=${p.grain} extraTip=${extra} />
      <p className="tr-subcap" data-el="tr-supply-fill-title">Fill rate on closed POs, %</p>
      <${TimeChart} id="tr-supply-fill" periods=${p.periods} lines=${fillLines} width=${w - 36} height=${130} axisFmt=${AXIS.pct}
        yDomain=${[lo, 100]} refLine=${{ y: p.lowFill, label: "Low below " + p.lowFill + "%" }} markers=${low} grain=${p.grain} />
    </${Card}></div>`;
  }

  // ---------- availability heatmap (plain SVG) ----------
  // p: { periods, rows: [{ name, values }], metric, metricName, metrics, onMetric, sub, low: { below|above, label }, darker, st, grain, grainCol, foot }
  function Heat({ p }) {
    const [ref, w] = useSize();
    const [tip, setTip] = useState(null);
    const [cur, setCur] = useState({ ri: 0, ci: 0 });
    const gridRef = useRef(null);
    const hl = useHoverLabel();
    const inner = Math.max(0, w - 36);
    const labelW = inner < 480 ? 76 : 100;
    const n = p.periods.length;
    const cellW = C.heatCellWidth(inner, labelW, n);
    const cellH = 34;
    const gridW = cellW * n, gridH = p.rows.length * cellH + 26;
    const scale = C.heatScale([].concat.apply([], p.rows.map((r) => r.values)), CH.heat.length);
    const isLow = (v) => ok(v) && p.low && (p.low.below != null ? v < p.low.below : v > p.low.above);
    const showVals = cellW >= 34, wideVals = cellW >= 46, gap = cellW < 16 ? 0.5 : 1;
    const every = C.labelEvery(n, Math.max(1, inner - labelW), 50);
    const table = C.tableOf(p.periods, p.rows.map((r) => ({ name: r.name, unit: "%", values: r.values, fmt: F.pct })), F.pct, p.grainCol);
    const at = { ri: Math.min(cur.ri, Math.max(0, p.rows.length - 1)), ci: Math.min(cur.ci, Math.max(0, n - 1)) };
    // One tab stop for the grid. Arrow keys, Home and End move between cells, and the value shows as on hover.
    const move = (e, ri, ci) => {
      const step = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] }[e.key];
      let to = null;
      if (step) to = { ri: Math.max(0, Math.min(p.rows.length - 1, ri + step[0])), ci: Math.max(0, Math.min(n - 1, ci + step[1])) };
      else if (e.key === "Home") to = { ri: ri, ci: 0 };
      else if (e.key === "End") to = { ri: ri, ci: n - 1 };
      if (!to) return;
      e.preventDefault();
      setCur(to);
      const el = gridRef.current && gridRef.current.querySelector('[data-ri="' + to.ri + '"][data-ci="' + to.ci + '"]');
      if (el && el.focus) el.focus();
    };
    // Row names sit outside the scrolling grid, so they stay in view when the grid scrolls sideways.
    const names = html`<svg width=${labelW} height=${gridH} aria-hidden="true" className="tr-heat-names">
      ${p.rows.map((r, ri) => html`<text key=${r.name} x=${0} y=${ri * cellH + cellH / 2 + 4} fontSize="13" fontFamily=${CH.font} fill=${CH.ink}>${r.name}</text>`)}</svg>`;
    const svg = html`<svg ref=${gridRef} width=${gridW} height=${gridH} role="group" aria-label=${p.metricName + " by platform, one cell per " + (p.grain || "day") + ". Use the arrow keys to move between cells. The table below has the same numbers."} data-el="tr-avail-grid">
      <defs><pattern id="tr-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill=${CH.surface} /><line x1="0" y1="0" x2="0" y2="6" stroke=${CH.line2} strokeWidth="2" /></pattern></defs>
      ${p.rows.map((r, ri) => html`<g key=${r.name}>
        ${r.values.map((v, ci) => {
          const b = scale.bin(v), x = ci * cellW, y = ri * cellH;
          const on = (hl != null && p.periods[ci].label === hl) || (tip && tip.ri === ri && tip.ci === ci);
          const lowNow = isLow(v);
          return html`<g key=${ci} data-el="tr-avail-cell" data-low=${lowNow ? "1" : "0"} data-ri=${ri} data-ci=${ci} className="tr-cell"
            tabIndex=${at.ri === ri && at.ci === ci ? 0 : -1} role="img" aria-label=${r.name + ", " + p.periods[ci].label + ", " + p.metricName + " " + F.pct(v) + (lowNow ? ", " + p.low.label : "")}
            onMouseEnter=${() => setTip({ ri: ri, ci: ci })} onMouseLeave=${() => setTip(null)}
            onFocus=${() => { setCur({ ri: ri, ci: ci }); setTip({ ri: ri, ci: ci }); }} onBlur=${() => setTip(null)} onKeyDown=${(e) => move(e, ri, ci)}>
            <rect x=${x + gap} y=${y + 1} width=${cellW - 2 * gap} height=${cellH - 2} rx=${cellW < 16 ? 1 : 3} fill=${b < 0 ? "url(#tr-hatch)" : CH.heat[b]}
              stroke=${lowNow ? CH.bad : on ? CH.ink : "none"} strokeWidth=${lowNow || on ? 2 : 0} />
            ${showVals && ok(v) ? html`<text x=${x + cellW / 2} y=${y + cellH / 2 + 4} textAnchor="middle" fontSize="12" fontFamily=${CH.font} fill=${b >= 4 ? CH.surface : CH.ink}>${C.cellLabel(v, p.low, wideVals)}</text>` : null}
          </g>`;
        })}
      </g>`)}
      ${p.periods.map((pp, ci) => (ci % every === 0 ? html`<text key=${"x" + ci} x=${ci * cellW + cellW / 2} y=${p.rows.length * cellH + 18} textAnchor="middle" fontSize="12" fontFamily=${CH.font} fill=${CH.text2}>${pp.label}</text>` : null))}
    </svg>`;
    const t = tip && p.rows[tip.ri] ? { name: p.rows[tip.ri].name, label: p.periods[tip.ci].label, v: p.rows[tip.ri].values[tip.ci] } : null;
    const legend = scale.lo != null ? html`<div className="tl tr-heat-legend" data-el="tr-avail-legend">
        <span className="tl-one">${scale.lo}%<span className="tr-ramp">${CH.heat.map((c) => html`<span key=${c} style=${{ background: c }}></span>`)}</span>${scale.hi}%</span>
        ${p.low ? html`<span className="tl-one"><${LegendKey} kind="outline" color=${CH.bad} />${p.low.label}</span>` : null}
        <span className="tl-one"><${LegendKey} kind="hatch" />No data</span>
        <span className="tl-one">${p.darker}</span></div>` : null;
    return html`<div ref=${ref} data-el="tr-avail-wrap"><${Card} id="tr-avail" title="Where was stock missing?" sub=${p.sub} table=${table} st=${p.st} h=${p.rows.length * 34 + 60}
      switches=${html`<${Switch} id="tr-avail-switch" label="Availability measure" options=${p.metrics} value=${p.metric} onPick=${p.onMetric} />`}
      legend=${legend} foot=${p.foot}>
      <div className="tr-heat">
        ${names}
        <div className="tr-heat-scroll" style=${{ position: "relative" }}>
          ${svg}
          ${t ? html`<div className="tt tr-heat-tip" role="status" style=${{ left: Math.max(0, Math.min(tip.ci * cellW, gridW - 180)) + "px", top: (tip.ri + 1) * cellH + 4 + "px" }}>
            <div className="tt-head">${t.label}</div><div className="tt-row"><strong className="tt-val">${F.pct(t.v)}</strong><span className="tt-name">${t.name}, ${p.metricName}</span></div></div>` : null}
        </div>
      </div>
      <div className="sr-only"><table data-el="tr-avail-sr-table"><caption>${p.metricName} by platform</caption>
        <thead><tr><th scope="col">Platform</th>${p.periods.map((pp, i) => html`<th scope="col" key=${i}>${pp.label}</th>`)}</tr></thead>
        <tbody>${p.rows.map((r) => html`<tr key=${r.name}><th scope="row">${r.name}</th>${r.values.map((v, i) => html`<td key=${i}>${F.pct(v)}</td>`)}</tr>`)}</tbody></table></div>
    </${Card}></div>`;
  }

  // ---------- cities that moved (plain SVG dumbbells) ----------
  // p: { risers, fallers, st, onCity, prevName, foot }
  // One list, biggest rise first and biggest fall last. Each dot is the change in rupees, with a thin guide back
  // to zero (a guide, not a bar). The change, the % and before to now sit on the right, next to the dot.
  function ChangeList({ rows, width, onCity, prevName }) {
    const narrow = width < 640;
    const nameW = narrow ? 92 : 132, valW = narrow ? 128 : 300, rowH = narrow ? 44 : 34, axisH = 24;
    const plot = Math.max(60, width - nameW - valW - 16);
    const dom = C.changeDomain(rows.map((r) => r.change));
    const X = (v) => nameW + 8 + ((v - dom.lo) / (dom.hi - dom.lo || 1)) * plot;
    const h = axisH + rows.length * rowH + 4;
    const sign = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
    const every = Math.max(1, Math.ceil(dom.ticks.length / Math.max(2, Math.floor(plot / 70))));
    const label = "Change in net sales by city, from the biggest rise to the biggest fall: " +
      rows.map((r) => r.city + " " + sign(r.change) + C.shortNum(Math.abs(r.change), true)).join(", ") + ". Each row is a button that sets the City filter.";
    return html`<svg width=${width} height=${h} data-el="tr-movers-plot" role="group" aria-label=${label}>
      ${dom.ticks.map((t, i) => html`<g key=${"t" + t}>
        <line x1=${X(t)} x2=${X(t)} y1=${axisH - 4} y2=${h - 2} stroke=${t === 0 ? CH.ink : CH.grid} strokeWidth=${t === 0 ? 1.5 : 1} />
        ${i % every === 0 || t === 0 ? html`<text x=${X(t)} y=${12} textAnchor="middle" fontSize="12" fontFamily=${CH.font} fill=${CH.text2}>${t === 0 ? "₹0" : sign(t) + C.shortNum(Math.abs(t), true)}</text>` : null}
      </g>`)}
      ${rows.map((r, i) => {
        const y = axisH + i * rowH + rowH / 2, col = r.change >= 0 ? CH.good : CH.bad;
        const name = narrow && r.city.length > 11 ? r.city.slice(0, 10) + "…" : r.city;
        const pick = () => { if (onCity) onCity(r.city); };
        const pct = r.pct == null ? "new" : (r.pct >= 0 ? "▲ " : "▼ ") + Math.abs(r.pct).toFixed(0) + "%";
        return html`<g key=${r.city} role="button" tabIndex="0" className="tr-mover" data-el="tr-movers-row" data-city=${r.city}
            onClick=${pick} onKeyDown=${(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } }}
            aria-label=${r.city + ", " + sign(r.change) + F.money(Math.abs(r.change)) + ", " + F.money(r.prev) + " in the " + prevName.toLowerCase() + " to " + F.money(r.now) + " now. Press to set the City filter to " + r.city + "."}>
          <title>${r.city}. ${F.money(r.prev)} before, ${F.money(r.now)} now. Click to set the City filter.</title>
          <rect x="0" y=${y - rowH / 2} width=${width} height=${rowH} fill="transparent" className="tr-mover-hit" />
          <text x="0" y=${y + 4} fontSize="13" fontFamily=${CH.font} fill=${CH.ink}>${name}</text>
          <line x1=${X(0)} x2=${X(r.change)} y1=${y} y2=${y} stroke=${col} strokeWidth="2" strokeOpacity="0.6" />
          <circle cx=${X(r.change)} cy=${y} r="6" fill=${col} />
          <text x=${width - valW + 12} y=${y + 4} fontSize="13" fontFamily=${CH.font} fill=${CH.ink}>${sign(r.change) + C.shortNum(Math.abs(r.change), true)}<tspan fill=${col} fontWeight="500" dx="8">${pct}</tspan>${narrow ? null : html`<tspan fill=${CH.text2} dx="12">${C.shortNum(r.prev, true)} to ${C.shortNum(r.now, true)}</tspan>`}</text>
        </g>`;
      })}
    </svg>`;
  }
  function Movers({ p }) {
    const [ref, w] = useSize();
    const inner = Math.max(0, w - 36);
    const list = C.moverList(p.risers, p.fallers);
    const rows = (l) => l.map((r) => [r.city, F.money(r.prev), F.money(r.now), F.money(r.change), r.pct == null ? "new" : F.pct(r.pct)]);
    const table = { header: ["City", "Net sales before (₹)", "Net sales now (₹)", "Change (₹)", "Change (%)"], rows: rows(list) };
    const legend = html`<${Legend} id="tr-movers" items=${[{ id: "u", name: "Rose", kind: "dot", color: CH.good }, { id: "d", name: "Fell", kind: "dot", color: CH.bad }]} />`;
    return html`<div ref=${ref} data-el="tr-movers-wrap"><${Card} id="tr-movers" title="Which cities moved the most?" sub=${"Change in net sales in INR, against the " + p.prevName.toLowerCase()} table=${table} st=${p.st} h=${280}
      legend=${legend} foot=${p.foot}>
      ${list.length ? html`<${ChangeList} rows=${list} width=${inner} onCity=${p.onCity} prevName=${p.prevName} />`
        : html`<p className="chart-empty" data-el="tr-movers-none">No city moved by enough to show.</p>`}
    </${Card}></div>`;
  }

  // ---------- mounting ----------
  const roots = new WeakMap();
  function mount(el, node) {
    if (!el) return;
    let root = roots.get(el);
    if (!root) { root = RD.createRoot(el); roots.set(el, root); }
    root.render(node);
  }
  const MemoHeat = memo(Heat), MemoMix = memo(Mix), MemoDiscount = memo(Discount), MemoSupply = memo(Supply), MemoMovers = memo(Movers);
  window.HUFTTrendView = {
    COLORS: CH,
    AXIS: AXIS,
    FMT: F,
    hover: hover,
    headlines: (el, props) => mount(el, html`<${Headlines} ...${props} />`),
    kpis: (el, props) => mount(el, html`<${Tiles} ...${props} />`),
    tree: (el, props) => mount(el, html`<${Tree} ...${props} />`),
    mix: (el, p) => mount(el, html`<${MemoMix} p=${p} />`),
    discount: (el, p) => mount(el, html`<${MemoDiscount} p=${p} />`),
    supply: (el, p) => mount(el, html`<${MemoSupply} p=${p} />`),
    heat: (el, p) => mount(el, html`<${MemoHeat} p=${p} />`),
    movers: (el, p) => mount(el, html`<${MemoMovers} p=${p} />`),
    clear: (el) => { const r = roots.get(el); if (r) { r.unmount(); roots.delete(el); } },
  };
})();
