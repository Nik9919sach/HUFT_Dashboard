// Runs site/trends-calc-tests.js against site/trends-calc.js in Node, no browser needed.
// Prints one line per check and exits 1 if any fails. Used by tests/test_trends_calc.py.
"use strict";
const path = require("path");
const site = path.join(__dirname, "..", "..", "site");
require(path.join(site, "trends-calc.js"));
require(path.join(site, "trends-calc-tests.js"));
let pass = 0, fail = 0;
globalThis.HUFTTrendCalcTests.run(globalThis.HUFTTrendCalc, (name, ok, detail) => {
  if (ok) pass++; else fail++;
  console.log((ok ? "PASS " : "FAIL ") + name + (ok || detail === undefined ? "" : " (" + detail + ")"));
});
console.log(pass + " passed, " + fail + " failed");
process.exit(fail ? 1 : 0);
