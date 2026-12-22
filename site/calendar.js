// Date range picker: a button that opens two months side by side.
// Click a start day, then an end day. Days with sales or POs carry a dot.
// Presets give one-click ranges. Only days inside the data range can be picked.
(function (global) {
  "use strict";

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DOW = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
  const iso = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  const parse = (s) => new Date(s + "T00:00:00");
  const nice = (s) => parse(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

  function create(root, opts) {
    const min = opts.min, max = opts.max;
    const sales = new Set(opts.salesDates || []);
    const pos = new Set(opts.poDates || []);
    let from = opts.from, to = opts.to;
    let pending = null;          // first click of a new range
    let hover = null;
    let view = parse(from);      // first month shown
    view.setDate(1);

    root.classList.add("cal");
    root.innerHTML =
      '<button type="button" class="cal-btn" aria-haspopup="dialog" aria-expanded="false">' +
        '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>' +
        '<span class="cal-text"></span><span class="cal-days"></span></button>' +
      '<div class="cal-pop" role="dialog" aria-label="Pick a date range" hidden>' +
        '<div class="cal-presets"></div>' +
        '<div class="cal-body">' +
          '<div class="cal-nav"><button type="button" class="cal-prev" aria-label="Previous month">‹</button>' +
          '<span class="cal-hint">Pick a start date</span>' +
          '<button type="button" class="cal-next" aria-label="Next month">›</button></div>' +
          '<div class="cal-months"></div>' +
          '<div class="cal-legend"><span><i class="cal-dot sales"></i>Sales data</span><span><i class="cal-dot po"></i>POs raised</span></div>' +
          (opts.foot ? '<p class="cal-foot"></p>' : "") +
        "</div></div>";

    const btn = root.querySelector(".cal-btn");
    const pop = root.querySelector(".cal-pop");
    const months = root.querySelector(".cal-months");
    const hint = root.querySelector(".cal-hint");

    const presets = (opts.presets || []).filter((p) => p.from <= p.to);
    // A quick pick shows its name and, under it, the dates it covers.
    root.querySelector(".cal-presets").innerHTML = presets.map((p, i) =>
      '<button type="button" class="cal-preset" data-i="' + i + '"' + (p.id ? ' data-id="' + p.id + '" data-el="cal-preset-' + p.id + '"' : "") + ">" +
      '<span class="cal-preset-name">' + p.label + "</span>" + (p.note ? '<span class="cal-preset-note">' + p.note + "</span>" : "") + "</button>").join("");
    if (opts.foot) root.querySelector(".cal-foot").textContent = opts.foot;

    function label() {
      root.querySelector(".cal-text").textContent = from === to ? nice(from) : nice(from) + "  –  " + nice(to);
      const days = Math.round((parse(to) - parse(from)) / 86400000) + 1;
      root.querySelector(".cal-days").textContent = days + (days === 1 ? " day" : " days");
      root.querySelectorAll(".cal-preset").forEach((b) => {
        const p = presets[+b.dataset.i];
        const on = p.from === from && p.to === to;
        b.classList.toggle("on", on);
        b.setAttribute("aria-pressed", String(on));
      });
    }

    function monthHtml(year, month) {
      const first = new Date(year, month, 1);
      const offset = (first.getDay() + 6) % 7;
      const daysIn = new Date(year, month + 1, 0).getDate();
      let html = '<div class="cal-month"><p class="cal-title">' + MONTHS[month] + " " + year + "</p><div class=\"cal-grid\">" +
        DOW.map((d) => '<span class="cal-dow">' + d + "</span>").join("");
      for (let i = 0; i < offset; i++) html += "<span></span>";
      const lo = pending ? (hover && hover < pending ? hover : pending) : from;
      const hi = pending ? (hover && hover > pending ? hover : pending) : to;
      for (let d = 1; d <= daysIn; d++) {
        const s = iso(new Date(year, month, d));
        const off = s < min || s > max;
        const cls = ["cal-day"];
        if (off) cls.push("off");
        if (s >= lo && s <= hi) cls.push("in");
        if (s === lo) cls.push("start");
        if (s === hi) cls.push("end");
        html += '<button type="button" class="' + cls.join(" ") + '" data-d="' + s + '"' + (off ? " disabled" : "") +
          ' aria-label="' + nice(s) + (sales.has(s) ? ", sales data" : "") + (pos.has(s) ? ", POs raised" : "") + '">' + d +
          '<span class="cal-marks">' + (sales.has(s) ? '<i class="cal-dot sales"></i>' : "") + (pos.has(s) ? '<i class="cal-dot po"></i>' : "") + "</span></button>";
      }
      return html + "</div></div>";
    }

    function draw() {
      const second = new Date(view.getFullYear(), view.getMonth() + 1, 1);
      months.innerHTML = monthHtml(view.getFullYear(), view.getMonth()) + monthHtml(second.getFullYear(), second.getMonth());
      const firstMonth = iso(view).slice(0, 7);
      const lastShown = iso(second).slice(0, 7);
      root.querySelector(".cal-prev").disabled = firstMonth <= min.slice(0, 7);
      root.querySelector(".cal-next").disabled = lastShown >= max.slice(0, 7);
      hint.textContent = pending ? "Now pick an end date" : "Pick a start date";
    }

    function open() {
      pop.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      root.classList.add("open");
      view = parse(from); view.setDate(1);
      if (iso(new Date(view.getFullYear(), view.getMonth() + 1, 1)).slice(0, 7) > max.slice(0, 7)) view.setMonth(view.getMonth() - 1);
      draw();
    }
    function close() {
      pop.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      root.classList.remove("open");
      pending = null; hover = null;
    }
    function commit(f, t) {
      from = f; to = t; pending = null; hover = null;
      label();
      close();
      opts.onChange(from, to);
    }

    btn.addEventListener("click", () => (pop.hidden ? open() : close()));
    root.querySelector(".cal-prev").addEventListener("click", () => { view.setMonth(view.getMonth() - 1); draw(); });
    root.querySelector(".cal-next").addEventListener("click", () => { view.setMonth(view.getMonth() + 1); draw(); });
    months.addEventListener("click", (e) => {
      const b = e.target.closest(".cal-day");
      if (!b || b.disabled) return;
      const d = b.dataset.d;
      if (!pending) { pending = d; hover = null; paint(); hint.textContent = "Now pick an end date"; return; }
      commit(d < pending ? d : pending, d < pending ? pending : d);
    });
    // Hover preview: update the highlight in place (no redraw, so clicks always land).
    function paint() {
      const lo = pending ? (hover && hover < pending ? hover : pending) : from;
      const hi = pending ? (hover && hover > pending ? hover : pending) : to;
      months.querySelectorAll(".cal-day").forEach((b) => {
        const s = b.dataset.d;
        b.classList.toggle("in", s >= lo && s <= hi);
        b.classList.toggle("start", s === lo);
        b.classList.toggle("end", s === hi);
      });
    }
    months.addEventListener("mouseover", (e) => {
      const b = e.target.closest(".cal-day");
      if (!pending || !b || b.disabled || b.dataset.d === hover) return;
      hover = b.dataset.d;
      paint();
    });
    root.querySelector(".cal-presets").addEventListener("click", (e) => {
      const b = e.target.closest(".cal-preset");
      if (!b) return;
      const p = presets[+b.dataset.i];
      commit(p.from, p.to);
    });
    document.addEventListener("click", (e) => { if (!pop.hidden && !root.contains(e.target)) close(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !pop.hidden) { close(); btn.focus(); } });

    label();
    return {
      set(f, t) { from = f; to = t; pending = null; label(); },
      get() { return { from, to }; },
      open, close,
    };
  }

  global.HUFTCalendar = { create: create };
})(window);
