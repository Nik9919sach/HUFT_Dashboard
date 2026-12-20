// Checks site/api.js batching in Node, with a pretend server, no browser needed.
// Prints one line per check and exits 1 if any fails. Used by tests/test_api_batch.py.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "site", "api.js"), "utf8");

// A pretend dashboard service. answer(path, body) gives one widget's {ok, data} or {ok:false,...}.
function load(opts) {
  const log = [];
  const fetch = async (url, init) => {
    const p = url.replace("/api/v1", "");
    const body = init.body ? JSON.parse(init.body) : undefined;
    log.push(p);
    if (opts.down && opts.down(p)) throw new TypeError("network down");
    const reply = (status, json) => ({ ok: status < 400, status, json: async () => json });
    if (p === "/batch") {
      if (opts.noBatch) return reply(404, { ok: false, error: { code: "NOT_FOUND", message: "No such page" } });
      return reply(200, { ok: true, data_version: 7, data: { data_version: 7, results: body.calls.map((c) => opts.answer(c.path, c.body)) } });
    }
    const a = opts.answer(p, body);
    return a.ok ? reply(200, { ok: true, data: a.data }) : reply(a.status, { ok: false, error: a.error });
  };
  const window = {};
  const ctx = { window, fetch, setTimeout, clearTimeout, AbortController, DOMException, Promise, JSON, Error, Map,
                document: { getElementById: () => null, addEventListener() {}, dispatchEvent() {}, body: { classList: { add() {}, remove() {} } } },
                CustomEvent: class {}, location: { reload() {} }, console };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  return { api: window.HUFTApi, log };
}

const okAnswer = (p, b) => ({ ok: true, data: { path: p, from: b && b.from } });
let pass = 0, fail = 0;
function check(name, ok, detail) {
  if (ok) pass++; else fail++;
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || detail === undefined ? "" : " (" + JSON.stringify(detail) + ")"));
}

(async () => {
  {
    const { api, log } = load({ answer: okAnswer });
    const paths = ["/home/cards/sales", "/home/city-table", "/trends/sales/net_sales"];
    const got = await Promise.all(paths.map((p) => api.post(p, { from: "2026-10-01" })));
    check("calls of one moment go as one batch", log.length === 1 && log[0] === "/batch", log);
    check("each call gets its own answer", got.every((d, i) => d.path === paths[i] && d.from === "2026-10-01"), got);
  }
  {
    const answer = (p, b) => p === "/home/city-table" ? { ok: false, status: 422, error: { code: "BAD_FILTER", message: "Unknown city" } } : okAnswer(p, b);
    const { api } = load({ answer });
    const res = await Promise.allSettled(["/home/cards/sales", "/home/city-table", "/home/insights"].map((p) => api.post(p, {})));
    check("one failing widget fails alone", res[0].status === "fulfilled" && res[2].status === "fulfilled" && res[1].status === "rejected", res.map((r) => r.status));
    check("its error keeps the status and message", res[1].reason && res[1].reason.status === 422 && /Unknown city/.test(res[1].reason.message), res[1].reason && res[1].reason.message);
  }
  {
    const { api, log } = load({ answer: okAnswer, noBatch: true });
    const got = await Promise.all(["/home/cards/sales", "/home/insights"].map((p) => api.post(p, {})));
    check("an older server without /batch still answers", got.length === 2 && got[1].path === "/home/insights", got);
    log.length = 0;
    await Promise.all(["/home/cards/sales", "/home/insights"].map((p) => api.post(p, {})));
    check("and the page stops trying /batch after that", !log.includes("/batch") && log.length === 2, log);
  }
  {
    const { api, log } = load({ answer: okAnswer, down: (p) => p === "/batch" });
    const got = await Promise.all(["/home/cards/sales", "/home/insights"].map((p) => api.post(p, {})));
    check("a failed batch falls back to one call each", got.length === 2 && log.filter((p) => p !== "/batch").length === 2, log);
  }
  {
    const { api, log } = load({ answer: okAnswer });
    const a = new AbortController(), b = new AbortController();
    await Promise.all([api.post("/home/cards/sales", {}, a.signal), api.post("/home/insights", {}, a.signal),
                       api.post("/trends/coverage", {}, b.signal), api.post("/trends/sales/asp", {}, b.signal)]);
    check("calls of two clicks go in two batches", log.filter((p) => p === "/batch").length === 2, log);
  }
  {
    const { api, log } = load({ answer: okAnswer });
    await api.post("/home/cards/sales", {});
    await api.post("/auth/password", {});
    check("a lone call and a sign-in call are sent as they are", log[0] === "/home/cards/sales" && log[1] === "/auth/password", log);
  }
  {
    const { api } = load({ answer: okAnswer });
    const ctl = new AbortController();
    const pending = Promise.allSettled([api.post("/home/cards/sales", {}, ctl.signal), api.post("/home/insights", {}, ctl.signal)]);
    ctl.abort();
    const res = await pending;
    check("a click overtaken by a newer one is cancelled", res.every((r) => r.status === "rejected"), res.map((r) => r.status));
  }
  console.log(pass + " passed, " + fail + " failed");
  process.exit(fail ? 1 : 0);
})();
