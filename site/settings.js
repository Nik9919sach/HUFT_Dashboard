/* Settings page (Layout B, 23 Dec 2026): the run on the left, tabs on the right.
   Left: the run card (state, the five steps, a bar with time left, the file being read, Run now and
   Stop) and the status facts. Right: This run (live file list), Files (by day folder, with search),
   Run history (one row per run, each opens its files, Excel download) and Folders (link, test, pause,
   unlink).
   Talks to the dashboard service (api/settings.py) through site/api.js, with the same sign-in as the
   rest of the dashboard: admins can change Settings, others can only look. While a run goes the page
   asks for the run's progress once a second. All text from files and folders goes in as text, never
   as HTML. When the page is opened without the service it shows a note. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = {
    offline: $("set-offline"), card: $("set-runcard"), state: $("set-run-state"), title: $("set-run-title"),
    barbox: $("set-barbox"), bar: $("set-bar"), fill: $("set-bar-fill"), pct: $("set-pct"), left: $("set-left"),
    steps: $("set-steps"), now: $("set-now"), run: $("set-run"), stop: $("set-stop"),
    facts: $("set-facts"), alert: $("set-alert"), full: $("set-full"), fullNote: $("set-full-note"), viewer: $("set-viewer"),
    liveSum: $("set-live-sum"), live: $("set-live"), countFiles: $("set-count-files"),
    search: $("set-search"), showAll: $("set-show-all"), showBad: $("set-show-bad"), nAll: $("set-n-all"), nBad: $("set-n-bad"),
    days: $("set-days"), runs: $("set-runs"), excel: $("set-excel"),
    folders: $("set-folders"), add: $("set-add"), ref: $("set-ref"), label: $("set-label"),
    testBtn: $("set-test-btn"), test: $("set-test"), msg: $("set-msg"),
  };
  if (!el.card) return;

  const OUTCOME = {
    not_recognised: "Not recognised", ambiguous: "Matches two reports", unsupported: "Not a CSV or Excel file",
    rejected: "Could not load", failed: "Will try again next run", expected: "Not seen yet", unmapped: "Not in the map",
  };
  const LIVE_STATE = { new: "New", changed: "Changed", loaded: "Loaded", not_loaded: "Not loaded" };
  const STEP_LABELS = [["finding", "Finding files"], ["checking", "Checking what is new"], ["copying", "Copying new files"],
                       ["rebuilding", "Rebuilding numbers"], ["filling", "Filling the dashboard"]];
  const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
  const SHOWN_IN_DAY = 200;      // files listed when a day folder is opened
  const SHOWN_IN_RUN = 150;      // files listed when a run is opened

  let last = null;               // the last full state
  let tab = "live";
  let onlyBad = false;
  let query = "";
  let poll = null;
  let asking = null;             // folder id waiting for "Unlink?" to be answered
  const openRuns = new Set();
  const runFiles = new Map();    // run id -> files, once loaded

  // ---- small helpers ------------------------------------------------------------------------
  function node(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;   // always text, never HTML: names come from folders and Drive
    return e;
  }

  function when(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  }

  function clock(iso) {
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
  }

  function took(seconds) {
    if (seconds == null) return "";
    if (seconds < 60) return Math.max(1, Math.round(seconds)) + " s";
    const m = Math.round(seconds / 60);
    if (m < 60) return m + " min";
    return Math.floor(m / 60) + " h " + (m % 60) + " min";
  }

  function timeLeft(seconds) {
    if (seconds == null) return "Working out the time left";
    if (seconds < 45) return "Under a minute left";
    if (seconds < 90) return "About 1 min left";
    return "About " + took(seconds) + " left";
  }

  function size(bytes) {
    if (!bytes) return "0 MB";
    if (bytes >= 1e9) return (bytes / 1e9).toFixed(1) + " GB";
    return Math.max(1, Math.round(bytes / 1e6)) + " MB";
  }

  const n = (x) => Number(x || 0).toLocaleString("en-IN");
  const plain = (msg) => String(msg || "").replace(/ \(r_[0-9a-f]+\)$/, "");
  const say = (text) => { el.msg.textContent = text || ""; };
  const api = () => window.HUFTApi;

  // ---- the run card -------------------------------------------------------------------------
  function stepState(p, name) {
    const s = (p.steps || []).find((x) => x.name === name);
    return s ? s.state : "next";
  }

  function stepNote(name, p, past) {
    if (p && p.active) {
      const c = p.counts || {};
      if (name === p.step) {
        if (name === "checking" || name === "copying") return n(p.done) + " of " + n(p.total);
        if (name === "finding") return n(p.done) + " found";
        return "";
      }
      if (stepState(p, name) !== "done") return "";
      if (name === "finding") return n((c.new || 0) + (c.changed || 0) + (c.skipped || 0)) + " files";
      if (name === "checking") return n((c.new || 0) + (c.changed || 0)) + " new or changed";
      if (name === "copying") return n(c.loaded || 0) + " loaded";
      return "";
    }
    const secs = past && past[name];
    return secs != null ? took(secs) : "";
  }

  function drawSteps(p, run) {
    el.steps.replaceChildren();
    const past = run ? run.step_seconds || {} : {};
    STEP_LABELS.forEach(([name, label], i) => {
      let state;
      if (p && p.active) state = stepState(p, name);
      else if (run && run.step_seconds && Object.keys(run.step_seconds).length) state = name in past ? "done" : "skipped";
      else state = "next";
      const li = node("li", "set-step is-" + state);
      const mark = node("span", "set-step-mark", state === "done" ? "✓" : String(i + 1));
      mark.setAttribute("aria-hidden", "true");
      const note = state === "skipped" ? "not needed" : stepNote(name, p, past);
      li.append(mark, node("span", "set-step-name", label), node("span", "set-step-note", note));
      if (state === "now") li.setAttribute("aria-current", "step");
      el.steps.append(li);
    });
  }

  function runTitle(p) {
    if (p.stopping) return "Stopping after this file…";
    if (p.step === "finding") return "Finding files";
    if (p.step === "checking") return "Checking " + n(p.total) + " files for anything new";
    if (p.step === "copying") return p.total ? "Loading " + n(p.total) + (p.total === 1 ? " new file" : " new files") : "Nothing new to load";
    if (p.step === "rebuilding") return "Rebuilding the numbers";
    if (p.step === "filling") return "Filling the dashboard";
    return "Starting the run";
  }

  function isRunning(state) {
    return !!(state.running || (state.progress && state.progress.active));
  }

  function drawRunCard(state) {
    const p = state.progress || {};
    const running = isRunning(state);
    const run = (state.runs || [])[0];
    el.card.classList.remove("is-ok", "is-bad");
    el.barbox.hidden = !running;
    el.now.hidden = !(running && p.current);
    if (running) {
      el.state.textContent = "Running" + (p.started ? ", started " + clock(p.started) : "") + (p.trigger ? " (" + p.trigger + ")" : "");
      el.title.textContent = runTitle(p);
      const pct = p.percent;
      el.bar.classList.toggle("is-waiting", pct == null);
      el.fill.style.width = pct == null ? "" : pct + "%";
      if (pct == null) el.bar.removeAttribute("aria-valuenow"); else el.bar.setAttribute("aria-valuenow", String(pct));
      el.pct.replaceChildren();
      if (pct != null) el.pct.append(node("b", null, pct + "%"), document.createTextNode(" done"));
      else el.pct.textContent = "Getting started";
      el.left.textContent = timeLeft(p.left);
      el.now.textContent = p.current ? "Now reading " + p.current : "";
    } else if (!state.folders.length) {
      el.state.textContent = "Ready";
      el.title.textContent = "No folder linked yet";
    } else {
      const bad = state.files.not_loaded.length;
      const problem = (state.last_run && state.last_run.error) || (state.code && state.code.restart_needed);
      el.card.classList.add(problem ? "is-bad" : "is-ok");
      el.state.textContent = problem ? "Needs you" : "Ready";
      if (state.code && state.code.restart_needed) el.title.textContent = "Restart the service to use the new code";
      else if (state.last_run && state.last_run.error) el.title.textContent = "The last run had a problem";
      else if (run && run.stopped) el.title.textContent = "The last run was stopped";
      else if (bad) el.title.textContent = n(bad) + (bad === 1 ? " file needs attention" : " files need attention");
      else if (run && run.new === 0 && run.changed === 0) el.title.textContent = "Nothing new. Everything is loaded";
      else if (!run) el.title.textContent = "No run yet";
      else el.title.textContent = "All files loaded";
    }
    drawSteps(running ? p : null, running ? null : run);
    el.run.hidden = !state.admin || running;
    el.run.disabled = running;
    el.stop.hidden = !state.admin || !running;
    el.stop.disabled = !!p.stopping;
    el.stop.textContent = p.stopping ? "Stopping…" : "Stop after this file";
  }

  // ---- status facts -------------------------------------------------------------------------
  function fact(label, value, sub) {
    const row = node("div", "set-fact");
    const dd = node("dd", null, value);
    if (sub) dd.append(node("span", "set-fact-sub", sub));
    row.append(node("dt", null, label), dd);
    return row;
  }

  function drawFacts(state) {
    el.facts.replaceChildren();
    const run = (state.runs || []).find((r) => r.finished);
    if (run) {
      const bits = [];
      if (run.new != null) bits.push(n(run.new) + " new", n(run.changed) + " changed", n(run.skipped) + " skipped");
      else bits.push(n(run.loaded) + " loaded", n(run.not_loaded) + " not loaded");
      if (run.seconds != null) bits.push(took(run.seconds));
      el.facts.append(fact("Last finished run", when(run.finished || run.started), bits.join(", ")));
    } else if (state.last_run) {
      const r = state.last_run;
      el.facts.append(fact("Last finished run", when(r.finished || r.started), n(r.loaded) + " loaded, " + n(r.not_loaded) + " not loaded"));
    } else el.facts.append(fact("Last finished run", "No run yet"));
    const s = state.schedule;
    el.facts.append(s.active
      ? fact("Next daily run", s.next_run ? when(s.next_run) : s.run_time, "Every day at " + s.run_time)
      : state.view_only ? fact("New daily files", "Loaded on the main computer", "Then published here")
      : fact("Daily run", s.run_time, "The schedule is not switched on yet, so use Run now"));
    if (state.dashboard) {
      const d = state.dashboard;
      el.facts.append(d.days ? fact("Dashboard holds", n(d.days) + (d.days === 1 ? " day" : " days"), d.first + " to " + d.last)
                             : fact("Dashboard holds", "No sales days yet"));
    }
    if (state.code && state.code.running) {
      el.facts.append(fact("Code version", state.code.running, state.code.restart_needed ? "Newer code is waiting" : "Up to date"));
    }
    const alerts = [];
    if (state.code && state.code.restart_needed) {
      alerts.push("The service runs code " + state.code.running + " but the folder now holds " + state.code.on_disk +
                  ". Restart the service (python -m api.serve) to use the new code.");
    }
    if (state.last_run && state.last_run.error) alerts.push("Problem in the last run: " + state.last_run.error);
    el.alert.hidden = !alerts.length;
    el.alert.textContent = alerts.join(" ");
    el.full.hidden = el.fullNote.hidden = !state.admin;
    el.full.disabled = isRunning(state);
    el.viewer.hidden = !!state.admin;
    if (state.view_only) {
      el.facts.append(fact("Published online", state.view_only));
      el.viewer.textContent = "View only. New files are loaded on the main computer, then published here.";
    }
  }

  // ---- one file's line ----------------------------------------------------------------------
  function fileRow(name, stateKey, kind, reason) {
    const good = stateKey === "loaded";
    const busy = stateKey === "new" || stateKey === "changed";
    const li = node("li", "set-row " + (good ? "is-loaded" : busy ? "is-" + stateKey : "is-bad"));
    const dot = node("span", "set-dot");
    dot.setAttribute("aria-hidden", "true");
    li.append(dot, node("span", "set-name", name), node("span", "set-kind", kind || ""),
              node("span", "set-state", LIVE_STATE[stateKey] || OUTCOME[stateKey] || "Not loaded"));
    if (reason) li.append(node("span", "set-reason", reason));
    return li;
  }

  async function filesOf(runId) {
    if (runFiles.has(runId)) return runFiles.get(runId);
    try {
      const got = await api().get("/settings/runs/" + runId + "/files");
      runFiles.set(runId, got.files || []);
      return got.files || [];
    } catch (e) {
      return [];
    }
  }

  // ---- This run -----------------------------------------------------------------------------
  async function drawLive(state) {
    const p = state.progress || {};
    el.live.replaceChildren();
    el.liveSum.replaceChildren();
    if (isRunning(state) || (p.recent && p.recent.length)) {
      const c = p.counts || {};
      const left = node("span");
      left.append(node("b", null, n(c.loaded || 0)), document.createTextNode(" loaded, "),
                  node("b", null, n((c.new || 0) + (c.changed || 0))), document.createTextNode(" new or changed"));
      el.liveSum.append(left, node("span", null, n(c.skipped || 0) + " skipped, size and date unchanged"));
      if (!p.recent.length) el.live.append(node("li", "set-empty", isRunning(state) ? "Nothing new found yet." : "Nothing new in this run."));
      p.recent.forEach((r) => el.live.append(fileRow(r.name, r.state, r.kind)));
      return;
    }
    const run = (state.runs || [])[0];
    if (!run) { el.live.append(node("li", "set-empty", "No run yet. Link a folder, then press Run now.")); return; }
    el.liveSum.append(node("span", null, "Last run, " + when(run.started) + ": " + n(run.new || 0) + " new, " +
                           n(run.changed || 0) + " changed, " + n(run.skipped || 0) + " skipped"));
    const files = await filesOf(run.id);
    if (last !== state) return;                // a newer state was drawn meanwhile
    el.live.replaceChildren();
    if (!files.length) { el.live.append(node("li", "set-empty", "Nothing new in the last run.")); return; }
    files.slice(0, SHOWN_IN_RUN).forEach((f) => el.live.append(fileRow(f.name, f.outcome, f.report_label, f.outcome === "loaded" ? "" : f.reason)));
    if (files.length > SHOWN_IN_RUN) el.live.append(node("li", "set-empty", "and " + n(files.length - SHOWN_IN_RUN) + " more in Run history"));
  }

  // ---- Files --------------------------------------------------------------------------------
  function dayOf(name) {
    return String(name).includes("/") ? String(name).split("/")[0] : "Files not in a day folder";
  }

  function drawFiles(state) {
    const all = state.files.loaded.map((f) => Object.assign({ good: true }, f))
      .concat(state.files.not_loaded.map((f) => Object.assign({ good: false }, f)));
    el.nAll.textContent = n(all.length);
    el.nBad.textContent = n(state.files.not_loaded.length);
    el.countFiles.textContent = all.length ? n(all.length) : "";
    el.showAll.setAttribute("aria-pressed", String(!onlyBad));
    el.showBad.setAttribute("aria-pressed", String(onlyBad));
    const q = query.trim().toLowerCase();
    const groups = new Map();
    all.forEach((f) => {
      const day = dayOf(f.name);
      if (!groups.has(day)) groups.set(day, { all: [], bad: 0 });
      const g = groups.get(day);
      g.all.push(f);
      if (!f.good) g.bad += 1;
    });
    const names = Array.from(groups.keys()).sort((a, b) => {
      const da = DAY_RE.test(a), db = DAY_RE.test(b);
      if (da !== db) return da ? -1 : 1;
      return a < b ? 1 : a > b ? -1 : 0;     // newest day first
    });
    el.days.replaceChildren();
    const list = node("div", "set-list");
    const expected = expectedBox(state.expected || []);
    if (expected) list.append(expected);
    const unmapped = warehouseBox(state.warehouses);
    if (unmapped) list.append(unmapped);
    let shown = 0;
    names.forEach((day) => {
      const g = groups.get(day);
      let items = g.all;
      if (onlyBad) items = items.filter((f) => !f.good);
      if (q) items = items.filter((f) => f.name.toLowerCase().includes(q) || (f.report_label || "").toLowerCase().includes(q));
      if (!items.length) return;
      shown += 1;
      const det = node("details", "set-day" + (g.bad ? " is-bad" : ""));
      const sum = node("summary");
      const count = g.bad ? n(g.all.length - g.bad) + " of " + n(g.all.length) + " loaded"
                          : n(g.all.length) + (g.all.length === 1 ? " file, loaded" : " files, all loaded");
      sum.append(node("span", "set-day-name", day), node("span", "set-day-count", count));
      det.append(sum);
      const fill = () => {
        if (det.dataset.drawn) return;
        det.dataset.drawn = "1";
        const ul = node("ul", "set-list");
        items.slice(0, SHOWN_IN_DAY).forEach((f) => ul.append(fileRow(
          f.name.includes("/") ? f.name.slice(day.length + 1) : f.name,
          f.good ? "loaded" : f.outcome,
          f.good ? (f.report_label || f.report_type || "") : f.folder_label,
          f.good ? "" : f.reason)));
        if (items.length > SHOWN_IN_DAY) ul.append(node("li", "set-empty", "and " + n(items.length - SHOWN_IN_DAY) + " more. Search to find one."));
        det.append(ul);
      };
      det.addEventListener("toggle", () => { if (det.open) fill(); });
      if (q || onlyBad) { det.open = true; fill(); }
      list.append(det);
    });
    if (!shown) {
      el.days.append(node("p", "set-empty", !all.length ? "No files yet. Link a folder and press Run now."
                                         : onlyBad ? "Every file was loaded." : "No file matches the search."));
      return;
    }
    el.days.append(list);
  }

  // The files the client sends (Dec 2026 format): one line each, with when one was last loaded,
  // so a kind of file that never arrives is easy to spot.
  function expectedBox(items) {
    if (!items.length) return null;
    const missing = items.filter((x) => !x.last_loaded).length;
    const det = node("details", "set-day set-expected" + (missing ? " is-bad" : ""));
    const sum = node("summary");
    sum.append(node("span", "set-day-name", "Files the client sends"),
               node("span", "set-day-count", missing ? n(items.length - missing) + " of " + n(items.length) + " kinds loaded"
                                                     : "All " + n(items.length) + " kinds loaded"));
    det.append(sum);
    const ul = node("ul", "set-list");
    items.forEach((x) => ul.append(fileRow(x.label, x.last_loaded ? "loaded" : "expected",
      x.weekly ? "Once a week" : "Every day",
      x.last_loaded ? "Last loaded " + String(x.last_loaded).slice(0, 16).replace("T", " ") : "No file of this kind loaded yet")));
    det.append(ul);
    if (missing) det.open = true;
    return det;
  }

  // Warehouses in the supply files that our HUFT_Warehouse_City_Map does not know (written by every
  // rebuild, pipeline/warehouse_check.py). Their PO lines get a city guessed from the name, or none.
  function warehouseBox(items) {
    if (items == null) return null;          // no rebuild has run the check yet
    const det = node("details", "set-day set-warehouses" + (items.length ? " is-bad" : ""));
    const sum = node("summary");
    sum.append(node("span", "set-day-name", "Warehouses not in the city map"),
               node("span", "set-day-count", items.length ? n(items.length) + " to add"
                                                          : "None, every warehouse is mapped"));
    det.append(sum);
    if (!items.length) return det;
    const ul = node("ul", "set-list");
    items.forEach((w) => ul.append(fileRow(w.warehouse, "unmapped", w.platform,
      (w.guessed ? "Dashboard uses " + w.city_used + ", a guess, not from the map. " : "No city, shows as Not mapped. ")
      + "In " + (w.files || []).join(", ") + ". Add it to the Warehouse map sheet, then press Run now.")));
    det.append(ul);
    return det;
  }

  // ---- Run history --------------------------------------------------------------------------
  function drawRuns(state) {
    el.runs.replaceChildren();
    const runs = state.runs || [];
    if (!runs.length) { el.runs.append(node("li", "set-empty", "No run yet.")); return; }
    runs.forEach((r) => {
      const li = node("li", "set-runrow");
      const btn = node("button");
      btn.type = "button";
      btn.setAttribute("aria-expanded", String(openRuns.has(r.id)));
      const top = node("span", "set-run-top");
      const tookText = !r.finished ? "Running" : r.stopped ? "Stopped after " + took(r.seconds) : took(r.seconds);
      top.append(node("span", "set-run-when", when(r.started) + (r.trigger ? ", " + r.trigger : "")), node("span", "set-run-took", tookText));
      const counts = node("span", "set-run-counts");
      if (r.new != null) {
        counts.append(node("span", null, "New " + n(r.new)), node("span", null, "Changed " + n(r.changed)),
                      node("span", null, "Skipped " + n(r.skipped)), node("span", r.failed ? "is-bad" : null, "Failed " + n(r.failed)));
      } else {
        counts.append(node("span", null, "Loaded " + n(r.loaded)), node("span", r.not_loaded ? "is-bad" : null, "Not loaded " + n(r.not_loaded)));
      }
      btn.append(top, counts);
      if (r.error) btn.append(node("span", "set-run-error", r.error));
      li.append(btn);
      const box = node("div", "set-run-files");
      box.hidden = !openRuns.has(r.id);
      li.append(box);
      const fill = async () => {
        box.replaceChildren(node("p", "set-empty", "Loading the files…"));
        const files = await filesOf(r.id);
        box.replaceChildren();
        if (!files.length) {
          box.append(node("p", "set-empty", r.new == null ? "This run is older than the run log, so its files were not kept." : "Nothing new in this run."));
          return;
        }
        const ul = node("ul", "set-list");
        files.slice(0, SHOWN_IN_RUN).forEach((f) => ul.append(fileRow(f.name, f.outcome, f.report_label, f.outcome === "loaded" ? "" : f.reason)));
        if (files.length > SHOWN_IN_RUN) ul.append(node("li", "set-empty", "and " + n(files.length - SHOWN_IN_RUN) + " more in the Excel log"));
        box.append(ul);
      };
      btn.addEventListener("click", () => {
        const open = !openRuns.has(r.id);
        if (open) openRuns.add(r.id); else openRuns.delete(r.id);
        btn.setAttribute("aria-expanded", String(open));
        box.hidden = !open;
        if (open) fill();
      });
      if (openRuns.has(r.id)) fill();
      el.runs.append(li);
    });
  }

  // ---- Folders ------------------------------------------------------------------------------
  function folderRow(f, admin) {
    const li = node("li", "set-folder" + (f.paused ? " is-paused" : ""));
    if (admin && asking === f.id) {
      li.classList.add("is-asking");
      li.append(node("span", "set-folder-ref", "Unlink " + f.label + "? Files already loaded stay loaded."));
      const keep = node("button", "set-btn set-btn-small", "Keep it");
      keep.type = "button";
      keep.addEventListener("click", () => { asking = null; render(last); });
      const yes = node("button", "set-btn set-btn-small set-btn-danger", "Unlink");
      yes.type = "button";
      yes.addEventListener("click", () => { asking = null; send("DELETE", "/settings/folders/" + f.id); });
      li.append(keep, yes);
      return li;
    }
    li.append(node("span", "set-kind-tag", f.kind === "drive" ? "Drive" : "This computer"),
              node("span", "set-folder-name", f.label), node("span", "set-folder-ref", f.ref));
    if (f.paused) li.append(node("span", "set-kind-tag", "Paused"));
    if (admin) {
      const pause = node("button", "set-btn set-btn-small", f.paused ? "Resume" : "Pause");
      pause.type = "button";
      pause.addEventListener("click", () => send("POST", "/settings/folders/" + f.id + "/pause", { paused: !f.paused }));
      const remove = node("button", "set-btn set-btn-small", "Unlink");
      remove.type = "button";
      remove.addEventListener("click", () => { asking = f.id; render(last); });
      li.append(pause, remove);
    }
    return li;
  }

  function drawFolders(state) {
    el.folders.replaceChildren();
    if (!state.folders.length) el.folders.append(node("li", "set-empty", "No folders linked yet." + (state.admin ? " Add one below." : "")));
    state.folders.forEach((f) => el.folders.append(folderRow(f, state.admin)));
    el.add.hidden = !state.admin;
  }

  // ---- tabs ---------------------------------------------------------------------------------
  const tabs = Array.from(document.querySelectorAll("#page-settings .set-tab"));
  function showTab(name, focus) {
    tab = name;
    tabs.forEach((b) => {
      const on = b.dataset.tab === name;
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
      const pane = $(b.getAttribute("aria-controls"));
      if (pane) pane.hidden = !on;
      if (on && focus) b.focus();
    });
  }
  tabs.forEach((b, i) => {
    b.addEventListener("click", () => showTab(b.dataset.tab));
    b.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      showTab(next.dataset.tab, true);
    });
  });

  // ---- render and load ----------------------------------------------------------------------
  function render(state) {
    last = state;
    state.runs = state.runs || [];
    state.progress = state.progress || { active: false, recent: [], counts: {} };
    state.progress.recent = state.progress.recent || [];
    state.progress.counts = state.progress.counts || {};
    el.offline.hidden = true;
    drawRunCard(state);
    showDone(state);
    drawFacts(state);
    drawLive(state);
    drawFiles(state);
    drawRuns(state);
    drawFolders(state);
    showTab(tab);
    clearTimeout(poll);
    if (isRunning(state)) poll = setTimeout(follow, 1000);
  }

  async function follow() {
    try {
      const got = await api().get("/settings/progress");
      if (!last) return;
      if (got.running || (got.progress && got.progress.active)) {
        last.running = got.running;
        last.progress = got.progress;
        last.progress.recent = last.progress.recent || [];
        drawRunCard(last);
        drawFacts(last);
        if (tab === "live") drawLive(last);
        clearTimeout(poll);
        poll = setTimeout(follow, 1000);
      } else {
        runFiles.clear();
        justEnded = true;
        await load();                          // the run ended: show the new state everywhere
      }
    } catch (e) {
      clearTimeout(poll);
      poll = setTimeout(follow, 3000);
    }
  }

  function hideActions() {
    el.viewer.hidden = el.add.hidden = el.run.hidden = el.stop.hidden = el.full.hidden = el.fullNote.hidden = true;
    el.barbox.hidden = el.now.hidden = true;
  }

  function showOffline() {
    [el.facts, el.live, el.liveSum, el.steps].forEach((x) => x.replaceChildren());   // the loading boxes go
    el.offline.hidden = false;
    el.state.textContent = "Not connected";
    el.title.textContent = "Not connected to the dashboard service";
    hideActions();
  }

  function showNoAccess() {
    [el.facts, el.live, el.liveSum, el.steps].forEach((x) => x.replaceChildren());   // the loading boxes go
    el.offline.hidden = true;
    el.state.textContent = "No access";
    el.title.textContent = "Your account cannot open Settings. Ask an admin to give you the Settings page.";
    hideActions();
  }

  // ---- loading look (28 Dec 2026): grey boxes where the run card, the facts and the list will be ----
  const reduced = () => !!(window.HUFTLook && window.HUFTLook.reduced());
  function skeleton() {
    const sk = (w, h) => { const x = node("span", "sk sk-line"); x.style.width = w + "%"; if (h) x.style.height = h + "px"; x.setAttribute("aria-hidden", "true"); return x; };
    el.title.replaceChildren(sk(75, 22));
    el.state.replaceChildren(sk(30));
    el.steps.replaceChildren(...STEP_LABELS.map((x, i) => {
      const li = node("li", "set-step is-next");
      const mark = node("span", "set-step-mark", String(i + 1));
      li.append(mark, node("span", "set-step-name", x[1]), node("span", "set-step-note", ""));
      return li;
    }));
    el.facts.replaceChildren(...[0, 1, 2, 3].map(() => { const d = node("div", "set-skel"); d.append(sk(40), sk(80)); return d; }));
    el.liveSum.replaceChildren(sk(55));
    el.live.replaceChildren(...[0, 1, 2, 3, 4, 5].map(() => { const li = node("li", "set-skel"); li.append(sk(85)); return li; }));
  }
  // A check mark draws in the run card when a run you watched ends without a problem.
  let justEnded = false;
  function showDone(state) {
    const old = el.card.querySelector(".set-done");
    if (old) old.remove();
    if (!justEnded || isRunning(state)) return;
    justEnded = false;
    const problem = (state.last_run && state.last_run.error) || (state.files && state.files.not_loaded.length);
    if (problem) return;
    const box = node("p", "set-done" + (reduced() ? "" : " go"));
    box.setAttribute("role", "status");
    box.innerHTML = '<svg viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="12" pathLength="1" transform="rotate(-90 14 14)"/>' +
      '<path d="M8.5 14.5l3.8 3.8L19.5 10" pathLength="1"/></svg><span>Run finished</span>';
    el.title.parentNode.after(box);
  }

  async function load() {
    if (!api()) { showOffline(); return; }
    if (!last) skeleton();
    try {
      await api().ready();                     // shows the dashboard's sign-in screen if needed
      render(await api().get("/settings/state"));
    } catch (e) {
      if (e && e.status === 403) showNoAccess();
      else if (e && e.status === 401) { /* the sign-in screen is up; signing in loads the page again */ }
      else showOffline();
    }
  }

  async function send(method, path, body) {
    say("");
    let okay = true;
    try {
      if (method === "DELETE") await api().del(path);
      else await api().post(path, body || {});
    } catch (e) {
      okay = false;
      if (!e || !e.status) { showOffline(); return false; }
      say(plain(e.message) || "That did not work. Try again.");
    }
    await load();
    return okay;
  }

  // ---- actions ------------------------------------------------------------------------------
  const kind = () => (el.add.querySelector('input[name="set-kind"]:checked') || {}).value || "local";

  el.add.addEventListener("submit", async (e) => {
    e.preventDefault();
    const ok = await send("POST", "/settings/folders", { kind: kind(), ref: el.ref.value, label: el.label.value });
    if (ok) { el.ref.value = ""; el.label.value = ""; el.test.hidden = true; say("Folder linked. Press Run now to load its files."); }
  });

  el.testBtn.addEventListener("click", async () => {
    el.test.hidden = false;
    el.test.className = "set-test";
    el.test.textContent = "Looking in the folder…";
    try {
      const r = await api().post("/settings/folders/test", { kind: kind(), ref: el.ref.value });
      if (!r.ok) { el.test.className = "set-test is-bad"; el.test.textContent = r.message; return; }
      el.test.className = "set-test " + (r.files ? "is-ok" : "is-bad");
      el.test.textContent = r.files
        ? "Test passed. Found " + n(r.files) + (r.files === 1 ? " file" : " files") +
          (r.day_folders ? " in " + n(r.day_folders) + (r.day_folders === 1 ? " day folder" : " day folders") : "") + ", " + size(r.bytes) + "."
        : r.message;
    } catch (e) {
      el.test.className = "set-test is-bad";
      el.test.textContent = plain(e && e.message) || "That did not work. Try again.";
    }
  });

  el.run.addEventListener("click", async () => {
    el.run.disabled = true;
    tab = "live";
    await send("POST", "/settings/run-now", {});
  });

  el.full.addEventListener("click", async () => {
    el.full.disabled = true;
    tab = "live";
    await send("POST", "/settings/run-now", { full: true });
  });

  el.stop.addEventListener("click", async () => {
    el.stop.disabled = true;
    el.stop.textContent = "Stopping…";
    try { await api().post("/settings/stop", {}); } catch (e) { /* the run may have just ended */ }
    clearTimeout(poll);
    follow();
  });

  el.search.addEventListener("input", () => { query = el.search.value; if (last) drawFiles(last); });
  el.showAll.addEventListener("click", () => { onlyBad = false; if (last) drawFiles(last); });
  el.showBad.addEventListener("click", () => { onlyBad = true; if (last) drawFiles(last); });

  const onSettings = () => location.hash === "#settings";
  window.addEventListener("hashchange", () => { if (onSettings()) load(); else clearTimeout(poll); });
  document.addEventListener("huft:signedin", () => { if (onSettings()) load(); });
  if (onSettings()) load();

  window.HUFT_SETTINGS = { load, render, showOffline, showNoAccess, showTab, get state() { return last; } };
})();
