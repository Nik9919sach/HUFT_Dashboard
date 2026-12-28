// Checks site/look.js in Node: page dates, change chips, the small shapes. Used by tests/test_look.py.
"use strict";
const path = require("path");
const L = require(path.join(__dirname, "..", "..", "site", "look.js"));
let pass = 0, fail = 0;
function check(name, ok, detail) {
  if (ok) pass++; else fail++;
  console.log((ok ? "PASS " : "FAIL ") + name + (ok ? "" : " (" + JSON.stringify(detail) + ")"));
}
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const days = (from, n) => Array.from({ length: n }, (_, i) => L.addDays(from, i));

// Home: the latest week
const oct = days("2026-10-01", 90);                       // 1 Oct to 29 Dec 2026
check("latest week ends on the last day", eq(L.latestWeek(oct), { from: "2026-12-23", to: "2026-12-29" }), L.latestWeek(oct));
check("latest week never starts before the data", eq(L.latestWeek(days("2026-10-01", 3)), { from: "2026-10-01", to: "2026-10-03" }));
check("no dates, no week", L.latestWeek([]) === null);
// Trends: the latest month
check("latest month is the last day's month", eq(L.latestMonth(oct), { from: "2026-12-01", to: "2026-12-29" }), L.latestMonth(oct));
const toJan3 = days("2026-10-01", 95);                    // ends 3 Jan 2027: only 3 days in January
check("a month with under 7 days uses the last 30 days", eq(L.latestMonth(toJan3), { from: "2026-12-05", to: "2027-01-03" }), L.latestMonth(toJan3));
check("latest month never starts before the data", eq(L.latestMonth(days("2026-10-01", 5)), { from: "2026-10-01", to: "2026-10-05" }));
// Previous period
check("previous 7 days", eq(L.previousRange("2026-12-23", "2026-12-29"), { from: "2026-12-16", to: "2026-12-22", days: 7 }));
check("previous day", eq(L.previousRange("2026-10-01", "2026-10-01"), { from: "2026-09-30", to: "2026-09-30", days: 1 }));
// Change chip
check("money up is good", eq(L.change({ fmt: "money" }, 110, 100), { text: "▲ 10.0%", tone: "good", diff: 10 }));
check("lower is better turns red when up", L.change({ fmt: "whole", lowerBetter: true }, 120, 100).tone === "bad");
check("percent moves in points", L.change({ fmt: "pct" }, 92, 90).text === "▲ 2.0 pts");
check("neutral is grey", L.change({ fmt: "pct", neutral: true }, 20, 25).tone === "flat");
check("tiny change says no change", L.change({ fmt: "money" }, 100.01, 100).text === "No change");
check("nothing before, no chip", L.change({ fmt: "money" }, 100, null) === null && L.change({ fmt: "money" }, 100, 0) === null);
check("big change has no decimals", L.change({ fmt: "whole" }, 450, 100).text === "▲ 350%");
// Shapes
const sp = L.sparkPath([1, 2, 3], 100, 26, 2);
check("spark runs edge to edge", sp && sp.line.startsWith("M0.00,24.00") && sp.x === 100 && sp.y === 2, sp);
check("spark keeps gaps", L.sparkPath([1, null, 3, 4], 100, 26).line.split("M").length === 3);
check("one point is no line", L.sparkPath([5], 100, 26) === null && L.sparkPath([], 100, 26) === null);
check("flat line sits in the middle", L.sparkPath([4, 4], 100, 26, 3).y === 13);
check("bars: last 7, tallest is 1", eq(L.barHeights([1, 2, 3, 4, 5, 6, 7, 8], 7).length, 7) && L.barHeights([1, 2, 4], 7)[2] === 1);
check("bars: a gap is a stub", L.barHeights([4, null, 2], 7)[1] === 0.06);
check("ring share is clamped", L.ringShare(150) === 1 && L.ringShare(-5) === 0 && L.ringShare(40) === 0.4 && L.ringShare(null) === 0);
// The Home look switch
check("look from the address", L.homeLook("?look=c", "a") === "c" && L.homeLook("?x=1&look=A", "c") === "a");
check("look remembered, A by default", L.homeLook("", "c") === "c" && L.homeLook("", null) === "a" && L.homeLook("?look=z", null) === "a");

console.log(pass + " passed, " + fail + " failed");
process.exit(fail ? 1 : 0);
