// Trends page drawing: React + Recharts (site/vendor/), written with htm so no build step is needed.
// trends.js owns the data (one API call per chart) and the controls; this file only draws.
//   HUFTTrendView.kpis(el, props)   the summary cards: Home's number, change badge, sparkline
//   HUFTTrendView.drill(el, props)  the clicked card's metric as bars with value labels
//   HUFTTrendView.main(el, props)   net sales as bars plus a 7-day average line
//   HUFTTrendView.ring(el, props)   each platform's share of net sales, as a ring
//   HUFTTrendView.grid(el, props)   one section's small chart cards
// Every bar, point and table cell is the API's value for that period. The 7-day average is the
// only number worked out here, from the daily bars it sits on.
(function () {
  "use strict";
  const R = window.React, RD = window.ReactDOM, RC = window.Recharts;
  const html = window.htm.bind(R.createElement);
  const { useState, useMemo } = R;
  const { ResponsiveContainer, ComposedChart, LineChart, Line, Bar, Cell, LabelList, XAxis, YAxis, CartesianGrid, Tooltip } = RC;

  const css = (name, fallback) => (getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback);
  const INK = {
    grid: css("--line", "#ebe9e5"), axis: css("--line-strong", "#d6d3cd"), tick: css("--text-3", "#8a8a8a"),
    text2: css("--text-2", "#5c5c5c"), ink: css("--ink", "#151515"), surface: css("--white", "#ffffff"),
    font: css("--font", "Rubik, sans-serif"), mark: css("--mark", "#e0560e"), soft: css("--orange-soft", "#fd8542"),
  };
  // Bar colours, from the dashboard's orange: soft bars under the dark average line; full orange elsewhere.
  const BAR = {
    main: { base: "#f7b896", hover: INK.mark },
    drill: { base: INK.mark, hover: "#c4470a" },
    small: { base: INK.soft, hover: INK.mark },
  };
  const DIM = 0.32;              // the other bars while one is hovered
  const PLOT_H = 240, MAIN_H = 300, DRILL_H = 260;
  const LABEL_ALL_UP_TO = 14;    // more bars than this: label only the peak, the low and the latest
  const SYNC = "huft-trends";    // hover one chart, every chart shows the same period
  const MOTION = !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const AXIS_TICK = { fontSize: 12, fill: INK.tick, fontFamily: INK.font };

  // Rows for Recharts: one per period, series values under s0, s1, ... (names can hold spaces).
  function rowsOf(periods, series, avg) {
    return periods.map((p, i) => {
      const row = { key: p.key, label: p.label, part: !!p.part };
      series.forEach((s, j) => { row["s" + j] = s.values[i] == null ? null : s.values[i]; });
      if (avg) row.avg = avg[i];
      return row;
    });
  }
  // Trailing average over w periods; null until there are w periods, and wherever one has no value.
  function movingAverage(values, w) {
    return values.map((_, i) => {
      if (i < w - 1) return null;
      const win = values.slice(i - w + 1, i + 1);
      return win.some((v) => v == null) ? null : win.reduce((a, b) => a + b, 0) / w;
    });
  }
  // Which bars carry a value label: all of them when there are few, else the peak, the low and the latest.
  function labelled(values) {
    const idx = values.map((v, i) => (v == null ? -1 : i)).filter((i) => i >= 0);
    if (idx.length <= LABEL_ALL_UP_TO) return new Set(idx);
    let hi = idx[0], lo = idx[0];
    idx.forEach((i) => { if (values[i] > values[hi]) hi = i; if (values[i] < values[lo]) lo = i; });
    return new Set([hi, lo, idx[idx.length - 1]]);
  }

  // ---------- tooltip: value first, series name after, a short key ----------
  function Tip(props) {
    const { active, payload, fmt, series, grain, avgName } = props;
    if (!active || !payload || !payload.length) return null;
    const row = payload[0].payload;
    const part = row.part ? (grain === "week" ? "part week" : grain === "month" ? "part month" : "") : "";
    return html`<div className="tt">
      <div className="tt-head">${row.label}${part ? html` <span className="tt-part">${part}</span>` : null}</div>
      ${payload.filter((p) => p.value != null).map((p) => {
        const isAvg = p.dataKey === "avg";
        const s = isAvg ? { name: avgName, color: INK.ink } : series[+p.dataKey.slice(1)];
        return html`<div className=${"tt-row" + (isAvg ? " tt-avg" : "")} key=${p.dataKey}>
          <span className="tt-key" style=${{ background: isAvg ? INK.ink : p.color || s.color }}></span>
          <strong className="tt-val">${fmt(p.value)}</strong><span className="tt-name">${s.name}</span></div>`;
      })}
    </div>`;
  }

  function Legend({ series, hidden, toggle, keyColor, avgName }) {
    const avg = avgName ? html`<span className="tl-one tl-avg"><span className="tl-key tl-key-line"></span>${avgName}</span>` : null;
    if (series.length < 2) return html`<div className="tl"><span className="tl-one"><span className="tl-key tl-key-bar"
      style=${{ background: keyColor || series[0].color }}></span>${series[0].name}</span>${avg}</div>`;
    return html`<div className="tl" role="group" aria-label="Show or hide platforms">
      ${series.map((s) => {
        const on = !hidden.has(s.name);
        return html`<button type="button" key=${s.name} className=${"tl-btn" + (on ? "" : " off")} aria-pressed=${on} onClick=${() => toggle(s.name)}
          title=${(on ? "Hide " : "Show ") + s.name}><span className="tl-key" style=${{ background: s.color }}></span>${s.name}</button>`;
      })}
    </div>`;
  }

  function Table({ periods, series, fmt }) {
    return html`<div className="tv-wrap"><table className="tv">
      <thead><tr><th scope="col">Period</th>${series.map((s) => html`<th scope="col" key=${s.name}>${s.name}</th>`)}</tr></thead>
      <tbody>${periods.map((p, i) => html`<tr key=${p.key}>
        <th scope="row" className=${p.part ? "tv-part" : ""} title=${p.part ? "Part period" : ""}>${p.label}</th>
        ${series.map((s) => html`<td key=${s.name}>${fmt(s.values[i])}</td>`)}</tr>`)}</tbody>
    </table></div>`;
  }

  const axes = (axisFmt) => [
    html`<${CartesianGrid} key="g" vertical=${false} stroke=${INK.grid} />`,
    html`<${XAxis} key="x" dataKey="label" tickLine=${false} axisLine=${{ stroke: INK.axis }} minTickGap=${24} tickMargin=${8} tick=${AXIS_TICK} />`,
    html`<${YAxis} key="y" width=${64} tickLine=${false} axisLine=${false} tickCount=${5} tickFormatter=${axisFmt}
      domain=${[(lo) => Math.min(0, lo), "auto"]} tick=${AXIS_TICK} />`,
  ];

  // A value label over a bar: drawn for the bars in show, and for the hovered bar.
  const barLabel = (show, hover, axisFmt) => function BarLabel(p) {
    const { x, y, width, value, index } = p;
    if (value == null || x == null || !(show.has(index) || index === hover)) return null;
    const on = index === hover;
    return html`<text className=${"bar-label" + (on ? " on" : "")} x=${x + width / 2} y=${y - 6} textAnchor="middle"
      fontSize=${11} fontFamily=${INK.font} fill=${on ? INK.ink : INK.text2} fontWeight=${on ? 600 : 500}>${axisFmt(value)}</text>`;
  };

  // Bars for one or more series. One series: the hovered bar darkens, the others fade, and value
  // labels sit on the peak, the low and the latest (every bar when there are few). Several series:
  // grouped bars in the platforms' colours. avg: a line over the bars (one series only).
  function BarPlot({ periods, series, fmt, axisFmt, hidden, grain, colors, labels, avg, avgName, height }) {
    const [hover, setHover] = useState(null);
    const one = series.length === 1;
    const avgValues = useMemo(() => (avg && one ? movingAverage(series[0].values, avg) : null), [series, avg, one]);
    const rows = useMemo(() => rowsOf(periods, series, avgValues), [periods, series, avgValues]);
    const show = useMemo(() => (labels && one ? labelled(series[0].values) : new Set()), [series, labels, one]);
    const move = (st) => setHover(st && st.isTooltipActive && st.activeTooltipIndex != null ? st.activeTooltipIndex : null);
    return html`<${ResponsiveContainer} width="100%" height=${height}>
      <${ComposedChart} data=${rows} syncId=${SYNC} syncMethod="value" margin=${{ top: labels ? 22 : 10, right: 14, bottom: 4, left: 4 }}
          barCategoryGap=${one ? "22%" : "16%"} barGap=${2} onMouseMove=${move} onMouseLeave=${() => setHover(null)} accessibilityLayer=${true}>
        ${axes(axisFmt)}
        <${Tooltip} content=${html`<${Tip} fmt=${fmt} series=${series} grain=${grain} avgName=${avgName} />`}
          cursor=${{ fill: INK.grid, fillOpacity: 0.45 }} isAnimationActive=${false} wrapperStyle=${{ outline: "none", zIndex: 5 }} />
        ${series.map((s, j) => html`<${Bar} key=${s.name} dataKey=${"s" + j} name=${s.name} hide=${hidden.has(s.name)}
            fill=${one ? colors.base : s.color} radius=${[4, 4, 0, 0]} maxBarSize=${one ? 40 : 18}
            isAnimationActive=${MOTION} animationDuration=${450} animationEasing="ease-out">
          ${one ? rows.map((r, i) => html`<${Cell} key=${r.key} fill=${hover === i ? colors.hover : colors.base}
              fillOpacity=${hover == null || hover === i ? 1 : DIM} />`) : null}
          ${one && labels ? html`<${LabelList} dataKey=${"s" + j} content=${barLabel(show, hover, axisFmt)} />` : null}
        </${Bar}>`)}
        ${avgValues ? html`<${Line} type="monotone" dataKey="avg" name=${avgName} stroke=${INK.ink} strokeWidth=${2.25} dot=${false}
          activeDot=${{ r: 4, stroke: INK.surface, strokeWidth: 2, fill: INK.ink }} connectNulls=${false}
          isAnimationActive=${MOTION} animationDuration=${700} />` : null}
      </${ComposedChart}>
    </${ResponsiveContainer}>`;
  }

  // Several platforms over many periods: smooth lines, each with its latest value written at its end.
  const endLabel = (n, fmt, color) => function EndLabel(p) {
    if (p.index !== n - 1 || p.value == null) return null;
    return html`<text className="line-end" x=${p.x + 6} y=${p.y + 4} fontSize=${11} fontFamily=${INK.font} fontWeight=${600} fill=${color}>${fmt(p.value)}</text>`;
  };
  function LinePlot({ periods, series, fmt, axisFmt, hidden, grain }) {
    const rows = useMemo(() => rowsOf(periods, series), [periods, series]);
    const n = rows.length;
    return html`<${ResponsiveContainer} width="100%" height=${PLOT_H}>
      <${LineChart} data=${rows} syncId=${SYNC} syncMethod="value" margin=${{ top: 10, right: 56, bottom: 4, left: 4 }} accessibilityLayer=${true}>
        ${axes(axisFmt)}
        <${Tooltip} content=${html`<${Tip} fmt=${fmt} series=${series} grain=${grain} />`} cursor=${{ stroke: INK.axis, strokeWidth: 1 }}
          isAnimationActive=${false} wrapperStyle=${{ outline: "none", zIndex: 5 }} />
        ${series.map((s, j) => html`<${Line} key=${s.name} type="monotone" dataKey=${"s" + j} name=${s.name} stroke=${s.color} strokeWidth=${2.25}
          dot=${n <= 16 ? { r: 3, strokeWidth: 0, fill: s.color } : false} activeDot=${{ r: 5, stroke: INK.surface, strokeWidth: 2, fill: s.color }}
          hide=${hidden.has(s.name)} connectNulls=${false} isAnimationActive=${MOTION} animationDuration=${600}>
          ${hidden.has(s.name) ? null : html`<${LabelList} dataKey=${"s" + j} content=${endLabel(n, axisFmt, s.color)} />`}
        </${Line}>`)}
      </${LineChart}>
    </${ResponsiveContainer}>`;
  }

  // One chart card. view: { id, label, sub, estimate, area, status, periods, series, fmt, axisFmt,
  // emptyText, error, onRetry, stale }. opts: { kind: "bars" | "lines", colors, labels, avg, avgName,
  // height, onClose, chartId, title, className }. Without a kind: one series draws as bars, several as lines.
  const Card = R.memo(function Card({ view, grain, opts }) {
    const o = opts || {};
    const [hidden, setHidden] = useState(() => new Set());
    const [table, setTable] = useState(false);
    const toggle = (name) => setHidden((h) => { const n = new Set(h); n.has(name) ? n.delete(name) : n.add(name); return n; });
    const height = o.height || PLOT_H;
    const has = !!(view.series && view.periods && view.periods.length && view.series.length);
    const one = !!view.series && view.series.length === 1;
    const kind = o.kind || (one ? "bars" : "lines");
    const colors = o.colors || BAR.small;
    const avg = o.avg && one && view.periods && view.periods.length > o.avg ? o.avg : null;
    let body;
    if (view.status === "error") {
      body = html`<p className="chart-empty chart-error">Couldn't load${view.error ? ": " + view.error : ""}. <button type="button" className="w-retry" onClick=${view.onRetry}>Retry</button></p>`;
    } else if (!view.series) {
      body = html`<div className="t-wait" style=${{ height: height + "px" }}><span>Loading…</span></div>`;
    } else if (!has) {
      body = html`<p className="chart-empty" style=${{ minHeight: height + "px" }}>${view.emptyText}</p>`;
    } else if (table) {
      body = html`<${Table} periods=${view.periods} series=${view.series} fmt=${view.fmt} />`;
    } else if (kind === "lines") {
      body = html`<${LinePlot} periods=${view.periods} series=${view.series} fmt=${view.fmt} axisFmt=${view.axisFmt} hidden=${hidden} grain=${grain} />`;
    } else {
      body = html`<${BarPlot} periods=${view.periods} series=${view.series} fmt=${view.fmt} axisFmt=${view.axisFmt} hidden=${hidden} grain=${grain}
        colors=${colors} labels=${o.labels !== false} avg=${avg} avgName=${o.avgName} height=${height} />`;
    }
    return html`<figure className=${"panel trend-card" + (view.stale ? " w-stale" : "") + (o.className ? " " + o.className : "")}
        data-chart=${o.chartId || view.id} data-metric=${view.id}
        style=${view.area ? { gridArea: view.area } : null} aria-busy=${view.status === "loading"}>
      <figcaption>
        <div className="tc-head">
          <span className="chart-title">${o.title || view.label}${view.estimate ? html` <span className="tag">Estimate</span>` : null}</span>
          <span className="tc-tools">
            ${has && view.status !== "error" ? html`<button type="button" className="tv-toggle" aria-pressed=${table} onClick=${() => setTable(!table)}>${table ? "Chart" : "Table"}</button>` : null}
            ${o.onClose ? html`<button type="button" className="tc-close" aria-label="Close" title="Close" onClick=${o.onClose}>×</button>` : null}
          </span>
        </div>
        <span className="chart-sub">${view.sub}</span>
      </figcaption>
      ${has && !table && view.status !== "error" ? html`<${Legend} series=${view.series} hidden=${hidden} toggle=${toggle}
        keyColor=${kind === "bars" && one ? colors.base : null} avgName=${avg ? o.avgName : null} />` : null}
      ${body}
    </figure>`;
  });

  function Grid({ views, grain }) {
    return views.map((v) => html`<${Card} key=${v.id} view=${v} grain=${grain} />`);
  }

  // ---------- summary cards ----------
  // A sparkline of the period values: a line over a soft fill, the latest point marked.
  function Spark({ values, color }) {
    const W = 120, H = 34;
    const pts = (values || []).map((v, i) => [i, v]).filter((p) => p[1] != null);
    if (pts.length < 2) return html`<svg className="kpi-spark" viewBox=${"0 0 " + W + " " + H} aria-hidden="true"></svg>`;
    const n = values.length, lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
    const x = (i) => 2 + (i * (W - 4)) / Math.max(1, n - 1);
    const y = (v) => H - 3 - (hi === lo ? 0.5 : (v - lo) / (hi - lo)) * (H - 8);
    const d = pts.map((p, k) => (k ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("");
    const first = pts[0], last = pts[pts.length - 1];
    const fill = d + "L" + x(last[0]).toFixed(1) + " " + H + "L" + x(first[0]).toFixed(1) + " " + H + "Z";
    return html`<svg className="kpi-spark" viewBox=${"0 0 " + W + " " + H} preserveAspectRatio="none" aria-hidden="true">
      <path d=${fill} fill=${color} fillOpacity=${0.1} />
      <path className="kpi-spark-line" d=${d} fill="none" stroke=${color} strokeWidth=${1.75} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <circle cx=${x(last[0])} cy=${y(last[1])} r=${2.6} fill=${color} />
    </svg>`;
  }
  // items: [{ key, label, value, unit, estimate, badge: { text, tone } | null, note, spark, color, status }]
  function Kpis({ items, active, onPick, compareText }) {
    return items.map((it) => {
      const on = active === it.key;
      return html`<button type="button" key=${it.key} className=${"panel kpi" + (on ? " on" : "") + (it.status === "loading" ? " w-stale" : "")}
          data-kpi=${it.key} aria-pressed=${on} onClick=${() => onPick(it.key)} title=${on ? "Hide the chart" : "Show " + it.label + " by period"}>
        <span className="kpi-label">${it.label}${it.estimate ? html` <span className="tag">Estimate</span>` : null}</span>
        ${it.status === "error" ? html`<span className="kpi-value kpi-error">–</span>` : html`<span className="kpi-value">${it.value}</span>`}
        <span className="kpi-unit">${it.unit || ""}</span>
        <span className="kpi-foot">
          ${it.badge ? html`<span className=${"kpi-badge " + it.badge.tone}>${it.badge.text}</span>` : null}
          <span className="kpi-note">${it.badge ? compareText : it.note || ""}</span>
        </span>
        <${Spark} values=${it.spark} color=${it.color || INK.mark} />
      </button>`;
    });
  }

  // ---------- the platform share ring ----------
  // slices: [{ name, color, value }]; total: their sum. Hover a slice or a row to read it.
  function Ring({ slices, total, fmt, pctFmt, title, sub, status, emptyText, centre }) {
    const [hover, setHover] = useState(null);
    const RAD = 80, WIDTH = 26, C = 2 * Math.PI * RAD, GAP = 3;
    const share = (v) => (total > 0 ? (100 * (v || 0)) / total : null);
    let at = 0;
    const segs = total > 0 ? slices.map((s, i) => {
      const len = (Math.max(0, s.value || 0) / total) * C;
      const seg = { i, s, len, at };
      at += len;
      return seg;
    }).filter((g) => g.len > 0) : [];
    const live = hover != null ? slices[hover] : null;
    let body;
    if (status === "error") body = html`<p className="chart-empty chart-error">Couldn't load the platform split.</p>`;
    else if (!slices.length) body = html`<div className="t-wait" style=${{ height: "220px" }}><span>Loading…</span></div>`;
    else if (!(total > 0)) body = html`<p className="chart-empty" style=${{ minHeight: "220px" }}>${emptyText}</p>`;
    else body = html`<div className="ring-body">
      <svg className="ring-svg" viewBox="0 0 200 200" role="img" aria-label=${title}>
        <circle cx="100" cy="100" r=${RAD} fill="none" stroke=${INK.grid} strokeWidth=${WIDTH} />
        ${segs.map((g) => html`<circle key=${g.s.name} className="ring-seg" cx="100" cy="100" r=${RAD} fill="none"
          stroke=${g.s.color} strokeWidth=${hover === g.i ? WIDTH + 6 : WIDTH}
          strokeDasharray=${Math.max(0.5, g.len - (segs.length > 1 ? GAP : 0)) + " " + C} strokeDashoffset=${-g.at}
          transform="rotate(-90 100 100)" opacity=${hover == null || hover === g.i ? 1 : 0.35}
          onMouseEnter=${() => setHover(g.i)} onMouseLeave=${() => setHover(null)} />`)}
        <text x="100" y="96" textAnchor="middle" className="ring-big">${live ? pctFmt(share(live.value)) : fmt(total)}</text>
        <text x="100" y="118" textAnchor="middle" className="ring-small">${live ? live.name : centre}</text>
      </svg>
      <ul className="ring-list">
        ${slices.map((s, i) => html`<li key=${s.name} className=${"ring-row" + (hover === i ? " on" : "")} data-name=${s.name}
            onMouseEnter=${() => setHover(i)} onMouseLeave=${() => setHover(null)}>
          <span className="ring-key" style=${{ background: s.color }}></span>
          <span className="ring-name">${s.name}</span>
          <strong className="ring-share">${pctFmt(share(s.value))}</strong>
          <span className="ring-val">${fmt(s.value)}</span>
        </li>`)}
      </ul>
    </div>`;
    return html`<figure className=${"panel trend-card ring-card" + (status === "loading" && slices.length ? " w-stale" : "")} data-chart="platform_share">
      <figcaption>
        <div className="tc-head"><span className="chart-title">${title}</span></div>
        <span className="chart-sub">${sub}</span>
      </figcaption>
      ${body}
    </figure>`;
  }

  const roots = new WeakMap();
  const rootOf = (el) => { if (!roots.has(el)) roots.set(el, RD.createRoot(el)); return roots.get(el); };
  const DRILL = { kind: "bars", colors: BAR.drill, labels: true, height: DRILL_H, chartId: "drill", className: "drill-card" };
  const MAIN = { kind: "bars", colors: BAR.main, labels: false, height: MAIN_H, chartId: "net_sales", className: "main-card" };
  window.HUFTTrendView = {
    grid: (el, props) => rootOf(el).render(html`<${Grid} ...${props} />`),
    kpis: (el, props) => rootOf(el).render(html`<${Kpis} ...${props} />`),
    // drill and main: { view, grain, title, ... }, or null to clear.
    drill: (el, props) => rootOf(el).render(props && props.view ? html`<${Card} key=${props.view.id} view=${props.view} grain=${props.grain}
      opts=${Object.assign({}, DRILL, { title: props.title, onClose: props.onClose })} />` : null),
    main: (el, props) => rootOf(el).render(props && props.view ? html`<${Card} view=${props.view} grain=${props.grain}
      opts=${Object.assign({}, MAIN, { title: props.title, avg: props.avg, avgName: props.avgName })} />` : null),
    ring: (el, props) => rootOf(el).render(props ? html`<${Ring} ...${props} />` : null),
    helpers: { movingAverage: movingAverage, labelled: labelled },
  };
})();
