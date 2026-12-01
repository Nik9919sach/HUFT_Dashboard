// UI check: opens every card pop-up and every city pop-up and reports layout problems
// (sideways overflow, cut-off text, inner scroll). Run in the browser console on
// index.html, or from a test runner:  await window.HUFT_UI_CHECK()
window.HUFT_UI_CHECK = async function () {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const out = [];
  const vw = document.documentElement.clientWidth;
  const pageOverflow = document.documentElement.scrollWidth > vw + 1;
  function check(label) {
    const m = document.querySelector("#detail-modal .modal");
    const sc = m.querySelector(".detail-scroll");
    const wide = [...m.querySelectorAll("*")].filter((e) => e.scrollWidth > e.clientWidth + 1 && !e.closest(".mini-wrap") &&
      getComputedStyle(e).overflowX !== "visible").map((e) => e.className).slice(0, 3);
    const cut = [...m.querySelectorAll(".bd-val, .bd-pct, .bd-name > span:last-child, .stat-v, .detail-head h3")]
      .filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent).slice(0, 3);
    const box = m.getBoundingClientRect();
    out.push({ label, innerScroll: sc ? sc.scrollHeight - sc.clientHeight : 0, wide, cut, offScreen: box.right > vw + 1 || box.left < -1 });
    document.getElementById("detail-close").click();
  }
  const cards = [...document.querySelectorAll(".card.clickable")].map((c) => c.dataset.card);
  for (const key of cards) {
    document.querySelector('.card[data-card="' + key + '"]').click();
    await wait(120);
    check(key);
    await wait(40);
  }
  for (const sel of ["#city-table tbody tr", "#oos-table tbody tr", "#wh-table tbody tr"]) {
    const row = document.querySelector(sel);
    if (!row) continue;
    row.click();
    await wait(120);
    check(sel + " (" + row.dataset.city + ")");
    await wait(40);
  }
  const problems = out.filter((o) => o.wide.length || o.cut.length || o.offScreen);
  return { width: vw, pageOverflow, dialogs: out.length, problems, innerScroll: out.filter((o) => o.innerScroll > 0).map((o) => o.label + " " + o.innerScroll + "px") };
};
