// A small SVG line chart for the Trends page. No libraries.
// HUFTChart.line(el, { periods, series: [{ name, color, values }], fmt, axisFmt, unitNote })
// axisFmt (optional) writes the y axis labels, for example short lakh values; fmt writes the tooltip.
// Charts share one hover: moving over any chart fires "trends:hover" on document
// with { index, key }, and every chart shows its marker at the period with that key (charts
// with different periods, such as sales and supply, line up by period), or at index when no key.
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const ML = 56, MR = 50, MT = 14, MB = 30;

  function svgEl(name, attrs, text) {
    const n = document.createElementNS(NS, name);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // Axis from 0 (or the minimum when values go negative) up to a round top, 3 to 5 labels.
  function axis(values) {
    let lo = 0, hi = 0;
    values.forEach((v) => { if (v < lo) lo = v; if (v > hi) hi = v; });
    if (hi === lo) hi = lo + 1;
    const raw = (hi - lo) / 4, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const min = Math.floor(lo / step) * step, max = Math.ceil(hi / step) * step;
    const ticks = [];
    for (let t = min; t <= max + step / 2; t += step) ticks.push(Math.abs(t) < step / 1e6 ? 0 : t);
    return { min, max, ticks };
  }

  function line(el, opts) {
    if (el._tchartOff) el._tchartOff();
    el.textContent = "";
    el.classList.add("tchart");
    // Draw in real pixels (viewBox = the container width now) so 12px labels stay 12px.
    // If the box is resized later the svg just scales, so it stays correct.
    const W = Math.max(240, Math.round(el.clientWidth || 640)), H = Math.max(170, Math.min(320, Math.round(W * 0.4)));   // wide charts stop growing taller
    const IW = W - ML - MR, IH = H - MT - MB;
    const periods = opts.periods || [], series = opts.series || [], fmt = opts.fmt || String, axisFmt = opts.axisFmt || fmt;
    const n = periods.length;
    const all = [];
    series.forEach((s) => s.values.forEach((v) => { if (v !== null && v !== undefined) all.push(v); }));
    const ax = axis(all);
    const x = (i) => ML + (n > 1 ? (i * IW) / (n - 1) : IW / 2);
    const y = (v) => MT + IH - ((v - ax.min) / (ax.max - ax.min)) * IH;

    const svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, role: "img", class: "tchart-svg" });
    svg.appendChild(svgEl("title", {}, series.map((s) => s.name).join(", ") + (opts.unitNote ? " (" + opts.unitNote + ")" : "")));

    ax.ticks.forEach((t) => {
      svg.appendChild(svgEl("line", { class: "tchart-grid", x1: ML, x2: W - MR, y1: y(t), y2: y(t) }));
      svg.appendChild(svgEl("text", { class: "tchart-ylabel", x: ML - 8, y: y(t) + 4, "text-anchor": "end" }, axisFmt(t)));
    });
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(IW / 110))));
    periods.forEach((p, i) => {
      if (i % every === 0) {
        svg.appendChild(svgEl("text", { class: "tchart-xlabel", x: x(i), y: H - 8, "text-anchor": "middle" }, p.label));
      }
    });

    const marker = svgEl("line", { class: "tchart-marker", x1: 0, x2: 0, y1: MT, y2: MT + IH });
    marker.style.display = "none";
    svg.appendChild(marker);

    series.forEach((s) => {
      let d = "", pen = false;
      s.values.forEach((v, i) => {
        if (v === null || v === undefined) { pen = false; return; }
        d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1);
        pen = true;
      });
      svg.appendChild(svgEl("path", { class: "tchart-line", d: d, stroke: s.color }));
      s.values.forEach((v, i) => {
        if (v === null || v === undefined) return;
        const hollow = !!(periods[i] && periods[i].part);
        svg.appendChild(svgEl("circle", {
          class: "tchart-pt" + (hollow ? " hollow" : ""), cx: x(i), cy: y(v), r: 3.5,
          stroke: s.color, fill: hollow ? "#fff" : s.color, "data-index": i,
        }));
      });
    });

    const tip = document.createElement("div");
    tip.className = "tchart-tip";
    tip.style.display = "none";
    el.appendChild(svg);
    el.appendChild(tip);

    function showTip(i) {
      tip.textContent = "";
      const head = document.createElement("div");
      head.className = "tchart-tip-head";
      const p = periods[i];
      head.textContent = p.label + (p.part ? (/^Week/.test(p.label) ? " (part week)" : " (part month)") : "");
      tip.appendChild(head);
      series.forEach((s) => {
        const v = s.values[i];
        const row = document.createElement("div");
        const dot = document.createElement("span");
        dot.className = "tchart-dot";
        dot.style.background = s.color;
        const txt = document.createElement("span");
        txt.textContent = s.name + ": " + (v === null || v === undefined ? "no data" : fmt(v));
        row.appendChild(dot);
        row.appendChild(txt);
        tip.appendChild(row);
      });
      const frac = x(i) / W;
      tip.style.left = frac * 100 + "%";
      tip.style.transform = "translateX(" + (frac > 0.6 ? "calc(-100% - 10px)" : "10px") + ")";
      tip.style.display = "";
    }
    function setIndex(i) {
      if (i === null || i === undefined || i < 0 || i >= n) { marker.style.display = "none"; return; }
      marker.setAttribute("x1", x(i));
      marker.setAttribute("x2", x(i));
      marker.style.display = "";
    }

    function onHover(e) {
      if (!svg.isConnected) { off(); return; }
      const det = e.detail || {};
      let i = det.index;
      if (det.key != null && i != null) i = periods.findIndex((p) => p.key === det.key);
      setIndex(i);
      if (i === null || i === undefined || e.detail.source !== el) tip.style.display = "none";
    }
    function off() { document.removeEventListener("trends:hover", onHover); if (el._tchartOff === off) el._tchartOff = null; }
    document.addEventListener("trends:hover", onHover);
    el._tchartOff = off;

    svg.addEventListener("mousemove", (e) => {
      if (!n) return;
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * W;
      let best = 0;
      for (let i = 1; i < n; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
      document.dispatchEvent(new CustomEvent("trends:hover", { detail: { index: best, key: periods[best].key, source: el } }));
      showTip(best);
    });
    svg.addEventListener("mouseleave", () => {
      document.dispatchEvent(new CustomEvent("trends:hover", { detail: { index: null, source: el } }));
    });
  }

  window.HUFTChart = { line: line };
})();
