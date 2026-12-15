// Trends page drawing: React + Recharts (site/vendor/), written with htm so no build step is needed.
// trends.js owns the data (one API call per chart) and the controls; this file only draws.
//   HUFTTrendView.grid(el, props)  one section's chart cards
//   HUFTTrendView.zoom(el, props)  the zoom strip (net sales with a brush) in the Trends bar
// Every value drawn is the API's value for that period: zoom only picks which periods show.
(function () {
  "use strict";
  const R = window.React, RD = window.ReactDOM, RC = window.Recharts;
  const html = window.htm.bind(R.createElement);
  const { useState, useMemo } = R;
  const { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, AreaChart, Area, Brush } = RC;

  const css = (name, fallback) => (getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback);
  const INK = {
    grid: css("--line", "#ebe9e5"), axis: css("--line-strong", "#d6d3cd"), tick: css("--text-3", "#8a8a8a"),
    surface: css("--white", "#ffffff"), accent: css("--orange", "#ff6d1f"), font: css("--font", "Rubik, sans-serif"),
  };
  const PLOT_H = 240;            // fixed: wide charts never get squat, narrow ones never get tiny
  const DOTS_UP_TO = 16;         // more points than this: no dots, the crosshair finds the period
  const SYNC = "huft-trends";    // hover one chart, every chart shows the same period
  const MOTION = !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  // Rows for Recharts: one per period, series values under s0, s1, ... (names can hold spaces).
  function rowsOf(periods, series) {
    return periods.map((p, i) => {
      const row = { key: p.key, label: p.label, part: !!p.part };
      series.forEach((s, j) => { row["s" + j] = s.values[i] == null ? null : s.values[i]; });
      return row;
    });
  }
  // The periods inside the zoom (period keys compare as text within one grain).
  function zoomed(periods, series, zoom) {
    if (!zoom) return { periods, series };
    const keep = periods.map((p) => p.key >= zoom.from && p.key <= zoom.to);
    return { periods: periods.filter((_, i) => keep[i]), series: series.map((s) => Object.assign({}, s, { values: s.values.filter((_, i) => keep[i]) })) };
  }

  // ---------- tooltip: value first, series name after, a short line key ----------
  function Tip(props) {
    const { active, payload, fmt, series, grain } = props;
    if (!active || !payload || !payload.length) return null;
    const row = payload[0].payload;
    const part = row.part ? (grain === "week" ? "part week" : grain === "month" ? "part month" : "") : "";
    return html`<div className="tt">
      <div className="tt-head">${row.label}${part ? html` <span className="tt-part">${part}</span>` : null}</div>
      ${payload.map((p) => {
        const s = series[+p.dataKey.slice(1)];
        return html`<div className="tt-row" key=${p.dataKey}>
          <span className="tt-key" style=${{ background: s.color }}></span>
          <strong className="tt-val">${fmt(p.value)}</strong><span className="tt-name">${s.name}</span></div>`;
      })}
    </div>`;
  }

  // A point's dot (few points only); a part week or month gets a hollow one.
  const dotOf = (color) => function Dot(p) {
    if (p.cx == null || p.cy == null || p.value == null) return html`<g key=${p.index}></g>`;
    const part = p.payload && p.payload.part;
    return html`<circle key=${p.index} className="recharts-dot recharts-line-dot" cx=${p.cx} cy=${p.cy} r=${3.5}
      fill=${part ? INK.surface : color} stroke=${part ? color : INK.surface} strokeWidth=${2} />`;
  };

  function Legend({ series, hidden, toggle }) {
    if (series.length < 2) return html`<div className="tl"><span className="tl-one"><span className="tl-key" style=${{ background: series[0].color }}></span>${series[0].name}</span></div>`;
    return html`<div className="tl" role="group" aria-label="Show or hide lines">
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

  function Plot({ periods, series, fmt, axisFmt, hidden, grain }) {
    const rows = useMemo(() => rowsOf(periods, series), [periods, series]);
    const few = rows.length <= DOTS_UP_TO;
    return html`<${ResponsiveContainer} width="100%" height=${PLOT_H}>
      <${LineChart} data=${rows} syncId=${SYNC} syncMethod="value" margin=${{ top: 10, right: 14, bottom: 4, left: 4 }} accessibilityLayer=${true}>
        <${CartesianGrid} vertical=${false} stroke=${INK.grid} />
        <${XAxis} dataKey="label" tickLine=${false} axisLine=${{ stroke: INK.axis }} minTickGap=${28} tickMargin=${8}
          tick=${{ fontSize: 12, fill: INK.tick, fontFamily: INK.font }} padding=${{ left: 8, right: 8 }} />
        <${YAxis} width=${64} tickLine=${false} axisLine=${false} tickCount=${5} tickFormatter=${axisFmt}
          domain=${[(lo) => Math.min(0, lo), "auto"]} tick=${{ fontSize: 12, fill: INK.tick, fontFamily: INK.font }} />
        <${Tooltip} content=${html`<${Tip} fmt=${fmt} series=${series} grain=${grain} />`} cursor=${{ stroke: INK.axis, strokeWidth: 1 }}
          isAnimationActive=${false} wrapperStyle=${{ outline: "none", zIndex: 5 }} />
        ${series.map((s, j) => html`<${Line} key=${s.name} type="linear" dataKey=${"s" + j} name=${s.name} stroke=${s.color} strokeWidth=${2}
          dot=${few ? dotOf(s.color) : false} activeDot=${{ r: 5, stroke: INK.surface, strokeWidth: 2, fill: s.color }}
          hide=${hidden.has(s.name)} connectNulls=${false} isAnimationActive=${MOTION} animationDuration=${300} />`)}
      </${LineChart}>
    </${ResponsiveContainer}>`;
  }

  // One chart card. view: { id, label, sub, estimate, area, status, periods, series, fmt, axisFmt,
  // emptyText, error, onRetry, stale }.
  const Card = R.memo(function Card({ view, zoom, grain }) {
    const [hidden, setHidden] = useState(() => new Set());
    const [table, setTable] = useState(false);
    const toggle = (name) => setHidden((h) => { const n = new Set(h); n.has(name) ? n.delete(name) : n.add(name); return n; });
    const z = useMemo(() => (view.series ? zoomed(view.periods, view.series, zoom) : null), [view.periods, view.series, zoom]);
    let body;
    if (view.status === "error") {
      body = html`<p className="chart-empty chart-error">Couldn't load${view.error ? ": " + view.error : ""}. <button type="button" className="w-retry" onClick=${view.onRetry}>Retry</button></p>`;
    } else if (!z) {
      body = html`<div className="t-wait" style=${{ height: PLOT_H + "px" }}><span>Loading…</span></div>`;
    } else if (!z.periods.length || !z.series.length) {
      body = html`<p className="chart-empty" style=${{ minHeight: PLOT_H + "px" }}>${view.emptyText}</p>`;
    } else if (table) {
      body = html`<${Table} periods=${z.periods} series=${z.series} fmt=${view.fmt} />`;
    } else {
      body = html`<${Plot} periods=${z.periods} series=${z.series} fmt=${view.fmt} axisFmt=${view.axisFmt} hidden=${hidden} grain=${grain} />`;
    }
    const canTable = view.status !== "error" && z && z.periods.length && z.series.length;
    return html`<figure className=${"panel trend-card" + (view.stale ? " w-stale" : "")} data-chart=${view.id}
        style=${view.area ? { gridArea: view.area } : null} aria-busy=${view.status === "loading"}>
      <figcaption>
        <div className="tc-head">
          <span className="chart-title">${view.label}${view.estimate ? html` <span className="tag">Estimate</span>` : null}</span>
          ${canTable ? html`<button type="button" className="tv-toggle" aria-pressed=${table} onClick=${() => setTable(!table)}>${table ? "Chart" : "Table"}</button>` : null}
        </div>
        <span className="chart-sub">${view.sub}</span>
      </figcaption>
      ${z && z.series.length && !table && view.status !== "error" ? html`<${Legend} series=${z.series} hidden=${hidden} toggle=${toggle} />` : null}
      ${body}
    </figure>`;
  });

  function Grid({ views, zoom, grain }) {
    return views.map((v) => html`<${Card} key=${v.id} view=${v} zoom=${zoom} grain=${grain} />`);
  }

  // The zoom strip: the picked platforms' net sales with a brush; dragging it zooms every chart.
  function Zoom({ periods, values, range, onRange }) {
    const rows = useMemo(() => periods.map((p, i) => ({ label: p.label, v: values[i] == null ? null : values[i] })), [periods, values]);
    let frame = 0;
    const change = (e) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => onRange(e.startIndex, e.endIndex));
    };
    // The brush holds its own small line of net sales (Recharts "panorama"); the outer chart only carries the data.
    return html`<${ResponsiveContainer} width="100%" height=${50}>
      <${LineChart} data=${rows} margin=${{ top: 0, right: 12, bottom: 0, left: 12 }}>
        <${Brush} dataKey="label" y=${2} height=${46} travellerWidth=${12} stroke=${INK.axis} fill=${INK.surface}
          startIndex=${range[0]} endIndex=${range[1]} onChange=${change} tickFormatter=${(l) => l}>
          <${LineChart} margin=${{ top: 6, right: 0, bottom: 6, left: 0 }}>
            <${YAxis} hide=${true} domain=${["dataMin", "dataMax"]} />
            <${Line} type="linear" dataKey="v" stroke=${INK.accent} strokeWidth=${1.5} dot=${false} isAnimationActive=${false} />
          </${LineChart}>
        </${Brush}>
      </${LineChart}>
    </${ResponsiveContainer}>`;
  }

  const roots = new WeakMap();
  const rootOf = (el) => { if (!roots.has(el)) roots.set(el, RD.createRoot(el)); return roots.get(el); };
  window.HUFTTrendView = {
    grid: (el, props) => rootOf(el).render(html`<${Grid} ...${props} />`),
    zoom: (el, props) => rootOf(el).render(props ? html`<${Zoom} key=${props.version} ...${props} />` : null),
  };
})();
