/* RCA page: the list of cases (#rca) and one case (#rca/12), and the Investigate buttons on Home and Trends.
   A case is drawn from its saved result, so an old case never changes. Only opening a level inside
   an item asks the server for more (api/rca/routes.py). Names go in as text, never as HTML. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("rca-root"), STARTS = ["rca-start", "rca-start-trends"];      // Home and Trends
  if (!root) return;
  const api = window.HUFTApi;
  const LEVELS = [["day", "Day"], ["platform", "Platform"], ["region", "Region"], ["city", "City"],
                  ["brand", "Brand"], ["category", "Category"], ["variant", "Variant"]];
  const NAME = Object.fromEntries(LEVELS);
  const NEXT = { platform: "region", region: "city", city: "variant", brand: "category", category: "variant", variant: "city" };
  const DEPTH = { net: 0, orders: 1, aov: 1, atq: 2, asp: 2, mrp: 3, discount: 3, mix: 3 };
  const SHOWN = 10;
  /* Names for the tree's parts by key, with the formula under each (client review C1, 30 Dec 2026).
     A case saved earlier still says Orders in its saved labels, so the page never reads them. */
  const BOX = {
    net: ["Net sales", "Cities with sales × Sales per city"], orders: ["Cities with sales", "Cities with at least one sale"],
    aov: ["Sales per city", "Units per city × ASP"], atq: ["Units per city", "Units sold ÷ Cities with sales"],
    asp: ["ASP", "Average selling price: net sales ÷ units sold"], mrp: ["MRP", "Full price per unit"],
    discount: ["Discount", "% off MRP"], mix: ["Product mix", "Which products sold"],
  };
  /* One glossary for the list and every case (client review 5.2 and section 8). An i button beside a term opens it. */
  const GLOSSARY = [
    ["case", "Case", "One saved look at net sales for the dates and filters you picked. It keeps its numbers until you press Run again."],
    ["expected", "Expected", "Net sales the trend of the four earlier periods with the same length and weekdays points to."],
    ["gap", "Gap vs expected", "Actual net sales minus expected net sales. Above zero means sales were higher than expected."],
    ["change", "Change vs expected", "The gap as a % of expected net sales, for the whole case or one item."],
    ["range", "Normal range", "Twice the usual swing on each side of expected, and at least 5% each side. A case outside it is unusual."],
    ["result", "Result", "Normal, Outside normal range, or Total normal with some cities or variants unusual."],
    ["status", "Status", "Where the work is: Open, In review or Closed. A case closes once its real cause is saved."],
    ["cities", "Cities with sales", "Cities where at least one unit sold in the period."],
    ["percity", "Sales per city", "Net sales divided by cities with sales."],
    ["units", "Units per city", "Units sold divided by cities with sales."],
    ["asp", "ASP", "Average selling price: net sales divided by units sold."],
    ["discount", "Discount", "How far below MRP the selling price was, as a % of MRP. Shown only as a %."],
    ["mix", "Product mix", "The part of the price change that comes from which products sold."],
    ["share", "Share of total gap", "An item's gap divided by the case's whole gap. Items that moved the other way get a negative share."],
    ["stands", "Stands out", "A place or product with at least 20% of the gap, 1.5 times its fair share, its own change of 5% or more and at least 30 units."],
    ["unusual", "Moved unusually", "A city or variant outside its own normal range, even when the total looks fine."],
    ["low", "Low volume", "Fewer than 30 expected units. Big % changes on so few units are less reliable."],
    ["events", "Marked events", "Sale or festival dates you enter. They are left out when working out expected sales."],
    ["recheck", "Recheck", "A look at the first full week after an action's due date, to see what sales did."],
    ["cause", "Real cause", "What really happened, saved by the team. A case needs one before it closes."],
  ];
  const TERM = Object.fromEntries(GLOSSARY.map((g) => [g[0], g]));
  function info(key) {
    const g = TERM[key];
    return node("button", { type: "button", class: "rca-info", title: g[2], "aria-label": "What " + g[1] + " means", onclick: (e) => {
      e.preventDefault(); e.stopPropagation();
      const box = root.querySelector('[data-el="rca-glossary"]'), dt = root.querySelector("#rca-g-" + key);
      if (!box || !dt) return;
      box.open = true;
      root.querySelectorAll(".rca-g-on").forEach((x) => x.classList.remove("rca-g-on"));
      dt.classList.add("rca-g-on");
      dt.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    } }, "i");
  }
  const drawGlossary = () => node("details", { class: "rca-card rca-fold", "data-el": "rca-glossary" },
    node("summary", {}, node("h2", {}, "Words on this page")),
    node("dl", { class: "rca-glossary" }, GLOSSARY.map(([key, term, text]) => [node("dt", { id: "rca-g-" + key }, term), node("dd", {}, text)])));

  /* How to read the page: open on the first visit, folded after that (client review 5.1). */
  const HELP = {
    list: ["Each row is one look at net sales for the dates and platforms picked.",
      "Result says if sales were outside the normal range. Status says if work is still open.",
      "Gap vs expected is actual minus expected net sales. Expected follows the trend of the four earlier periods.",
      "Click a case name to see what moved, where it happened and the likely reasons.",
      "To start a case, pick up to 14 days on Home or Trends, set filters and press Investigate net sales."],
    case: ["The figures at the top compare actual net sales with expected for these dates.",
      "What moved shows how cities with sales, units per city and price changed net sales.",
      "Where it happened shows the biggest places, the pairs to act on and every level. Click a name to look inside it.",
      "Why it happened gives likely reasons with the evidence for and against. Please confirm them.",
      "Follow up holds the action, owner and due date. Save the real cause before closing the case."],
  };
  function drawHelp(kind) {
    let seen = false;
    try { seen = localStorage.getItem("rca-help-" + kind) === "seen"; } catch (e) { seen = true; }
    const box = node("details", { class: "rca-card rca-fold rca-help", "data-el": "rca-help", open: seen ? null : "" },
      node("summary", {}, node("h2", {}, "How to read this page")),
      node("ol", { class: "rca-how" }, HELP[kind].map((t) => node("li", {}, t))));
    box.addEventListener("toggle", () => { if (!box.open) try { localStorage.setItem("rca-help-" + kind, "seen"); } catch (e) { /* private mode */ } });
    return box;
  }

  /* The rule behind each cause, shown when you point at its result (client review C4). */
  const RULE = {
    offer: "Supported when the discount moved by at least 2 points and units moved the matching way.",
    discount: "Supported when the discount got at least 2 points deeper and that was the biggest drag on sales.",
    mrp: "Supported when MRP moved by at least 2% the matching way, or its effect was the biggest.",
    osa: "Supported when availability in dark stores moved by at least 10 points the way sales moved.",
    listing: "Supported when listing in dark stores moved by at least 10 points the way sales moved.",
    category: "Supported when the category in this city moved at least 5% the same way, and by at least half the item's own change.",
    dispatch: "Supported when HUFT delivered under 70% of what was asked and the dark stores ran short.",
    received: "Supported when the city's warehouses got under 70% of their usual units and the dark stores ran short.",
    stuck: "Supported when the warehouses got their stock but the dark stores still ran short.",
    competitor: "There is no data on this, so it cannot be checked.",
  };
  const STATUS = { open: "Open", review: "In review", closed: "Closed" };
  let token = 0;

  // ---------- small helpers ----------
  const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const money = (v) => (v == null ? "–" : (v < 0 ? "−" : "") + "₹" + inr.format(Math.abs(Math.round(v))));
  const signed = (v, f) => (v == null ? "–" : (v > 0 ? "+" : "") + f(v));
  const pct = (v) => (v == null ? "–" : (v < 0 ? "−" : "") + dec.format(Math.abs(v)) + "%");
  const date = (iso, year) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", Object.assign({ day: "numeric", month: "short" }, year ? { year: "numeric" } : {}));
  /* One date style everywhere (client review, section 7): 10 to 16 May 2027, 28 May to 3 Jun 2027,
     30 Dec 2026 to 3 Jan 2027. Times carry the year: 28 Dec 2026, 8:10 pm. */
  const range = (a, b) => {
    if (a === b) return date(a, true);
    const x = new Date(a + "T00:00:00"), y = new Date(b + "T00:00:00");
    if (x.getFullYear() !== y.getFullYear()) return date(a, true) + " to " + date(b, true);
    return (x.getMonth() === y.getMonth() ? String(x.getDate()) : date(a)) + " to " + date(b, true);
  };
  const when = (s) => new Date(s * 1000).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  const minus = (t) => (t == null ? t : String(t).replace(/(^|[\s(])-(?=\d)/g, "$1−"));      // one minus sign in text too
  const plain = (err) => String(err.message || err).replace(/ \(r_[0-9a-f]+\)$/, "");
  const side = (v) => (v < 0 ? "rca-down" : v > 0 ? "rca-up" : "");

  function node(tag, props, ...kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (v == null || v === false) return;
      if (k === "class") e.className = v; else if (k === "onclick") e.addEventListener("click", v); else e.setAttribute(k, v);
    });
    kids.flat().forEach((k) => { if (k != null && k !== false) e.append(k); });
    return e;
  }
  const card = (el, title, ...kids) => node("section", { class: "rca-card", "data-el": el, "aria-label": title }, node("h2", {}, title), ...kids);
  /* One part inside a card (layout A, 30 Dec 2026): Where it happened holds four of them. */
  const block = (el, title, ...kids) => node("section", { class: "rca-part", "data-el": el, "aria-label": [].concat(title)[0].trim() }, node("h3", {}, title), ...kids);
  const SVG = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, ...kids) {
    const e = document.createElementNS(SVG, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => { if (v != null) e.setAttribute(k, v); });
    kids.flat(Infinity).forEach((k) => { if (k != null) e.append(k); });
    return e;
  }
  const lakhs = (v) => (Math.abs(v) >= 1e5 ? "₹" + (Math.abs(v) / 1e5).toFixed(2) + " lakh" : money(Math.abs(v)));

  /* cols: [title, isNumber, draw(row)] */
  function table(rows, cols, caption) {
    return node("div", { class: "rca-scroll", tabindex: "0", role: "region", "aria-label": caption },
      node("table", { class: "rca-table" },
        node("caption", { class: "sr-only" }, caption),
        node("thead", {}, node("tr", {}, cols.map((c) => node("th", { scope: "col", class: c[1] ? "n" : null }, c[0])))),
        node("tbody", {}, rows.map((r) => node("tr", { class: r.rest ? "rca-rest" : null }, cols.map((c) => {
          const v = c[2](r);
          const td = v instanceof HTMLTableCellElement ? v : node("td", { class: c[1] ? "n" : null }, v);
          if (c[0]) td.setAttribute("data-label", c[0]);
          return td;
        }))))));
  }
  const gapCell = (key, f) => (r) => node("td", { class: "n " + side(r[key]) }, signed(r[key], f));
  const variantName = (r) => [r.label, node("small", {}, [r.size, r.platform].filter(Boolean).join(" · "))];

  // ---------- the list ----------
  function drawList(cases, alerts) {
    return [drawHelp("list"), drawMonitor(alerts), drawTiles(cases)].concat(drawCases(cases), drawAlerts(alerts), drawGlossary()).filter(Boolean);
  }

  const lastCheck = (a) => {
    if (!a.last) return "Last automatic check: not run yet.";
    const d = new Date(a.last.week + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + 6);
    return "Last week checked: " + range(a.last.week, d.toISOString().slice(0, 10)) + ". " + (a.last.case_id ? "It started a case." : "Everything was normal.");
  };

  /* One line: are alerts on, when they last ran, the next marked event, and how to start a case (client review L5, L7). */
  function drawMonitor(a) {
    const today = new Date().toISOString().slice(0, 10);
    const next = (a.events || []).filter((e) => e.to >= today).sort((x, y) => (x.from < y.from ? -1 : 1))[0];
    return node("section", { class: "rca-card rca-monitor", "data-el": "rca-monitor", "aria-label": "Automatic alerts and new cases" },
      node("div", { class: "rca-monitor-facts" },
        node("span", { class: "rca-mark" + (a.on ? " good" : " quiet") }, a.on ? "Automatic alerts on" : "Automatic alerts off"),
        node("span", { class: "rca-note" }, lastCheck(a)),
        next ? node("span", { class: "rca-note" }, "Next marked event: " + next.name + ", " + date(next.from, true) + " to " + date(next.to, true) + ".") : null),
      node("div", { class: "rca-monitor-new" },
        node("a", { class: "rca-btn rca-dark", href: "#home", "data-el": "rca-new" }, "New investigation"),
        node("small", {}, "Pick up to 14 days on Home or Trends, set filters, then press Investigate net sales.")));
  }

  /* Four counts over the cases, so you see what needs a look before reading rows. */
  function drawTiles(cases) {
    if (!cases.length) return null;
    const unusual = (c) => (c.unusual_cities || 0) + (c.unusual_variants || 0);
    const open = cases.filter((c) => c.status === "open").length;
    const out = cases.filter((c) => c.outside);
    const parts = cases.filter((c) => !c.outside && unusual(c) > 0);
    const rise = out.filter((c) => c.gap > 0).length;
    const tiles = [
      ["Open cases", open, open ? "Not closed yet" : "None open"],
      ["Outside normal range", out.length, out.length ? rise + " rise, " + (out.length - rise) + " fall" : "None"],
      ["Normal, with unusual parts", parts.length, parts.length ? "Cities or variants moved on their own" : "None"],
      ["Closed", cases.filter((c) => c.status === "closed").length, "With a real cause saved"],
    ];
    return node("div", { class: "rca-tiles", "data-el": "rca-tiles" }, tiles.map(([label, n, note]) =>
      node("div", { class: "rca-card rca-tile" }, node("span", { class: "rca-tile-label" }, label), node("b", {}, String(n)), node("small", {}, note))));
  }

  /* Automatic alerts: on or off, the last week checked and the marked events. Only admins can change them. */
  /* A step that is hard to take back asks once more, on the page itself (client review L8). */
  function sure(button, yes, run) {
    const wrap = node("span", { class: "rca-sure" }, button);
    button.addEventListener("click", () => {
      const ok = node("button", { type: "button", class: "rca-btn rca-danger", onclick: run }, yes);
      const no = node("button", { type: "button", class: "rca-link", onclick: () => { wrap.replaceChildren(button); button.focus(); } }, "Cancel");
      wrap.replaceChildren(ok, " ", no);
      ok.focus();
    });
    return wrap;
  }

  function drawAlerts(a, open) {
    const admin = (api.me() || {}).role === "admin";
    const msg = node("p", { class: "rca-warn", role: "alert", "data-el": "rca-alerts-msg", hidden: "" });
    let box = null;
    const change = (send) => async (e) => {
      const button = e.currentTarget;
      button.disabled = true; msg.hidden = true;
      try { const fresh = drawAlerts(await send(), true); box.replaceWith(fresh); fresh.querySelector("h2").focus(); }
      catch (err) { msg.textContent = plain(err); msg.hidden = false; button.disabled = false; }
    };
    const week = (iso) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + 6); return range(iso, d.toISOString().slice(0, 10)); };
    const input = (id, label, type) => node("label", { class: "rca-field" }, label, node("input", { id: id, type: type, maxlength: type === "text" ? "80" : null }));
    const value = (id) => $(id).value;
    const events = a.events.length ? table(a.events, [
      ["Event", false, (e) => e.name], ["Dates", false, (e) => range(e.from, e.to)], ["Added by", false, (e) => e.added_by],
      ...(admin ? [["Actions", false, (e) => sure(node("button", { type: "button", class: "rca-link", "aria-label": "Remove " + e.name }, "Remove"), "Yes, remove", change(() => api.del("/rca/events/" + e.id)))]] : []),
    ], "Marked events") : node("p", { class: "rca-note" }, "No events marked yet.");
    if (a.events.length) events.classList.add("rca-cards");
    /* Folded into one line until you open it (client review L8). The line says if alerts are on and when they ran. */
    box = node("details", { class: "rca-card rca-fold", "data-el": "rca-alerts", open: open ? "" : null },
      node("summary", {}, node("h2", {}, "Alert rules and marked events"),
        node("span", { class: "rca-note" }, "Automatic alerts are " + (a.on ? "on. " : "off. ") + lastCheck(a) + " "
          + (a.events.length ? a.events.length + " marked event" + (a.events.length === 1 ? "." : "s.") : "No marked events."))),
      node("p", { class: "rca-note" }, node("b", {}, "Automatic alerts are " + (a.on ? "on. " : "off. ")),
        "When on, each data run checks the newest full week, in total and for each platform. A case starts by itself when one of these moves out of its range:"),
      node("ul", { class: "rca-how", "data-el": "rca-rules" },
        node("li", {}, "Net sales or cities with sales: more than " + a.floor_pct + "% from the trend, or a wider range for a platform whose sales swing a lot."),
        node("li", {}, "ASP or MRP: more than " + (a.price_pct != null ? a.price_pct : 3) + "% from the trend, or more than they usually swing."),
        node("li", {}, "Discount: more than " + (a.discount_pts != null ? a.discount_pts : 2) + " points from the trend, or more than it usually swings.")),
      node("p", { class: "rca-note" }, "Inside a case the normal range is worked out again for those dates, so it can be wider or narrower than the alert limit."),
      a.last ? node("p", { class: "rca-note" }, "Last week checked: " + week(a.last.week) + ". ",
        a.last.case_id ? node("a", { class: "rca-link", href: "#rca/" + a.last.case_id }, "It started a case.") : "Everything was normal.") : null,
      a.problem_at ? node("p", { class: "rca-warn" }, "The check could not run on " + when(a.problem_at) + ". The next data run tries again.") : null,
      msg,
      admin ? (a.on ? sure(node("button", { type: "button", class: "rca-btn rca-gap", "data-el": "rca-alerts-switch" }, "Turn alerts off"), "Yes, turn alerts off", change(() => api.post("/rca/alerts", { on: false })))
        : node("button", { type: "button", class: "rca-btn rca-gap", "data-el": "rca-alerts-switch", onclick: change(() => api.post("/rca/alerts", { on: true })) }, "Turn alerts on")) : null,
      node("h3", {}, "Sales and festival dates (marked events) ", info("events")),
      node("p", { class: "rca-note" }, "Mark dates for sales, festivals or other unusual days, such as Diwali. RCA leaves these dates out when it works out expected sales. A case for a week with a marked event is labelled Marked event, because sales may differ from a normal week."),
      events,
      admin ? node("div", { class: "rca-form" }, input("rca-ev-name", "Event name", "text"), input("rca-ev-from", "First day", "date"), input("rca-ev-to", "Last day", "date"),
        node("button", { type: "button", class: "rca-btn", onclick: change(() => api.post("/rca/events", { name: value("rca-ev-name"), from: value("rca-ev-from"), to: value("rca-ev-to") })) }, "Add event")) : null);
    box.querySelector("h2").tabIndex = -1;
    return box;
  }

  function drawCases(cases) {
    if (!cases.length) {
      return [card("rca-list", "Cases", node("p", { class: "rca-note" },
        "No cases yet. On Home, pick the dates and filters you want to look into (14 days at most), then press Investigate net sales."))];
    }
    /* The same label for a case started by hand and one started by an alert (client review L4). */
    const unusual = (c) => {
      const part = (n, one, many) => (n ? n + " " + (n === 1 ? one : many) : null);
      return [part(c.unusual_cities || 0, "city", "cities"), part(c.unusual_variants || 0, "variant", "variants")].filter(Boolean).join(" and ");
    };
    const result = (c) => (c.state === "failed" ? node("span", { class: "rca-mark quiet" }, "Could not run")
      : c.outside ? node("span", { class: "rca-mark" }, "Outside normal range")
      : unusual(c) ? node("span", { class: "rca-mark" }, "Total normal, " + unusual(c) + " unusual")
      : c.origin === "auto" ? node("span", { class: "rca-mark" }, "Total normal, a part is not") : node("span", { class: "rca-mark quiet" }, "Normal"));
    let show = "all", order = "new";
    const rows = node("div", {});
    const RANK = (c) => (c.state === "failed" ? 3 : c.outside ? 0 : unusual(c) ? 1 : 2);
    const SORT = { new: (a, b) => b.created_at - a.created_at, gap: (a, b) => Math.abs(b.gap || 0) - Math.abs(a.gap || 0), result: (a, b) => RANK(a) - RANK(b) || Math.abs(b.gap || 0) - Math.abs(a.gap || 0) };
    const sorts = [["new", "Newest first"], ["gap", "Biggest gap"], ["result", "Result"]].map(([key, name]) =>
      node("button", { type: "button", class: "chip", "data-sort": key, onclick: () => { order = key; pick(show); } }, name));
    const todo = (c) => (c.owner ? c.owner + ", due " + date(c.due, true) : c.status === "closed" ? "Done" : c.outside ? "No action yet"
      : unusual(c) ? "Review " + unusual(c) + " unusual" : "Nothing needed, close as normal");
    const chips = [["all", "All"], ...Object.entries(STATUS)].map(([key, name]) => node("button", { type: "button", class: "chip", "data-show": key, onclick: () => pick(key) },
      name + " " + (key === "all" ? cases.length : cases.filter((c) => c.status === key).length)));
    const cols = [
      ["Case", false, (c) => [node("a", { class: "rca-link", href: "#rca/" + c.id }, c.title), node("small", {}, range(c.from, c.to))]],
      ["Gap vs expected", true, gapCell("gap", money)],
      ["Change vs expected", true, gapCell("change_pct", pct)],
      ["Result", false, (c) => [result(c), c.muted ? node("span", { class: "rca-mark quiet" }, "Marked event") : null]],
      ["What we found", false, (c) => node("td", { class: "rca-wrap rca-found" }, c.finding || "–")],
      ["Status", false, (c) => [node("span", { class: "rca-mark " + (c.status === "closed" ? "quiet" : "info") }, STATUS[c.status]), node("small", {}, todo(c))]],
      ["Started by", false, (c) => [c.started_by, node("small", {}, when(c.created_at))]],
    ];
    function pick(key) {
      show = key;
      chips.forEach((b) => { const on = b.dataset.show === show; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      sorts.forEach((b) => { const on = b.dataset.sort === order; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      const picked = (show === "all" ? cases : cases.filter((c) => c.status === show)).slice().sort(SORT[order]);
      const list = picked.length ? table(picked, cols, "RCA cases") : node("p", { class: "rca-note" }, "No cases here.");
      if (picked.length) list.classList.add("rca-cards");
      rows.replaceChildren(list);
    }
    pick("all");
    return [card("rca-list", "Cases", node("div", { class: "rca-tabs", role: "group", "aria-label": "Status" }, chips),
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Sort" }, sorts),
      node("p", { class: "rca-note" }, "Gap vs expected ", info("gap"), " is actual net sales minus expected net sales. Expected ", info("expected"), " follows the trend of the four earlier periods of the same length and weekdays."),
      rows)];
  }

  // ---------- one case ----------
  /* What the weekly check found, one line for each box outside its range. */
  function drawAlert(c) {
    if (!c.alert) return null;
    const show = (a, v) => (a.unit === "%" ? pct(v) : a.box === "orders" ? inr.format(Math.round(v)) : money(v));
    const name = (a) => a.scope + " " + (a.box === "asp" || a.box === "mrp" ? BOX[a.box][0] : (BOX[a.box] ? BOX[a.box][0] : a.label).toLowerCase());
    const events = c.muted && c.result ? c.result.events.filter((e) => e.from <= c.to && e.to >= c.from).map((e) => e.name) : [];
    return node("div", { class: "rca-alert", "data-el": "rca-alert" }, node("h3", {}, "What started this case"),
      node("ul", { class: "rca-how" }, c.alert.map((a) => node("li", {}, name(a) + " " + show(a, a.actual) + ", normal range " + show(a, a.low) + " to " + show(a, a.high)))),
      c.muted ? node("p", { class: "rca-note" }, "This week has a marked event" + (events.length ? " (" + events.join(", ") + ")" : "") + ", so a change is expected.") : null);
  }

  /* What expected means for this case, with the dates it comes from (client review L2). */
  function baseline(r) {
    const w = r.windows || [];
    if (!w.length) return null;
    const first = w.map((x) => x.from).sort()[0], last = w.map((x) => x.to).sort()[w.length - 1];
    return node("p", { class: "rca-note", "data-el": "rca-baseline" },
      "Expected follows the trend of the " + w.length + " earlier periods with the same weekdays, " + range(first, last) + ". "
      + "Gap vs expected is actual net sales minus expected net sales.");
  }

  function drawHead(c) {
    const again = node("button", { type: "button", class: "rca-btn", "data-el": "rca-rerun" }, "Run again");
    const msg = node("p", { class: "rca-warn", role: "alert", hidden: "" });
    again.addEventListener("click", async () => {
      again.disabled = true; again.textContent = "Running…"; msg.hidden = true;
      const t = token;
      try {
        const fresh = await api.post("/rca/cases/" + c.id + "/rerun", {});
        if (t === token) put(drawCase(fresh), true);
      } catch (err) { msg.textContent = plain(err); msg.hidden = false; again.disabled = false; again.textContent = "Run again"; }
    });
    const e = c.result && c.result.expected;
    return node("section", { class: "rca-card", "data-el": "rca-head", "aria-label": "Case" },
      node("a", { class: "rca-link", href: "#rca" }, "← All cases"),
      node("div", { class: "rca-head" },
        node("div", {}, node("h2", {}, c.title, " ", node("span", { class: "rca-mark " + (c.status === "closed" ? "quiet" : "info"), "data-el": "rca-status" }, STATUS[c.status])),
          node("p", { class: "rca-note" }, "Net sales, " + range(c.from, c.to) + ". Started by " + c.started_by + ", last run " + when(c.ran_at) + "."),
          c.result && c.result.test_data ? node("span", { class: "rca-mark", "data-el": "rca-test-data" }, c.result.test_data) : null),
        node("div", { class: "rca-tools" },
          c.result ? node("a", { class: "rca-btn", "data-el": "rca-excel", href: "/api/v1/rca/cases/" + c.id + "/excel", download: "" }, "Download Excel") : null,
          again)),
      msg,
      c.error ? node("p", { class: "rca-warn", "data-el": "rca-error" }, "This case could not run. " + c.error) : null,
      c.data_changed && c.result ? node("p", { class: "rca-warn", "data-el": "rca-changed" }, "New data has loaded since this case ran. These are the saved numbers. Press Run again to use the new data.") : null,
      drawAlert(c),
      c.result ? node("p", { class: "rca-headline", "data-el": "rca-headline" }, c.result.headline) : null,
      c.finding ? node("p", { class: "rca-finding", "data-el": "rca-finding" }, c.finding) : null,
      c.result ? baseline(c.result) : null,
      e ? node("div", { class: "rca-sum" }, node("dl", { class: "rca-facts" }, [
        ["Expected", money(e.expected)], ["Actual", money(e.actual)],
        ["Gap vs expected", node("span", { class: side(e.gap) }, signed(e.gap, money)), signed(e.change_pct, pct) + " vs expected"],
        ["Normal range", money(e.low) + " to " + money(e.high), null, "small"],
      ].map((f) => node("div", {}, node("dt", {}, f[0], { Expected: info("expected"), "Gap vs expected": info("gap"), "Normal range": info("range") }[f[0]] || null),
        node("dd", { class: f[3] }, f[1], f[2] ? node("small", {}, f[2]) : null)))),
      dayChart(c.result.days || [], e.gap)) : null);
  }

  /* Day by day: actual against expected, with each day's change under it (client review C6).
     From the saved days, so an old case gets it too. The sentence names the days that made most of the gap. */
  const weekday = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { weekday: "short" }) + " " + new Date(iso + "T00:00:00").getDate();
  function peak(days, gap) {
    let best = null;
    for (let n = 1; n <= Math.min(3, days.length - 1); n++) {
      for (let i = 0; i + n <= days.length; i++) {
        const sum = days.slice(i, i + n).reduce((t, d) => t + d.gap, 0);
        if (sum * gap > 0 && sum / gap >= 0.5 && (!best || n < best.n || (n === best.n && sum / gap > best.share))) best = { i, n, share: sum / gap };
      }
      if (best) break;
    }
    return best;
  }
  function dayChart(days, gap) {
    if (days.length < 2) return null;
    const W = 560, H = 210, L = 8, R = 8, T = 12, B = 42;
    const all = days.flatMap((d) => [d.expected, d.actual]).filter((v) => v != null);
    let lo = Math.min(...all), hi = Math.max(...all);
    const pad = (hi - lo) * 0.15 || hi * 0.05 || 1; lo -= pad; hi += pad;
    const step = (W - L - R) / (days.length - 1);
    const X = (i) => L + i * step, Y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
    const line = (key) => days.map((d, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(d[key]).toFixed(1)).join(" ");
    const area = days.map((d, i) => X(i).toFixed(1) + "," + Y(d.actual).toFixed(1)).concat(days.slice().reverse().map((d, j) => X(days.length - 1 - j).toFixed(1) + "," + Y(d.expected).toFixed(1))).join(" ");
    const big = days.reduce((b, d, i) => (Math.abs(d.gap) > Math.abs(days[b].gap) ? i : b), 0);
    const edge = (x) => Math.min(Math.max(x, 26), W - 26);
    const chart = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "rca-chart", role: "img",
      "aria-label": "Net sales each day, actual against expected. " + days.map((d) => weekday(d.day) + " " + signed(d.change_pct, pct)).join(", ") },
      svg("polygon", { points: area, class: gap >= 0 ? "rca-area-up" : "rca-area-down" }),
      svg("path", { d: line("expected"), class: "rca-line-exp" }),
      svg("path", { d: line("actual"), class: "rca-line-act" }),
      days.map((d, i) => [
        svg("circle", { cx: X(i).toFixed(1), cy: Y(d.actual).toFixed(1), r: i === big ? 4.5 : 3, class: "rca-dot" }),
        svg("text", { x: edge(X(i)).toFixed(1), y: H - 24, class: "rca-axis" }, weekday(d.day)),
        svg("text", { x: edge(X(i)).toFixed(1), y: H - 6, class: "rca-axis " + (d.gap > 0 ? "up" : d.gap < 0 ? "down" : "") + (i === big ? " big" : "") }, d.change_pct == null ? "–" : signed(d.change_pct, pct)),
      ]));
    const p = peak(days, gap);
    const said = p ? Math.round(100 * p.share) + "% of the " + (gap > 0 ? "gain" : "fall") + " came on "
      + (p.n === 1 ? weekday(days[p.i].day) : weekday(days[p.i].day) + " to " + weekday(days[p.i + p.n - 1].day)) + "." : null;
    return node("figure", { class: "rca-days", "data-el": "rca-days" },
      node("figcaption", {}, node("span", { class: "rca-key act" }, "Actual"), node("span", { class: "rca-key exp" }, "Expected"),
        node("span", { class: "rca-note" }, "Change vs expected under each day")),
      chart, said ? node("p", { class: "rca-note", "data-el": "rca-peak" }, said) : null);
  }

  /* Expected to actual in three steps: cities, units per city and selling price. Price is one step, MRP,
     discount and mix together, because discount is never shown in rupees (CLAUDE.md rule 4). */
  function bridge(tree) {
    const by = Object.fromEntries(tree.map((b) => [b.key, b]));
    if (!by.net || by.net.expected == null || !by.orders || !by.atq || !by.asp) return null;
    const steps = [["Expected", by.net.expected, "total"], ["Cities with sales", by.orders.effect, "step"], ["Units per city", by.atq.effect, "step"],
      ["Selling price", by.asp.effect, "step"], ["Actual", by.net.actual, "total"]];
    let run = by.net.expected;
    const ends = [by.net.expected, by.net.actual];
    steps.forEach(([, v, kind]) => { if (kind === "step") { run += v || 0; ends.push(run); } });
    const lo0 = Math.min(...ends), hi0 = Math.max(...ends), span = (hi0 - lo0) || hi0 * 0.1 || 1;
    const lo = Math.max(0, lo0 - span * 0.6), hi = hi0 + span * 0.25;
    const W = 520, L = 132, R = 96, ROW = 34, H = ROW * steps.length + 22;
    const X = (v) => L + (v - lo) / (hi - lo) * (W - L - R);
    run = by.net.expected;
    const rows = steps.map(([name, v, kind], i) => {
      const y = i * ROW + 4;
      let bar, label, cls;
      if (kind === "total") { bar = [X(lo), X(v)]; label = money(v); cls = name === "Expected" ? "rca-bar-exp" : "rca-bar-act"; }
      else { const a = run, b = run + (v || 0); run = b; bar = [X(Math.min(a, b)), X(Math.max(a, b))]; label = signed(v || 0, money); cls = v > 0 ? "rca-bar-up" : v < 0 ? "rca-bar-down" : "rca-bar-flat"; }
      return [svg("text", { x: 0, y: y + 17, class: "rca-axis name" }, name),
        svg("rect", { x: bar[0].toFixed(1), y: y + 3, width: Math.max(bar[1] - bar[0], 2).toFixed(1), height: 20, rx: 3, class: cls }),
        svg("text", { x: W, y: y + 17, class: "rca-axis val " + (kind === "step" ? (v > 0 ? "up" : v < 0 ? "down" : "") : "") }, label)];
    });
    return node("figure", { class: "rca-bridge", "data-el": "rca-bridge" },
      svg("svg", { viewBox: "0 0 " + W + " " + H, class: "rca-chart", role: "img",
        "aria-label": "From expected " + money(by.net.expected) + " to actual " + money(by.net.actual) + ": cities with sales " + signed(by.orders.effect, money)
          + ", units per city " + signed(by.atq.effect, money) + ", selling price " + signed(by.asp.effect, money) }, rows,
        svg("text", { x: L, y: H - 4, class: "rca-axis" }, "Scale starts at " + lakhs(lo))),
      node("figcaption", { class: "rca-note" }, "Selling price holds MRP, discount and mix together."));
  }

  function drawTree(tree) {
    const val = (b, v) => (v == null ? "–" : b.unit === "%" ? pct(v) : b.key === "orders" ? inr.format(Math.round(v))
      : b.key === "atq" ? dec.format(v) : money(v));
    const parents = new Set(tree.map((b) => b.parent).filter(Boolean));
    const closed = new Set();
    const up = Object.fromEntries(tree.map((b) => [b.key, b.parent]));
    const hiddenBy = (key) => { for (let k = up[key]; k; k = up[k]) if (closed.has(k)) return true; return false; };
    let rows = [];
    const sync = () => rows.forEach((tr, i) => {
      const key = tree[i].key; tr.hidden = hiddenBy(key);
      const btn = tr.querySelector(".rca-fold-btn");
      if (btn) { const shut = closed.has(key); btn.textContent = shut ? "▸" : "▾"; btn.setAttribute("aria-expanded", String(!shut)); }
    });
    const flip = (key) => () => { if (closed.has(key)) closed.delete(key); else closed.add(key); sync(); };
    const all = (shut) => () => { closed.clear(); if (shut) parents.forEach((k) => closed.add(k)); sync(); };
    const grid = table(tree, [
        ["Driver", false, (b) => node("td", { class: "rca-in" + DEPTH[b.key] },
          parents.has(b.key) ? node("button", { type: "button", class: "rca-fold-btn", "aria-label": "Open or close the rows under " + (BOX[b.key] || [b.label])[0], onclick: flip(b.key) }, "▾") : null,
          (BOX[b.key] || [b.label])[0], BOX[b.key] ? node("small", {}, BOX[b.key][1]) : null)],
        ["Expected", true, (b) => val(b, b.expected)],
        ["Actual", true, (b) => val(b, b.actual)],
        ["Effect on net sales", true, (b) => ("effect" in b ? node("td", { class: "n " + side(b.effect) }, signed(b.effect, money)) : "–")],
        ["Effect (% of expected sales)", true, gapCell("effect_pct", pct)],
        ["Flag", false, (b) => (b.outside ? node("span", { class: "rca-mark" }, "Outside normal range") : "")],
      ], "What moved");
    rows = [...grid.querySelectorAll("tbody tr")];
    sync();
    return card("rca-tree", "What moved",
      node("p", { class: "rca-note" }, "How each driver changed net sales. Units per city and ASP can pull in opposite ways, so read them together."),
      node("div", { class: "rca-moved" }, bridge(tree),
        node("div", {}, node("div", { class: "rca-tabs" }, node("button", { type: "button", class: "chip", onclick: all(false) }, "Open all"),
          node("button", { type: "button", class: "chip", onclick: all(true) }, "Close all")), grid,
          node("p", { class: "rca-note" }, "Add only the rows straight under the same parent. The effect of discount is shown only as a %."))));
  }

  /* The share of the case's whole gap, with its sign: a part moving the other way has a negative share. */
  const shareOf = (v, gap) => (gap ? pct(100 * v / gap) : "–");

  const MIN_UNITS = 30;
  const lowVolume = (r) => (r.units_expected != null && r.units_expected < MIN_UNITS
    ? node("span", { class: "rca-mark quiet", title: TERM.low[2] }, "Low volume") : null);

  function drawShort(short, gap) {
    if (!short.rows.length) return null;
    const fresh = short.rows.some((x) => "stands_out" in x);      // run from 30 Dec 2026, across every region
    const rest = gap - short.gap;
    const rows = fresh ? short.rows.concat([{ rest: true, city: "Everything else", label: "Smaller pairs", gap: rest }]) : short.rows;
    const say = !fresh ? "The biggest city and variant pairs in the places and products that stand out."
      : short.why === "found" ? "The " + short.rows.length + " biggest city and variant pairs across all regions. Stands out marks the pairs in the places and products that stand out."
      : "Nothing stands out, so these are only the biggest gaps. They are not the reason.";
    return block("rca-short", gap > 0 ? "Where the growth came from" : "Act on",
      node("p", { class: "rca-note" }, say, " Together they are " + money(short.gap) + ", or " + shareOf(short.gap, gap) + " of the " + money(gap) + " gap."),
      !fresh ? node("p", { class: "rca-warn", "data-el": "rca-old-rule" }, "This case was saved with the earlier rule, which only looked inside the places that stand out. Press Run again for the biggest pairs across all regions.") : null,
      table(rows, [
        ["City", false, (r) => (r.rest ? node("b", {}, r.city) : r.city)], ["Variant", false, (r) => (r.rest ? r.label : variantName(r))],
        ["Expected", true, (r) => (r.rest ? "" : money(r.expected))], ["Actual", true, (r) => (r.rest ? "" : money(r.actual))],
        ["Units expected to actual", true, (r) => (r.rest || r.units_expected == null ? "" : dec.format(r.units_expected) + " to " + inr.format(Math.round(r.units_actual)))],
        ["Gap vs expected", true, gapCell("gap", money)],
        ["Share of total gap", true, (r) => shareOf(r.gap, gap)],
        ["Flag", false, (r) => (r.rest ? "" : [fresh && r.stands_out ? node("span", { class: "rca-mark" }, "Stands out") : null, lowVolume(r)])],
      ], "City and variant pairs to act on"));
  }

  /* Biggest contributors: the cities or categories that moved the same way as the total, from every region,
     with the rest in one line so the rows add up to the gap (client review C2). From the saved levels. */
  /* Gains, falls and net across cities, so a net figure does not hide what moved each way (client review C7). */
  function drawSpread(r) {
    const cities = ((r.levels.find((l) => l.by === "city") || {}).rows || []).filter((x) => x.gap);
    if (!cities.length) return null;
    const up = cities.filter((x) => x.gap > 0), down = cities.filter((x) => x.gap < 0);
    const sum = (xs) => xs.reduce((t, x) => t + x.gap, 0);
    const gap = r.expected.gap, same = gap >= 0 ? up.length : down.length;
    return node("div", { class: "rca-spread", "data-el": "rca-spread" },
      node("span", {}, "Cities that rose ", node("b", { class: "rca-up" }, signed(sum(up), money)), " (" + up.length + ")"),
      node("span", {}, "Cities that fell ", node("b", { class: "rca-down" }, signed(sum(down), money)), " (" + down.length + ")"),
      node("span", {}, "Net ", node("b", { class: side(gap) }, signed(gap, money))),
      same >= 0.6 * cities.length && cities.length >= 5 ? node("span", { class: "rca-note" }, "The " + (gap >= 0 ? "rise" : "fall") + " is broad: " + same + " of " + cities.length + " cities moved the same way.") : null);
  }

  function drawTop(r) {
    const gap = r.expected.gap;
    const saved = Object.fromEntries(r.levels.map((l) => [l.by, l.rows]));
    if (!gap || !saved.city) return null;
    const inside = node("div", {});
    const views = [["city", "City"], ["category", "Category"]].filter(([by]) => saved[by]);
    const tabs = views.map(([by, title]) => node("button", { type: "button", class: "chip", "data-top": by, onclick: () => pick(by) }, title));
    function pick(by) {
      tabs.forEach((t) => { const on = t.dataset.top === by; t.classList.toggle("on", on); t.setAttribute("aria-pressed", String(on)); });
      const same = saved[by].filter((x) => x.gap * gap > 0).sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap)).slice(0, SHOWN);
      const shown = same.reduce((t, x) => t + x.gap, 0);
      const rows = same.concat([{ rest: true, label: "Everything else", gap: gap - shown }]);
      inside.replaceChildren(table(rows, [
        [NAME[by], false, (x) => (x.rest ? node("b", {}, x.label) : [x.label, by === "city" && x.region ? node("small", {}, x.region) : null])],
        ["Gap vs expected", true, gapCell("gap", money)],
        ["Share of total gap", true, (x) => shareOf(x.gap, gap)],
        ["Flag", false, (x) => (x.rest ? "" : x.follow && r.expected.outside ? node("span", { class: "rca-mark", title: TERM.stands[2] }, "Stands out")
          : x.outside ? node("span", { class: "rca-mark quiet" }, "Outside its range") : "")],
      ], "Biggest contributors by " + NAME[by].toLowerCase()),
      node("p", { class: "rca-note" }, "Total " + signed(gap, money) + ". Everything else is the other places that moved either way."));
    }
    pick("city");
    return block("rca-top", "Biggest contributors",
      node("p", { class: "rca-note" }, "The " + SHOWN + " that moved most the same way as the total, from every region. Each rupee is counted once."),
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Contributors by" }, tabs), inside);
  }

  /* The likely reason for each city and variant: what to do, then every cause that was checked. */
  const STATE = { supported: "Supported", "ruled out": "Ruled out", "cannot check": "Cannot check" };
  function drawItem(i, first) {
    const kids = [
      node("p", { class: "rca-reason" }, minus(i.sentence)),
      node("dl", { class: "rca-do" }, node("dt", {}, "Do now"), node("dd", {}, i.action.now),
        i.action.next ? [node("dt", {}, "Stop it next time"), node("dd", {}, i.action.next)] : null),
      i.ladder.length ? [node("h3", {}, "Why, and why again"), node("ol", { class: "rca-ladder" }, i.ladder.map((s) => node("li", {}, node("b", {}, s.question), " " + minus(s.answer))))] : null,
      node("h3", {}, "What was checked"),
      node("div", { class: "rca-checks" }, table(i.causes, [
        ["Cause", false, (c) => [c.label, node("small", {}, c.side + " side")]],
        ["Result", false, (c) => node("span", { class: "rca-mark " + (c.state === "supported" ? "ok" : c.state === "cannot check" ? "quiet dashed" : "quiet"), title: RULE[c.key] || null, tabindex: RULE[c.key] ? "0" : null }, STATE[c.state])],
        ["Evidence", false, (c) => minus(c.text)],
      ], "Causes checked for " + i.label + " in " + i.city)),
      i.warehouses.length ? node("details", { class: "rca-wh" }, node("summary", {}, "Warehouses of " + i.city), table(i.warehouses, [
        ["Warehouse", false, (w) => w.warehouse], ["Received", true, (w) => inr.format(w.received)], ["Usual", true, (w) => inr.format(Math.round(w.usual))],
        ["Ordered", true, (w) => inr.format(w.ordered)], ["Latest short purchase orders (POs)", false, (w) => w.pos.join(", ") || "–"],
      ], "Warehouses of " + i.city), node("p", { class: "rca-note" }, "Units in the 14 days up to " + date(i.supply_until, true) + ". Usual is the 4 weeks before."
        + (i.warehouses.length > 1 ? " We cannot say which warehouse served the city." : ""))) : null,
      i.warehouse_note ? node("p", { class: "rca-note" }, i.warehouse_note) : null,
    ];
    return node("details", { class: "rca-item", open: first ? "" : null },
      node("summary", {}, node("span", { class: "rca-item-name" }, i.city + ", " + i.label, " ", lowVolume(i), node("small", {}, [i.size, i.platform].filter(Boolean).join(" · "))),
        node("span", { class: "rca-item-why" }, supported(i).map((x) => x.label).join(", ") || "Needs your input"),
        node("span", { class: "rca-item-gap " + side(i.gap) }, signed(i.gap, money))), ...kids.flat(2).filter(Boolean));
  }
  const supported = (i) => i.causes.filter((x) => x.state === "supported");
  const pts = (d) => (d > 0 ? "+" : d < 0 ? "−" : "") + dec.format(Math.abs(d)) + " pts";

  /* One finding for each cause seen in more than one item, with the items under it (client review C4).
     The items' gaps are their own, not the effect of the cause: nothing here says it caused the gap. */
  function drawGroups(why, r) {
    const groups = {};
    why.forEach((i) => supported(i).forEach((x) => { (groups[x.key] = groups[x.key] || { key: x.key, label: x.label, items: [] }).items.push(i); }));
    const list = Object.values(groups).sort((a, b) => b.items.length - a.items.length);
    const disc = (r.tree || []).find((b) => b.key === "discount");
    const across = (key) => (disc && disc.expected != null && disc.actual != null && (key === "offer" || key === "discount")
      ? " Across the case, discount went from " + pct(disc.expected) + " to " + pct(disc.actual) + " (" + pts(disc.actual - disc.expected) + ")." : "");
    if (!list.length) return node("p", { class: "rca-alert", "data-el": "rca-groups" }, "None of the causes we can check fits these items. They need your input.");
    return node("div", { class: "rca-groups", "data-el": "rca-groups" }, list.map((g) => {
      const sum = g.items.reduce((t, i) => t + i.gap, 0);
      return node("div", { class: "rca-group" },
        node("h3", {}, g.label, " ", node("span", { class: "rca-mark info", title: RULE[g.key] || null, tabindex: RULE[g.key] ? "0" : null }, "Seen in " + g.items.length + " of " + why.length + " items checked")),
        node("p", {}, "These items add up to " + signed(sum, money) + " of the gap. That is their own gap, not the effect of this cause." + across(g.key)),
        node("p", { class: "rca-note" }, g.items.map((i) => i.city + ", " + i.label).join(" · ")));
    }));
  }

  function drawWhy(why, r) {
    if (!why || !why.length) return null;
    const normal = r.verdict === "normal";
    const bare = why.filter((i) => !i.warehouses.length).length;
    return card("rca-why", "Why it happened, and what to do",
      normal ? node("p", { "data-el": "rca-why-normal" }, "The total is within the normal range. These items moved on their own and are small next to the total.") : null,
      node("p", { class: "rca-note" }, "The likely reasons from the numbers we have. They are not proof, so please confirm them. Point at a result to see its rule."),
      drawGroups(why, r),
      bare ? node("p", { class: "rca-note" }, bare + " of " + why.length + " items have no confirmed warehouse, so their supply cannot be checked.") : null,
      node("p", { class: "rca-note" }, "Competitor offers, ads and search rank cannot be checked for any item, because that data is not loaded."),
      node("h3", {}, "Each item checked"),
      why.map((i, n) => drawItem(i, n === 0 && !normal)));
  }

  // ---------- following the case up ----------
  /* Status, the real cause, who does what by when, and notes. Saving one part keeps what is typed in the others. */
  const KIND = { cause: "Real cause", note: "Note", log: "" };
  function drawFollow(c, f, keep) {
    const base = "/rca/cases/" + c.id;
    const msg = node("p", { class: "rca-warn", role: "alert", "data-el": "rca-follow-msg", hidden: "" });
    let box = null;
    const say = (text) => { msg.textContent = text; msg.hidden = !text; };
    /* used: the inputs this button sends, which start empty again. */
    const change = (send, used) => async (e) => {
      const control = e.currentTarget, t = token;
      control.disabled = true; say("");
      try {
        const fresh = await send();
        if (t !== token) return;
        const typed = {};
        box.querySelectorAll("input[id], textarea[id]").forEach((i) => { if (!(used || []).includes(i.id)) typed[i.id] = i.value; });
        c.status = fresh.status;
        const mark = root.querySelector('[data-el="rca-status"]');
        mark.textContent = STATUS[fresh.status]; mark.classList.toggle("quiet", fresh.status === "closed"); mark.classList.toggle("info", fresh.status !== "closed");
        const next = drawFollow(c, fresh, typed);
        box.replaceWith(next); next.querySelector("h2").focus({ preventScroll: true });
        badge();
      } catch (err) {
        control.disabled = false;
        if (control.type === "checkbox") control.checked = !control.checked;
        say(plain(err));
      }
    };
    const field = (id, label, tag, props) => {
      const input = node(tag, Object.assign({ id: id }, props));
      if (keep && keep[id] != null) input.value = keep[id];
      return node("label", { class: "rca-field" }, label, input);
    };
    const value = (id) => $(id).value;
    const status = Object.entries(STATUS).map(([key, name]) => node("button", { type: "button", class: "chip" + (f.status === key ? " on" : ""), "data-status": key,
      "aria-pressed": String(f.status === key), onclick: change(() => api.post(base + "/status", { to: key, was: f.status })) }, name));

    const rise = !!(c.result && c.result.expected.gap > 0);
    const verdict = [["useful", "Yes, it helped"], ["wrong", "No, it was wrong"], ["none", "There was no likely reason"]].map(([v, text]) =>
      node("label", { class: "rca-pick" }, node("input", { type: "radio", name: "rca-verdict", value: v }), text));
    const saveCause = change(() => {
      const picked = box.querySelector('input[name="rca-verdict"]:checked');
      if (!picked) throw new Error("Pick if the likely reason was right.");
      return api.post(base + "/notes", { kind: "cause", text: value("rca-cause"), verdict: picked.value });
    }, ["rca-cause"]);

    const recheck = (a) => {
      const r = a.recheck;
      const again = node("button", { type: "button", class: "rca-link", "aria-label": (r ? "Recheck again: " : "Recheck: ") + a.action, onclick: change(() => api.post(base + "/actions/" + a.id + "/recheck", {})) }, r ? "Recheck again" : "Recheck");
      if (!r) return again;
      const said = rise ? { "back in range": "Rise did not hold", "still out": "Rise held", "out the other way": "Now below expected" }[r.result] : null;
      return [node("span", { class: "rca-mark" + (r.result === "back in range" ? " quiet" : "") }, said || r.result[0].toUpperCase() + r.result.slice(1)),
        node("small", {}, range(r.from, r.to) + ": " + signed(r.change_pct, pct) + " against expected" + ((r.still || []).length ? ". Still out: " + r.still.join(", ") : "")), again];
    };
    const actions = f.actions.length ? node("div", { "data-el": "rca-actions" }, table(f.actions, [
      ["Action", false, (a) => node("td", { class: "rca-wrap" }, a.action)], ["Owner", false, (a) => a.owner], ["Due", false, (a) => date(a.due, true)],
      ["Done", false, (a) => {
        const tick = node("input", { type: "checkbox", "aria-label": "Done: " + a.action, checked: a.done ? "" : null });
        tick.addEventListener("change", change(() => api.post(base + "/actions/" + a.id, { done: tick.checked })));
        return node("label", { class: "rca-pick" }, tick);
      }],
      ["Did it work?", false, recheck],
      ["Actions", false, (a) => node("button", { type: "button", class: "rca-link", "aria-label": "Remove: " + a.action, onclick: change(() => api.del(base + "/actions/" + a.id)) }, "Remove")],
    ], "Actions")) : node("p", { class: "rca-note" }, "No action yet.");
    const first = !f.actions.length && c.result && (c.result.why || []).find((w) => w.likely);     // suggest the first real action
    /* A rise that came with a bigger offer: ask if the discount paid off (client review C5). */
    const disc = c.result && (c.result.tree || []).find((b) => b.key === "discount");
    const offerLed = rise && (c.result.why || []).some((i) => supported(i).some((x) => x.key === "offer"));
    const suggest = offerLed ? "Review whether the higher discount paid off" + (disc && disc.expected != null ? ": it went from " + pct(disc.expected) + " to " + pct(disc.actual) : "")
      + ". Check stock cover in the cities with the biggest unit increases." : first ? first.action.now : null;
    /* A normal case with nothing unusual closes in one step, with a short note (client review L3). */
    const quiet = c.result && c.result.verdict === "normal" && !(c.result.movers.city || []).length && !(c.result.movers.variant || []).length && f.status !== "closed";
    const closeNormal = change(async () => {
      await api.post(base + "/notes", { kind: "cause", text: "Normal. " + (value("rca-normal-note") || "Nothing unusual found."), verdict: "none" });
      return api.post(base + "/status", { to: "closed", was: f.status });
    }, ["rca-normal-note"]);

    const history = f.notes.length ? node("ul", { class: "rca-notes" }, f.notes.map((n) => node("li", {},
      node("span", {}, KIND[n.kind] ? node("b", {}, KIND[n.kind] + ". ") : null, n.text),
      node("small", {}, n.who + ", " + when(n.at) + (n.verdict === "none" ? ". There was no likely reason." : n.verdict ? ". The likely reason was " + n.verdict + "." : ""))))) : node("p", { class: "rca-note" }, "Nothing written yet.");

    box = card("rca-follow", "Follow up",
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Status of this case" }, status), msg,
      quiet ? node("div", { class: "rca-alert", "data-el": "rca-close-normal" }, node("h3", {}, "Nothing unusual here"),
        node("p", { class: "rca-note" }, "The total is within the normal range and no city or variant moved on its own."),
        node("div", { class: "rca-form" }, field("rca-normal-note", "Closing note (optional)", "input", { type: "text", maxlength: "300", class: "wide" }),
          node("button", { type: "button", class: "rca-btn", onclick: closeNormal }, "Close as normal"))) : null,
      node("h3", {}, "Actions"), actions,
      node("div", { class: "rca-form" }, field("rca-action", "Action", "input", { type: "text", maxlength: "300", class: "wide", value: suggest }),
        field("rca-owner", "Owner", "input", { type: "text", maxlength: "60", placeholder: "For example, Category team" }), field("rca-due", "Due date", "input", { type: "date", min: c.to }),
        node("button", { type: "button", class: "rca-btn", onclick: change(() => api.post(base + "/actions", { action: value("rca-action"), owner: value("rca-owner"), due: value("rca-due") }), ["rca-action", "rca-owner", "rca-due"]) }, "Add action")),
      node("p", { class: "rca-note" }, rise ? "Recheck looks at the first full week after the due date and says whether the rise held, and what discount and availability did."
        : "Recheck looks at the first full week after the due date and says if sales are back in the normal range."),
      node("h3", {}, "Real cause ", info("cause")),
      f.cause ? node("p", { "data-el": "rca-cause-saved" }, f.cause.text) : node("p", { class: "rca-note" }, "Not saved yet. A case needs one before it can be closed."),
      node("div", { class: "rca-form" }, field("rca-cause", f.cause ? "Change it to" : "What really happened", "textarea", { rows: "2", maxlength: "1000", class: "wide" }),
        node("fieldset", { class: "rca-picks" }, node("legend", {}, "Was the likely reason right?"), verdict),
        node("button", { type: "button", class: "rca-btn", onclick: saveCause }, "Save real cause")),
      node("h3", {}, "Notes and history"),
      node("div", { class: "rca-form" }, field("rca-note", "Add a note", "textarea", { rows: "2", maxlength: "1000", class: "wide" }),
        node("button", { type: "button", class: "rca-btn", onclick: change(() => api.post(base + "/notes", { kind: "note", text: value("rca-note") }), ["rca-note"]) }, "Add note")),
      history);
    box.querySelector("h2").tabIndex = -1;
    return box;
  }

  function drawMovers(movers) {
    const list = (by) => node("div", {}, node("h4", {}, by === "city" ? "Cities" : "Variants"),
      movers[by].length ? table(movers[by], [
        [NAME[by], false, by === "variant" ? variantName : (r) => r.label],
        ["Gap vs expected", true, gapCell("gap", money)], ["Change vs expected", true, (r) => signed(r.change_pct, pct)],
      ], by === "city" ? "Cities that moved unusually" : "Variants that moved unusually") : node("p", { class: "rca-note" }, "None."));
    return block("rca-movers", ["Moved unusually ", info("unusual")],
      node("p", { class: "rca-note" }, "Cities and variants outside their own normal range. They can hide behind a total that looks fine."),
      node("div", { class: "rca-two" }, list("city"), list("variant")));
  }

  function drawWhere(c) {
    const saved = Object.fromEntries(c.result.levels.map((l) => [l.by, l.rows]));
    saved.day = c.result.days;
    const inside = node("div", { "aria-live": "polite" });
    const tabs = LEVELS.map(([by, title]) => node("button", { type: "button", class: "chip", "data-by": by, onclick: () => pick(by) }, title));
    const first = c.result.levels.find((l) => l.found);
    const total = c.result.expected.gap;
    let asked = 0, flipped = false;
    /* Biggest moves the way the case went come first: gains for a rise, falls for a fall (client review C8). */
    const ordered = (by, rows) => (by === "day" ? rows : rows.slice().sort((a, b) => (flipped ? -1 : 1) * ((total >= 0 ? b.gap - a.gap : a.gap - b.gap))));
    const flip = node("button", { type: "button", class: "chip", "aria-pressed": "false", onclick: () => { flipped = !flipped; flip.setAttribute("aria-pressed", String(flipped)); flip.classList.toggle("on", flipped); redraw(); } }, "Reverse order");
    let redraw = () => {};

    function pick(by) {
      asked++;
      mark(by);
      show(by, saved[by], []);
    }
    function mark(by) { tabs.forEach((t) => { const on = t.dataset.by === by; t.classList.toggle("on", on); t.setAttribute("aria-pressed", String(on)); }); }

    async function open(by, row, trail) {
      const mine = ++asked, next = NEXT[by];
      const step = by === "variant" ? { platform: row.platform, product: row.product } : { [by]: row.label };
      const path = trail.concat([{ label: row.label, step: step }]);
      inside.replaceChildren(node("p", { class: "rca-note" }, "Loading " + NAME[next].toLowerCase() + " inside " + row.label + "…"));
      try {
        const lv = await api.post("/rca/cases/" + c.id + "/drill", { by: next, within: Object.assign({}, ...path.map((p) => p.step)) });
        if (mine === asked) { mark(next); show(next, lv.rows, path); }
      } catch (err) {
        if (mine === asked) inside.replaceChildren(node("p", { class: "rca-warn", role: "alert" }, plain(err)), node("button", { type: "button", class: "rca-link", onclick: () => pick(by) }, "Back to " + NAME[by].toLowerCase()));
      }
    }

    function show(by, given, trail) {
      redraw = () => show(by, given, trail);
      const rows = ordered(by, given);
      const used = new Set(trail.flatMap((p) => Object.keys(p.step)));
      const more = by !== "day" && !used.has(NEXT[by] === "variant" ? "product" : NEXT[by]);
      const name = (r) => (by === "day" ? date(r.day, true) : [more
        ? node("button", { type: "button", class: "rca-link", "aria-label": "Open " + r.label + " by " + NAME[NEXT[by]].toLowerCase(), onclick: () => open(by, r, trail) }, r.label) : r.label,
        by === "variant" ? variantName(r)[1] : null]);
      const cols = [[NAME[by], false, name],
        ["Expected", true, (r) => money(r.expected)], ["Actual", true, (r) => money(r.actual)],
        ["Gap vs expected", true, gapCell("gap", money)], ["Change vs expected", true, (r) => signed(r.change_pct, pct)]];
      if (by !== "day") cols.push(["Share of total gap", true, (r) => shareOf(r.gap, total)]);
      cols.push(["Flag", false, (r) => (r.follow && c.result.expected.outside && r.gap * c.result.expected.gap > 0 && !trail.length ? node("span", { class: "rca-mark" }, "Stands out")
        : r.outside ? node("span", { class: "rca-mark quiet" }, "Outside its range") : "")]);
      const draw = (all) => {
        const part = all || by === "day" ? rows : rows.slice(0, SHOWN);
        inside.replaceChildren(
          trail.length ? node("p", { class: "rca-crumb" }, "Inside " + trail.map((p) => p.label).join(", ") + ". ", node("button", { type: "button", class: "rca-link", onclick: () => pick(by) }, "Show all")) : "",
          rows.length ? table(part, cols, NAME[by] + " by gap") : node("p", { class: "rca-note" }, "No sales here."),
          part.length < rows.length ? node("button", { type: "button", class: "rca-btn", onclick: () => draw(true) }, "Show all " + rows.length) : "");
      };
      draw(false);
    }
    pick(first ? first.by : "day");
    return block("rca-where", "Every level",
      node("p", { class: "rca-note" }, "Days are in date order. Other levels start with the biggest " + (total >= 0 ? "gains, as sales rose" : "falls, as sales fell")
        + ". Click a name to look inside it. Share is the item's gap over the case's whole gap ", info("share"), "."),
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Level" }, tabs, flip), inside);
  }

  function drawHow(r) {
    const l = r.limits;
    return card("rca-how", "How this was worked out", node("ul", { class: "rca-how" }, [
      "Expected sales follow the trend of these earlier periods: " + r.windows.map((w) => range(w.from, w.to)).join(", ") + ".",
      "The normal range is " + l.spreads + " times the usual swing, and at least " + Math.round(100 * l.sales_floor) + "% each side.",
      (r.events || []).length ? "Marked events near these dates: " + r.events.map((e) => e.name + " (" + range(e.from, e.to) + ")").join(", ") + ". Earlier periods with one were not compared with." : null,
      "A place or product stands out when it has at least " + l.min_share + "% of the gap, " + l.min_weight + " times its fair share, an own change of " + l.min_change + "% or more, and at least " + l.min_units + " units.",
      "The reasons are likely ones. They come from comparing the numbers and do not prove why.",
    ].filter(Boolean).map((t) => node("li", {}, t))));
  }

  /* The case's steps (28 Dec 2026), as a bar that stays at the top while you scroll (layout A, 30 Dec 2026).
     Each step names its section and says how far it has got. A done step ticks, the line joins them one by one.
     Why is done only when a reason is supported or the real cause is saved (client review C11). Click a step to go to it. */
  const reduced = () => !!(window.HUFTLook && window.HUFTLook.reduced());
  function drawSteps(c) {
    const r = c.result, f = c.follow || {};
    const groups = r && r.why ? new Set(r.why.flatMap((i) => supported(i).map((x) => x.key))).size : 0;
    const acts = (f.actions || []).length;
    const steps = [
      ["Summary", "rca-head", true, "Done"],
      ["What moved", "rca-tree", !!r, r ? "Done" : "Not run"],
      ["Where", "rca-place", !!r, r ? "Done" : "Not run"],
      ["Why", "rca-why", groups > 0 || !!f.cause, f.cause ? "Real cause saved" : groups ? groups + " likely reason" + (groups === 1 ? "" : "s") : r && r.why && r.why.length ? "Unresolved" : "Nothing to explain"],
      ["Follow up", "rca-follow", acts > 0 || c.status === "closed", c.status === "closed" ? "Closed" : acts ? acts + " action" + (acts === 1 ? "" : "s") : "No action yet"]];
    let last = 0;
    steps.forEach((x, i) => { if (x[2]) last = i; });
    const go = (el) => (e) => { e.preventDefault(); const t = root.querySelector('[data-el="' + el + '"]'); if (t) t.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" }); };
    const tick = () => { const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path"); path.setAttribute("d", "M5 12.5l4.5 4.5L19 7"); path.setAttribute("pathLength", "1"); svg.append(path); return svg; };
    const list = node("ol", { class: "rca-steps" + (reduced() ? "" : " go"), "aria-label": "Case steps", "data-el": "rca-steps",
      style: "--fill:" + (last / (steps.length - 1)).toFixed(3) },
      steps.map(([label, el, done, note], i) => node("li", { class: "rca-step " + (done ? "is-done" : "is-skip"), style: "--i:" + i },
        node("button", { type: "button", class: "rca-step-btn", onclick: go(el), "aria-label": label + ", " + note },
          node("span", { class: "rca-step-dot" }, done ? tick() : null), node("span", { class: "rca-step-name" }, label), node("small", {}, note)))));
    return node("nav", { class: "rca-stepbar", "aria-label": "Sections of this case" }, list);
  }

  function drawCase(c) {
    const follow = drawFollow(c, c.follow);
    const head = drawHead(c);
    const steps = drawSteps(c);
    if (!c.result) return [head, follow];
    /* Layout A (30 Dec 2026): one order for every case, normal or not: Summary, What moved, Where, Why, Follow up. */
    const r = c.result;
    const place = card("rca-place", "Where it happened",
      node("p", { class: "rca-note" }, "The biggest places first, then the pairs to act on, every level, and what moved on its own."),
      drawSpread(r),
      [drawTop(r), drawShort(r.short_list, r.expected.gap), drawWhere(c), drawMovers(r.movers)].filter(Boolean));
    return [head, drawHelp("case"), steps, drawTree(r.tree), place, drawWhy(r.why, r), follow, drawHow(r), drawGlossary()].filter(Boolean);
  }

  // ---------- what the address asks for ----------
  /* The cards come in one after another, 60 ms apart, once per load. */
  const put = (els, arrive) => {
    root.classList.toggle("rca-in", !!arrive && !reduced());
    els.forEach((e, i) => { if (e && e.style) e.style.setProperty("--i", String(i)); });
    root.replaceChildren(...els);
  };
  /* While a case or the list loads: grey boxes in the shape of what comes. */
  function skeleton(isCase) {
    const sk = (w, h) => node("span", { class: "sk sk-line", style: "width:" + w + "%" + (h ? ";height:" + h + "px" : "") });
    const rows = (n) => node("div", { class: "rca-skel-card", style: "gap:10px" }, Array.from({ length: n }, (_, i) => sk(i % 3 === 0 ? 92 : i % 3 === 1 ? 80 : 86)));
    const box = (title, kids) => node("section", { class: "rca-card rca-skel-card", "aria-hidden": "true" }, title ? node("h2", {}, title) : null, ...kids);
    if (!isCase) return [box("Cases", [sk(30, 26), rows(6)]), box("Automatic alerts", [sk(85), sk(60), sk(18, 34)])];
    return [box(null, [sk(12), sk(45, 22), sk(60), node("div", { style: "display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px" }, [0, 1, 2, 3].map(() => sk(90, 40))),
      node("div", { style: "display:flex;justify-content:space-between;padding:0 4px" }, [0, 1, 2, 3, 4].map(() => node("span", { class: "sk", style: "width:28px;height:28px;border-radius:50%" })))]),
      box("What moved", [sk(70), rows(7)])];
  }
  const mayOpen = () => { const me = api.me(); return !!me && me.pages.includes("rca"); };

  async function render() {
    if (location.hash.split("/")[0] !== "#rca") return;
    const t = ++token, id = location.hash.split("/")[1];
    await api.ready();
    if (t !== token) return;
    if (!mayOpen()) { put([card("rca-list", "RCA", node("p", { class: "rca-note" }, "Your account does not have the RCA page. Ask an admin to switch it on."))]); return; }
    put(skeleton(!!id));
    root.setAttribute("aria-busy", "true");
    try {
      const got = id ? drawCase(await api.get("/rca/cases/" + encodeURIComponent(id))) : drawList(...(await Promise.all([api.get("/rca/cases").then((d) => d.cases), api.get("/rca/alerts")])));
      if (t === token) { put(got, true); root.removeAttribute("aria-busy"); }
    } catch (err) {
      root.removeAttribute("aria-busy");
      if (t === token) put([card("rca-list", "RCA", node("p", { class: "rca-warn", role: "alert" }, plain(err)),
        node("button", { type: "button", class: "rca-btn", onclick: render }, "Try again"), " ", id ? node("a", { class: "rca-link", href: "#rca" }, "All cases") : null)]);
    }
  }

  // ---------- the number of open cases in the sidebar ----------
  let badgeAsk = 0;
  async function badge() {
    if (!mayOpen()) return;
    const mine = ++badgeAsk;
    try {
      const n = (await api.get("/rca/unread")).open;
      if (mine !== badgeAsk) return;
      $("rca-badge").hidden = !n; $("rca-badge-n").textContent = n > 99 ? "99+" : String(n);
    } catch (err) { /* the badge is only a hint, the page itself reports problems */ }
  }

  // ---------- Investigate on Home and Trends ----------
  STARTS.forEach((id) => $(id).addEventListener("click", async () => {
    const start = $(id), startMsg = $(id + "-msg"), view = window.HUFT_STATE && window.HUFT_STATE.view;
    if (!view || !view.body) return;
    start.disabled = true; start.textContent = "Investigating…"; startMsg.textContent = "";
    try {
      location.hash = "rca/" + (await api.post("/rca/cases", view.body)).id;
    } catch (err) { startMsg.textContent = plain(err); } finally { start.disabled = false; start.textContent = "Investigate net sales"; }
  }));
  function access() {
    const on = mayOpen();
    STARTS.forEach((id) => { $(id).hidden = !on; });
    if (!on) $("rca-badge").hidden = true;
    document.querySelector('#side-nav a[data-page="rca"]').hidden = !on;
    window.dispatchEvent(new Event("resize"));      // the menu marker moves to its link's new place
  }
  document.addEventListener("huft:signedin", () => { access(); badge(); render(); });
  window.addEventListener("hashchange", () => { badge(); render(); });
  access();
  badge();
  render();
})();
