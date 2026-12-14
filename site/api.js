// Talks to the dashboard API (/api/v1). Every number on the page comes from here.
// One retry after 400 ms for network errors and 503; none for 401, 403, 422.
// A 10 s timeout per call. A call overtaken by a newer click is cancelled (AbortSignal).
// 401 shows the sign-in screen and keeps the filters; signing in again re-runs the page.
(function (global) {
  "use strict";
  const BASE = "/api/v1";
  const TIMEOUT_MS = 10000;
  let csrf = "";
  let me = null;

  class ApiError extends Error {
    constructor(status, code, message) { super(message); this.status = status; this.code = code; }
  }

  function wait(ms, signal) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(resolve, ms);
      if (signal) signal.addEventListener("abort", () => { clearTimeout(t); reject(signal.reason || new DOMException("aborted", "AbortError")); }, { once: true });
    });
  }

  async function once(method, path, body, signal) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(new DOMException("timeout", "TimeoutError")), TIMEOUT_MS);
    const stop = () => ctl.abort(signal.reason || new DOMException("aborted", "AbortError"));
    if (signal) { if (signal.aborted) stop(); else signal.addEventListener("abort", stop, { once: true }); }
    try {
      const headers = { Accept: "application/json" };
      if (method !== "GET") { headers["Content-Type"] = "application/json"; headers["X-HUFT-CSRF"] = csrf; }
      const res = await fetch(BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "same-origin", cache: "no-store", signal: ctl.signal });
      let json = null;
      try { json = await res.json(); } catch (e) { json = null; }
      if (!res.ok || !json || !json.ok) {
        const err = json && json.error ? json.error : { code: "HTTP_" + res.status, message: "The server answered " + res.status + "." };
        throw new ApiError(res.status, err.code, err.message + (json && json.request_id ? " (" + json.request_id + ")" : ""));
      }
      return json;
    } finally {
      clearTimeout(timer);
      if (signal) signal.removeEventListener("abort", stop);
    }
  }

  async function call(method, path, body, signal) {
    for (let attempt = 0; ; attempt++) {
      try {
        return (await once(method, path, body, signal)).data;
      } catch (err) {
        if (signal && signal.aborted) throw err;
        const retry = attempt === 0 && (!(err instanceof ApiError) || err.status === 503) && !(err.name === "TimeoutError");
        if (err instanceof ApiError && err.status === 401 && path !== "/auth/login") needSignIn();
        if (!retry) throw err;
        await wait(400, signal);
      }
    }
  }

  // ---------- sign-in screen ----------
  let signedIn = null;           // resolves once the user is signed in
  let resolveSignedIn = null;
  function needSignIn() {
    if (!signedIn || me) {
      me = null;
      signedIn = new Promise((r) => { resolveSignedIn = r; });
    }
    showLogin();
  }
  function showLogin(message) {
    const box = document.getElementById("login");
    if (!box) return;
    box.hidden = false;
    document.body.classList.add("no-scroll");
    document.getElementById("login-form").hidden = false;
    document.getElementById("password-form").hidden = true;
    const msg = document.getElementById("login-msg");
    msg.textContent = message || "";
    msg.hidden = !message;
    setTimeout(() => document.getElementById("login-user").focus(), 0);
  }
  function hideLogin() {
    const box = document.getElementById("login");
    if (box) box.hidden = true;
    document.body.classList.remove("no-scroll");
  }
  function signedInAs(data) {
    me = data;
    csrf = data.csrf;
    if (data.must_change) {
      document.getElementById("login").hidden = false;
      document.getElementById("login-form").hidden = true;
      document.getElementById("password-form").hidden = false;
      return;
    }
    hideLogin();
    const who = document.getElementById("side-user");
    if (who) who.textContent = data.username;
    document.dispatchEvent(new CustomEvent("huft:signedin", { detail: data }));
    if (resolveSignedIn) { resolveSignedIn(data); resolveSignedIn = null; }
  }
  function wireLogin() {
    const form = document.getElementById("login-form");
    if (!form || form.dataset.wired) return;
    form.dataset.wired = "1";
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type=submit]");
      btn.disabled = true;
      try {
        signedInAs(await call("POST", "/auth/login", {
          username: document.getElementById("login-user").value, password: document.getElementById("login-pass").value }));
        document.getElementById("login-pass").value = "";
      } catch (err) {
        showLogin(err.status === 429 ? "Too many tries. Wait a few minutes, then try again." : "Wrong username or password.");
      } finally { btn.disabled = false; }
    });
    const pw = document.getElementById("password-form");
    pw.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = document.getElementById("password-msg");
      try {
        await call("POST", "/auth/password", { old: document.getElementById("pw-old").value, new: document.getElementById("pw-new").value });
        pw.reset();
        signedInAs(await call("GET", "/auth/me"));
      } catch (err) {
        msg.textContent = err.message.replace(/ \(r_[0-9a-f]+\)$/, "");
        msg.hidden = false;
      }
    });
  }

  // Resolves with who is signed in; shows the sign-in screen until someone is.
  async function ready() {
    wireLogin();
    if (me) return me;
    try {
      const data = await once("GET", "/auth/me");
      signedInAs(data.data);
      if (me) return me;
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) throw err;
    }
    needSignIn();
    return signedIn;
  }

  async function signOut() {
    try { await call("POST", "/auth/logout", {}); } catch (e) { /* the session is gone either way */ }
    me = null;
    location.reload();
  }

  global.HUFTApi = {
    ApiError, ready, signOut,
    get: (path, signal) => call("GET", path, undefined, signal),
    post: (path, body, signal) => call("POST", path, body, signal),
    me: () => me,
  };
})(window);
