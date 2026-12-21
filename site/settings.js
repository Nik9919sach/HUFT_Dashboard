/* Settings page: linked Google Drive folders, Run now, and what each run loaded.
   Talks to the dashboard service (api/settings.py) through site/api.js, with the same sign-in as
   the rest of the dashboard: admins can change Settings, others can only look. When the page is
   opened without the service (a plain file server, or the single-file copy), it shows a note. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = {
    offline: $("set-offline"), banner: $("set-banner"), bannerTitle: $("set-banner-title"), more: $("set-more"), status: $("set-status"), run: $("set-run"), folders: $("set-folders"),
    add: $("set-add"), kind: $("set-kind"), ref: $("set-ref"), label: $("set-label"),
    viewer: $("set-viewer"), msg: $("set-msg"),
    loaded: $("set-loaded"), notLoaded: $("set-notloaded"),
  };
  if (!el.status) return;

  const OUTCOME = {
    not_recognised: "Not recognised", ambiguous: "Matches two reports", unsupported: "Not a CSV or Excel file",
    rejected: "Could not load", failed: "Will try again next run",
  };
  const SHOWN = 30;   // loaded files shown at first; a day of files is about 14 rows
  let last = null;
  let showAll = false;
  let poll = null;

  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;   // always text, never HTML: names come from Drive
    return n;
  }

  function when(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function statusText(state) {
    const parts = [];
    if (state.running) parts.push("A run is in progress…");
    else if (state.last_run) {
      const r = state.last_run;
      parts.push("Last run " + when(r.finished || r.started) + ": " + (r.loaded || 0) + " loaded, " + (r.not_loaded || 0) + " not loaded.");
      if (r.error) parts.push("Problem: " + r.error);
    } else parts.push("No run yet.");
    parts.push(state.schedule.active
      ? "Runs every day at " + state.schedule.run_time + (state.schedule.next_run ? ", next on " + when(state.schedule.next_run) : "") + "."
      : "Daily run time " + state.schedule.run_time + ". The schedule is not switched on yet, so use Run now.");
    if (state.code && state.code.restart_needed) {
      parts.push("The service runs code " + state.code.running + " but the folder now holds " + state.code.on_disk +
                 ". Restart the service (python -m api.serve) to use the new code.");
    } else if (state.code && state.code.running) parts.push("Code version " + state.code.running + ".");
    if (state.dashboard) {
      const d = state.dashboard;
      parts.push(d.days ? "The dashboard shows " + d.days + " days of sales, " + d.first + " to " + d.last + "."
                        : "The dashboard has no sales days yet.");
    }
    return parts.join(" ");
  }

  function folderRow(f, admin) {
    const li = node("li", "set-folder" + (f.paused ? " is-paused" : ""));
    const icon = node("span", "set-kind-tag", f.kind === "drive" ? "Drive" : "This computer");
    const name = node("span", "set-folder-name", f.label);
    const ref = node("span", "set-folder-ref", f.ref);
    li.append(icon, name, ref);
    if (f.paused) li.append(node("span", "set-paused", "Paused"));
    if (admin) {
      const pause = node("button", "set-btn set-btn-quiet", f.paused ? "Resume" : "Pause");
      pause.type = "button";
      pause.addEventListener("click", () => send("POST", "/settings/folders/" + f.id + "/pause", { paused: !f.paused }));
      const remove = node("button", "set-btn set-btn-quiet", "Unlink");
      remove.type = "button";
      remove.addEventListener("click", () => {
        if (window.confirm("Unlink " + f.label + "? Files already loaded stay loaded.")) send("DELETE", "/settings/folders/" + f.id);
      });
      li.append(pause, remove);
    }
    return li;
  }

  function fileRow(f, good, i) {
    const li = node("li", good ? "file-loaded" : "file-not-loaded");
    li.style.setProperty("--i", Math.min(i, 12));
    const top = node("div", "file-top");
    top.append(node("span", "file-name", f.name), node("span", "file-when", when(f.at)));
    li.append(top);
    const detail = good ? (f.report_label || f.report_type || "") : (OUTCOME[f.outcome] || "Not loaded");
    const meta = node("div", "file-meta");
    meta.append(node("span", "file-type", detail), node("span", "file-folder", f.folder_label));
    li.append(meta);
    if (!good && f.reason) li.append(node("div", "file-reason", f.reason));
    return li;
  }

  function group(section, items, good, emptyText, limit) {
    section.querySelector(".set-count").textContent = String(items.length);
    const list = section.querySelector(".set-list");
    list.replaceChildren();
    if (!items.length) list.append(node("li", "set-empty", emptyText));
    items.slice(0, limit).forEach((f, i) => list.append(fileRow(f, good, i)));
  }

  function banner(state) {
    const bad = state.files.not_loaded.length, ok = state.files.loaded.length;
    let kind = "is-idle", title = "No run yet";
    if (!state.folders.length) title = "No folder linked yet";
    else if (state.running) title = "Updating the dashboard…";
    else if (state.code && state.code.restart_needed) { kind = "is-bad"; title = "Restart the service to use the new code"; }
    else if (state.last_run && state.last_run.error) { kind = "is-bad"; title = "The last run had a problem"; }
    else if (bad) { kind = "is-bad"; title = bad + (bad === 1 ? " file needs" : " files need") + " attention"; }
    else if (ok) { kind = "is-ok"; title = "All files loaded"; }
    el.banner.className = "set-card set-banner " + kind;
    el.bannerTitle.textContent = title;
  }

  function render(state) {
    last = state;
    el.offline.hidden = true;
    el.status.textContent = statusText(state);
    el.viewer.hidden = !!state.admin;
    el.add.hidden = !state.admin;
    el.run.hidden = !state.admin;
    el.run.disabled = !!state.running;
    el.run.textContent = state.running ? "Running…" : "Run now";

    el.folders.replaceChildren();
    if (!state.folders.length) el.folders.append(node("li", "set-empty", "No folders linked yet." + (state.admin ? " Add a Google Drive folder below." : "")));
    state.folders.forEach((f) => el.folders.append(folderRow(f, state.admin)));

    const any = state.folders.length > 0;
    banner(state);
    el.loaded.hidden = el.notLoaded.hidden = !any;
    const loaded = state.files.loaded;
    group(el.loaded, loaded, true, "Nothing loaded yet.", showAll ? loaded.length : SHOWN);
    el.more.hidden = loaded.length <= SHOWN;
    el.more.textContent = showAll ? "Show fewer" : "Show all " + loaded.length;
    group(el.notLoaded, state.files.not_loaded, false, "Nothing set aside. Every file was loaded.", Infinity);

    clearTimeout(poll);
    if (state.running) poll = setTimeout(load, 1500);
  }

  function showOffline() {
    el.offline.hidden = false;
    el.bannerTitle.textContent = "Not connected";
    el.banner.className = "set-card set-banner is-idle";
    el.status.textContent = "Not connected to the dashboard service.";
    el.viewer.hidden = el.add.hidden = el.run.hidden = true;
  }

  function showNoAccess() {
    el.offline.hidden = true;
    el.bannerTitle.textContent = "No access";
    el.banner.className = "set-card set-banner is-idle";
    el.status.textContent = "Your account cannot open Settings. Ask an admin to give you the Settings page.";
    el.viewer.hidden = el.add.hidden = el.run.hidden = true;
  }

  const plain = (msg) => String(msg || "").replace(/ \(r_[0-9a-f]+\)$/, "");

  function say(text) { el.msg.textContent = text || ""; }

  const api = () => window.HUFTApi;

  async function load() {
    if (!api()) { showOffline(); return; }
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
  el.add.addEventListener("submit", async (e) => {
    e.preventDefault();
    const ok = await send("POST", "/settings/folders", { kind: el.kind.value, ref: el.ref.value, label: el.label.value });
    if (ok) { el.ref.value = ""; el.label.value = ""; say("Folder linked. Press Run now to load its files."); }
  });
  el.kind.addEventListener("change", () => {
    el.ref.placeholder = el.kind.value === "drive" ? "https://drive.google.com/drive/folders/…" : "D:\\HUFT\\daily files";
  });
  el.run.addEventListener("click", async () => {
    el.run.disabled = true;
    if (await send("POST", "/settings/run-now", {})) say("Run started. The dashboard shows the new days when it ends.");
  });

  el.more.addEventListener("click", () => { showAll = !showAll; if (last) render(last); });

  const onSettings = () => location.hash === "#settings";
  window.addEventListener("hashchange", () => { if (onSettings()) load(); });
  document.addEventListener("huft:signedin", () => { if (onSettings()) load(); });
  if (onSettings()) load();

  window.HUFT_SETTINGS = { load, render, showOffline, showNoAccess, get state() { return last; } };
})();
