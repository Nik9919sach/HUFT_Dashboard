// Sidebar and page switching. One page shows at a time; the address says which (#trends).
// A page may add its own part after a slash (#rca/12).
// Anything else in the address (#tab=..., #shot=...) belongs to Home, so old links still work.
// Everything stays in one file: no reload, the sidebar stays put and only the page moves.
(function () {
  "use strict";
  const PAGES = ["home", "trends", "rca", "forecast", "settings"];
  const TITLES = { home: "HUFT quick commerce dashboard", trends: "Trends · HUFT dashboard", rca: "RCA · HUFT dashboard",
    forecast: "Forecast · HUFT dashboard", settings: "Settings · HUFT dashboard" };
  const body = document.body;
  const side = document.getElementById("side");
  const nav = document.getElementById("side-nav");
  const pill = document.getElementById("side-pill");
  const hover = document.getElementById("side-hover");
  const progress = document.getElementById("page-progress");
  const links = Array.from(nav.querySelectorAll("a[data-page]"));
  const linkFor = (p) => links.find((a) => a.dataset.page === p);
  const pageEl = (p) => document.getElementById("page-" + p);
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches || body.classList.contains("shot");
  const narrow = () => matchMedia("(max-width: 760px)").matches;
  const pageFromHash = () => { const h = location.hash.slice(1).split("/")[0]; return PAGES.includes(h) ? h : "home"; };

  // ---------- markers ----------
  function place(el, a, instant) {
    if (instant) el.style.transition = "none";
    el.style.top = a.offsetTop + "px";
    el.style.height = a.offsetHeight + "px";
    if (instant) { void el.offsetWidth; el.style.transition = ""; }
  }
  links.forEach((a) => {
    a.addEventListener("mouseenter", () => {
      place(hover, a, hover.style.opacity !== "1");
      hover.style.opacity = "1";
    });
  });
  nav.addEventListener("mouseleave", () => { hover.style.opacity = "0"; });

  // ---------- the rail opens on hover or keyboard focus, over the page ----------
  // A short pause before opening and closing, so passing the pointer across doesn't flicker it.
  let openTimer = 0, closeTimer = 0;
  function setOpen(on) {
    clearTimeout(openTimer); clearTimeout(closeTimer);
    if (narrow()) return;
    side.classList.toggle("open", on);
  }
  side.addEventListener("mouseenter", () => { clearTimeout(closeTimer); openTimer = setTimeout(() => setOpen(true), 80); });
  side.addEventListener("mouseleave", () => { clearTimeout(openTimer); closeTimer = setTimeout(() => setOpen(false), 160); });
  side.addEventListener("focusin", () => setOpen(true));
  side.addEventListener("focusout", (e) => { if (!side.contains(e.relatedTarget) && !side.matches(":hover")) setOpen(false); });

  // ---------- pages ----------
  let current = null, token = 0;
  function show(p, first) {
    const a = linkFor(p);
    links.forEach((x) => { if (x === a) x.setAttribute("aria-current", "page"); else x.removeAttribute("aria-current"); });
    place(pill, a, first);
    document.title = TITLES[p];
    if (!first && !calm()) { a.classList.remove("pop"); void a.offsetWidth; a.classList.add("pop"); }
    const prev = current ? pageEl(current) : null, next = pageEl(p);
    if (prev === next) return;
    current = p;
    const t = ++token;
    const swap = () => {
      if (t !== token) return;
      PAGES.forEach((q) => { const el = pageEl(q); el.hidden = q !== p; el.classList.remove("leave", "enter"); });
      if (!first) window.scrollTo(0, 0);
      // Pages that draw at their real width (Trends) listen for this.
      document.dispatchEvent(new CustomEvent("huft:page", { detail: { page: p } }));
      if (!calm()) { void next.offsetWidth; next.classList.add("enter"); }
      // Home's numbers count up again when you come back to it.
      if (p === "home" && !first && window.HUFT_INTRO) window.HUFT_INTRO();
    };
    if (first || !prev || calm()) { swap(); return; }
    progress.classList.remove("run"); void progress.offsetWidth; progress.classList.add("run");
    prev.classList.add("leave");
    setTimeout(swap, 140);
  }
  window.addEventListener("hashchange", () => {
    show(pageFromHash());
    closeDrawer();
    if (!side.matches(":hover")) setOpen(false);
  });
  links.forEach((a) => a.addEventListener("click", () => {
    // Clicking the page you're on: no hash change, so close the drawer here.
    if (a.dataset.page === current) closeDrawer();
  }));

  // Up and down arrows move between pages in the sidebar.
  nav.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const seen = links.filter((a) => !a.hidden);     // RCA is hidden without access
    const i = seen.indexOf(document.activeElement);
    if (i < 0) return;
    e.preventDefault();
    seen[(i + (e.key === "ArrowDown" ? 1 : seen.length - 1)) % seen.length].focus();
  });

  // ---------- phones: the sidebar slides in ----------
  const menu = document.getElementById("side-menu");
  function closeDrawer() { body.classList.remove("side-open"); menu.setAttribute("aria-expanded", "false"); }
  menu.setAttribute("aria-expanded", "false");
  menu.addEventListener("click", () => {
    const open = body.classList.toggle("side-open");
    menu.setAttribute("aria-expanded", String(open));
    if (open) linkFor(current).focus();
  });
  document.getElementById("side-scrim").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && body.classList.contains("side-open")) { closeDrawer(); menu.focus(); } });

  window.addEventListener("resize", () => { if (current) place(pill, linkFor(current), true); });

  // ---------- start ----------
  body.classList.add("side-init");
  show(pageFromHash(), true);
  requestAnimationFrame(() => requestAnimationFrame(() => body.classList.remove("side-init")));
  window.HUFT_NAV = { show: (p) => { location.hash = p; }, current: () => current };
})();
