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
  const STATUS = { open: "Open", review: "In review", closed: "Closed" };
  let token = 0;

  // ---------- small helpers ----------
  const inr = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const dec = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const money = (v) => (v == null ? "–" : (v < 0 ? "−" : "") + "₹" + inr.format(Math.abs(Math.round(v))));
  const signed = (v, f) => (v == null ? "–" : (v > 0 ? "+" : "") + f(v));
  const pct = (v) => (v == null ? "–" : (v < 0 ? "−" : "") + dec.format(Math.abs(v)) + "%");
  const date = (iso, year) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", Object.assign({ day: "numeric", month: "short" }, year ? { year: "numeric" } : {}));
  const range = (a, b) => (a === b ? date(a, true) : date(a) + " to " + date(b, true));
  const when = (s) => new Date(s * 1000).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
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

  /* cols: [title, isNumber, draw(row)] */
  function table(rows, cols, caption) {
    return node("div", { class: "rca-scroll", tabindex: "0", role: "region", "aria-label": caption },
      node("table", { class: "rca-table" },
        node("caption", { class: "sr-only" }, caption),
        node("thead", {}, node("tr", {}, cols.map((c) => node("th", { scope: "col", class: c[1] ? "n" : null }, c[0])))),
        node("tbody", {}, rows.map((r) => node("tr", {}, cols.map((c) => {
          const v = c[2](r);
          return v instanceof HTMLTableCellElement ? v : node("td", { class: c[1] ? "n" : null }, v);
        }))))));
  }
  const gapCell = (key, f) => (r) => node("td", { class: "n " + side(r[key]) }, signed(r[key], f));
  const variantName = (r) => [r.label, node("small", {}, [r.size, r.platform].filter(Boolean).join(" · "))];

  // ---------- the list ----------
  function drawList(cases, alerts) {
    return drawCases(cases).concat(drawAlerts(alerts));
  }

  /* Automatic alerts: on or off, the last week checked and the marked events. Only admins can change them. */
  function drawAlerts(a) {
    const admin = (api.me() || {}).role === "admin";
    const msg = node("p", { class: "rca-warn", role: "alert", "data-el": "rca-alerts-msg", hidden: "" });
    let box = null;
    const change = (send) => async (e) => {
      const button = e.currentTarget;
      button.disabled = true; msg.hidden = true;
      try { const fresh = drawAlerts(await send()); box.replaceWith(fresh); fresh.querySelector("h2").focus(); }
      catch (err) { msg.textContent = plain(err); msg.hidden = false; button.disabled = false; }
    };
    const week = (iso) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + 6); return range(iso, d.toISOString().slice(0, 10)); };
    const input = (id, label, type) => node("label", { class: "rca-field" }, label, node("input", { id: id, type: type, maxlength: type === "text" ? "80" : null }));
    const value = (id) => $(id).value;
    const events = a.events.length ? table(a.events, [
      ["Event", false, (e) => e.name], ["Dates", false, (e) => range(e.from, e.to)], ["Added by", false, (e) => e.added_by],
      ...(admin ? [["", false, (e) => node("button", { type: "button", class: "rca-link", "aria-label": "Remove " + e.name, onclick: change(() => api.del("/rca/events/" + e.id)) }, "Remove")]] : []),
    ], "Marked events") : node("p", { class: "rca-note" }, "No events marked yet.");
    box = card("rca-alerts", "Automatic alerts",
      node("p", { class: "rca-note" }, node("b", {}, "Automatic alerts are " + (a.on ? "on. " : "off. ")),
        "When on, each data run checks the newest full week, in total and for each platform. A case starts by itself when sales or orders are more than "
        + a.floor_pct + "% away from the trend, or when price or discount moves more than usual. A platform whose sales swing a lot gets a wider range."),
      a.last ? node("p", { class: "rca-note" }, "Last week checked: " + week(a.last.week) + ". ",
        a.last.case_id ? node("a", { class: "rca-link", href: "#rca/" + a.last.case_id }, "It started a case.") : "Everything was normal.") : null,
      a.problem_at ? node("p", { class: "rca-warn" }, "The check could not run on " + when(a.problem_at) + ". The next data run tries again.") : null,
      msg,
      admin ? node("button", { type: "button", class: "rca-btn rca-gap", "data-el": "rca-alerts-switch", onclick: change(() => api.post("/rca/alerts", { on: !a.on })) }, a.on ? "Turn alerts off" : "Turn alerts on") : null,
      node("h3", {}, "Marked events"),
      node("p", { class: "rca-note" }, "Sales and festivals such as Diwali. No case compares with a period that has one, and a week with one only gets a quiet case."),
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
    const result = (c) => (c.state === "failed" ? node("span", { class: "rca-mark quiet" }, "Could not run")
      : c.outside ? node("span", { class: "rca-mark" }, "Outside normal range")
      : c.origin === "auto" ? node("span", { class: "rca-mark" }, "Total normal, a part is not") : node("span", { class: "rca-mark quiet" }, "Normal"));
    let show = "all";
    const rows = node("div", {});
    const chips = [["all", "All"], ...Object.entries(STATUS)].map(([key, name]) => node("button", { type: "button", class: "chip", "data-show": key, onclick: () => pick(key) },
      name + " " + (key === "all" ? cases.length : cases.filter((c) => c.status === key).length)));
    const cols = [
      ["Case", false, (c) => node("a", { class: "rca-link", href: "#rca/" + c.id }, c.title)],
      ["Dates", false, (c) => range(c.from, c.to)],
      ["Gap", true, gapCell("gap", money)],
      ["Change", true, gapCell("change_pct", pct)],
      ["Result", false, (c) => [result(c), c.muted ? node("span", { class: "rca-mark quiet" }, "Marked event") : null]],
      ["Status", false, (c) => node("span", { class: "rca-mark" + (c.status === "open" ? "" : " quiet") }, STATUS[c.status])],
      ["Next action", false, (c) => (c.owner ? [c.owner, node("small", {}, "due " + date(c.due))] : "–")],
      ["Started by", false, (c) => [c.started_by, node("small", {}, when(c.created_at))]],
    ];
    function pick(key) {
      show = key;
      chips.forEach((b) => { const on = b.dataset.show === show; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      const picked = show === "all" ? cases : cases.filter((c) => c.status === show);
      rows.replaceChildren(picked.length ? table(picked, cols, "RCA cases") : node("p", { class: "rca-note" }, "No cases here."));
    }
    pick("all");
    return [card("rca-list", "Cases", node("div", { class: "rca-tabs", role: "group", "aria-label": "Status" }, chips), rows)];
  }

  // ---------- one case ----------
  /* What the weekly check found, one line for each box outside its range. */
  function drawAlert(c) {
    if (!c.alert) return null;
    const show = (a, v) => (a.unit === "%" ? pct(v) : a.box === "orders" ? inr.format(Math.round(v)) : money(v));
    const name = (a) => a.scope + " " + (a.unit === "INR per unit" ? a.label : a.label.toLowerCase());
    const events = c.muted && c.result ? c.result.events.filter((e) => e.from <= c.to && e.to >= c.from).map((e) => e.name) : [];
    return node("div", { class: "rca-alert", "data-el": "rca-alert" }, node("h3", {}, "What started this case"),
      node("ul", { class: "rca-how" }, c.alert.map((a) => node("li", {}, name(a) + " " + show(a, a.actual) + ", normal range " + show(a, a.low) + " to " + show(a, a.high)))),
      c.muted ? node("p", { class: "rca-note" }, "This week has a marked event" + (events.length ? " (" + events.join(", ") + ")" : "") + ", so a change is expected.") : null);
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
        node("div", {}, node("h2", {}, c.title, " ", node("span", { class: "rca-mark" + (c.status === "open" ? "" : " quiet"), "data-el": "rca-status" }, STATUS[c.status])),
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
      e ? node("dl", { class: "rca-facts" }, [
        ["Expected", money(e.expected)], ["Actual", money(e.actual)],
        ["Gap", node("span", { class: side(e.gap) }, signed(e.gap, money)), pct(e.change_pct) + " of expected"],
        ["Normal range", money(e.low) + " to " + money(e.high), null, "small"],
      ].map((f) => node("div", {}, node("dt", {}, f[0]), node("dd", { class: f[3] }, f[1], f[2] ? node("small", {}, f[2]) : null)))) : null);
  }

  function drawTree(tree) {
    const val = (b, v) => (v == null ? "–" : b.unit === "%" ? pct(v) : b.key === "orders" ? inr.format(Math.round(v))
      : b.key === "atq" ? dec.format(v) : money(v));
    return card("rca-tree", "What moved",
      node("p", { class: "rca-note" }, "How each part changed net sales. Orders and average order quantity can offset each other, so read them together."),
      table(tree, [
        ["Part", false, (b) => node("td", { class: "rca-in" + DEPTH[b.key] }, b.label, b.unit && b.key !== "net" ? node("small", {}, b.key === "discount" ? "% of MRP" : b.unit) : null)],
        ["Expected", true, (b) => val(b, b.expected)],
        ["Actual", true, (b) => val(b, b.actual)],
        ["Effect on net sales", true, (b) => ("effect" in b ? node("td", { class: "n " + side(b.effect) }, signed(b.effect, money)) : "–")],
        ["As % of expected sales", true, gapCell("effect_pct", pct)],
        ["", false, (b) => (b.outside ? node("span", { class: "rca-mark" }, "Outside normal range") : "")],
      ], "What moved"),
      node("p", { class: "rca-note" }, "The effect of discount is shown only as a %."));
  }

  function drawShort(short, gap) {
    if (!short.rows.length) return null;
    return card("rca-short", "Act on",
      node("p", { class: "rca-note" }, short.why === "found" ? "The biggest city and variant pairs in the places and products that stand out."
        : "Nothing stands out, so these are only the biggest gaps. They are not the reason.",
        " Together they are " + money(short.gap) + " of the " + money(gap) + " gap."),
      table(short.rows, [
        ["City", false, (r) => r.city], ["Variant", false, variantName],
        ["Expected", true, (r) => money(r.expected)], ["Actual", true, (r) => money(r.actual)], ["Gap", true, gapCell("gap", money)],
      ], "City and variant pairs to act on"));
  }

  /* The likely reason for each city and variant: what to do, then every cause that was checked. */
  const STATE = { supported: "Supported", "ruled out": "Ruled out", "cannot check": "Cannot check" };
  function drawItem(i, first) {
    const kids = [
      node("p", { class: "rca-reason" }, i.sentence),
      node("dl", { class: "rca-do" }, node("dt", {}, "Do now"), node("dd", {}, i.action.now),
        i.action.next ? [node("dt", {}, "Stop it next time"), node("dd", {}, i.action.next)] : null),
      i.ladder.length ? [node("h3", {}, "Why, and why again"), node("ol", { class: "rca-ladder" }, i.ladder.map((s) => node("li", {}, node("b", {}, s.question), " " + s.answer)))] : null,
      node("h3", {}, "What was checked"),
      node("div", { class: "rca-checks" }, table(i.causes, [
        ["Cause", false, (c) => [c.label, node("small", {}, c.side + " side")]],
        ["Result", false, (c) => node("span", { class: "rca-mark" + (c.state === "supported" ? "" : " quiet") }, STATE[c.state])],
        ["Evidence", false, (c) => c.text],
      ], "Causes checked for " + i.label + " in " + i.city)),
      node("h3", {}, "Warehouses of " + i.city),
      i.warehouses.length ? [table(i.warehouses, [
        ["Warehouse", false, (w) => w.warehouse], ["Received", true, (w) => inr.format(w.received)], ["Usual", true, (w) => inr.format(Math.round(w.usual))],
        ["Ordered", true, (w) => inr.format(w.ordered)], ["Latest short POs", false, (w) => w.pos.join(", ") || "–"],
      ], "Warehouses of " + i.city), node("p", { class: "rca-note" }, "Units in the 14 days up to " + date(i.supply_until, true) + ". Usual is the 4 weeks before."
        + (i.warehouses.length > 1 ? " We cannot say which warehouse served the city." : ""))] : null,
      i.warehouse_note ? node("p", { class: "rca-note" }, i.warehouse_note) : null,
    ];
    return node("details", { class: "rca-item", open: first ? "" : null },
      node("summary", {}, node("span", { class: "rca-item-name" }, i.city + ", " + i.label, node("small", {}, [i.size, i.platform].filter(Boolean).join(" · "))),
        node("span", { class: "rca-item-why" }, i.likely ? i.likely.label : "Needs your input"),
        node("span", { class: "rca-item-gap " + side(i.gap) }, signed(i.gap, money))), ...kids.flat(2).filter(Boolean));
  }
  function drawWhy(why) {
    if (!why || !why.length) return null;
    return card("rca-why", "Why it happened, and what to do",
      node("p", { class: "rca-note" }, "The likely reason from the numbers we have. It is not proof, so please confirm it."), why.map((i, n) => drawItem(i, n === 0)));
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
        mark.textContent = STATUS[fresh.status]; mark.classList.toggle("quiet", fresh.status !== "open");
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

    const verdict = [["useful", "Yes, it helped"], ["wrong", "No, it was wrong"]].map(([v, text]) =>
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
      return [node("span", { class: "rca-mark" + (r.result === "back in range" ? " quiet" : "") }, r.result[0].toUpperCase() + r.result.slice(1)),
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
      ["", false, (a) => node("button", { type: "button", class: "rca-link", "aria-label": "Remove: " + a.action, onclick: change(() => api.del(base + "/actions/" + a.id)) }, "Remove")],
    ], "Actions")) : node("p", { class: "rca-note" }, "No action yet.");
    const first = !f.actions.length && c.result && (c.result.why || []).find((w) => w.likely);     // suggest the first real action

    const history = f.notes.length ? node("ul", { class: "rca-notes" }, f.notes.map((n) => node("li", {},
      node("span", {}, KIND[n.kind] ? node("b", {}, KIND[n.kind] + ". ") : null, n.text),
      node("small", {}, n.who + ", " + when(n.at) + (n.verdict ? ". The likely reason was " + n.verdict + "." : ""))))) : node("p", { class: "rca-note" }, "Nothing written yet.");

    box = card("rca-follow", "Follow up",
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Status of this case" }, status), msg,
      node("h3", {}, "Actions"), actions,
      node("div", { class: "rca-form" }, field("rca-action", "Action", "input", { type: "text", maxlength: "300", class: "wide", value: first ? first.action.now : null }),
        field("rca-owner", "Owner", "input", { type: "text", maxlength: "60" }), field("rca-due", "Due date", "input", { type: "date", min: c.to }),
        node("button", { type: "button", class: "rca-btn", onclick: change(() => api.post(base + "/actions", { action: value("rca-action"), owner: value("rca-owner"), due: value("rca-due") }), ["rca-action", "rca-owner", "rca-due"]) }, "Add action")),
      node("p", { class: "rca-note" }, "Recheck looks at the first full week after the due date and says if sales are back in the normal range."),
      node("h3", {}, "Real cause"),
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
    const list = (by) => node("div", {}, node("h3", {}, by === "city" ? "Cities" : "Variants"),
      movers[by].length ? table(movers[by], [
        [NAME[by], false, by === "variant" ? variantName : (r) => r.label],
        ["Gap", true, gapCell("gap", money)], ["Own change", true, (r) => signed(r.change_pct, pct)],
      ], by === "city" ? "Cities that moved unusually" : "Variants that moved unusually") : node("p", { class: "rca-note" }, "None."));
    return card("rca-movers", "Moved unusually",
      node("p", { class: "rca-note" }, "Cities and variants outside their own normal range. They can hide behind a total that looks fine."),
      node("div", { class: "rca-two" }, list("city"), list("variant")));
  }

  function drawWhere(c) {
    const saved = Object.fromEntries(c.result.levels.map((l) => [l.by, l.rows]));
    saved.day = c.result.days;
    const inside = node("div", { "aria-live": "polite" });
    const tabs = LEVELS.map(([by, title]) => node("button", { type: "button", class: "chip", "data-by": by, onclick: () => pick(by) }, title));
    const first = c.result.levels.find((l) => l.found);
    let asked = 0;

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

    function show(by, rows, trail) {
      const used = new Set(trail.flatMap((p) => Object.keys(p.step)));
      const more = by !== "day" && !used.has(NEXT[by] === "variant" ? "product" : NEXT[by]);
      const name = (r) => (by === "day" ? date(r.day, true) : [more
        ? node("button", { type: "button", class: "rca-link", "aria-label": "Open " + r.label + " by " + NAME[NEXT[by]].toLowerCase(), onclick: () => open(by, r, trail) }, r.label) : r.label,
        by === "variant" ? variantName(r)[1] : null]);
      const cols = [[NAME[by], false, name],
        ["Expected", true, (r) => money(r.expected)], ["Actual", true, (r) => money(r.actual)],
        ["Gap", true, gapCell("gap", money)], ["Own change", true, (r) => signed(r.change_pct, pct)]];
      if (by !== "day") cols.push(["Share of the gap", true, (r) => pct(r.share_pct)]);
      cols.push(["", false, (r) => (r.follow && c.result.expected.outside && r.gap * c.result.expected.gap > 0 && !trail.length ? node("span", { class: "rca-mark" }, "Stands out")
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
    return card("rca-where", "Where it happened",
      node("p", { class: "rca-note" }, "Days are in order, everything else has the biggest falls first. Click a name to look inside it. Share is out of everything that moved the same way."),
      node("div", { class: "rca-tabs", role: "group", "aria-label": "Level" }, tabs), inside);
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

  /* The case's steps on a timeline (28 Dec 2026): each one done ticks, the line joins them one by one.
     A step is done when the case has that part; Act is done once someone has a next action, or the case is closed.
     Click a step to go to its part. */
  const reduced = () => !!(window.HUFTLook && window.HUFTLook.reduced());
  function drawSteps(c) {
    const r = c.result, f = c.follow || {};
    const steps = [["Scope", "rca-head", true], ["What moved", "rca-tree", !!r], ["Where", "rca-where", !!r],
      ["Why", "rca-why", !!(r && r.why && r.why.length)], ["Act", "rca-follow", (f.actions || []).length > 0 || c.status === "closed"]];
    let last = 0;
    steps.forEach((x, i) => { if (x[2]) last = i; });
    const go = (el) => (e) => { e.preventDefault(); const t = root.querySelector('[data-el="' + el + '"]'); if (t) t.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" }); };
    const tick = () => { const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path"); path.setAttribute("d", "M5 12.5l4.5 4.5L19 7"); path.setAttribute("pathLength", "1"); svg.append(path); return svg; };
    const list = node("ol", { class: "rca-steps" + (reduced() ? "" : " go"), "aria-label": "Case steps", "data-el": "rca-steps",
      style: "--fill:" + (last / (steps.length - 1)).toFixed(3) },
      steps.map(([label, el, done], i) => node("li", { class: "rca-step " + (done ? "is-done" : "is-skip"), style: "--i:" + i },
        node("button", { type: "button", class: "rca-step-btn", onclick: go(el), "aria-label": label + (done ? ", done" : ", not done yet") },
          node("span", { class: "rca-step-dot" }, done ? tick() : null), node("span", {}, label)))));
    return list;
  }

  function drawCase(c) {
    const follow = drawFollow(c, c.follow);
    const head = drawHead(c);
    head.append(drawSteps(c));
    if (!c.result) return [head, follow];
    const r = c.result, moved = drawTree(r.tree), movers = drawMovers(r.movers), why = drawWhy(r.why);
    return [head].concat(r.verdict === "normal" ? [why, follow, movers, moved] : [moved, drawShort(r.short_list, r.expected.gap), why, follow, movers], [drawWhere(c), drawHow(r)]).filter(Boolean);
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
