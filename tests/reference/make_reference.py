"""Phase 0: save the current JavaScript's answers as the reference the API must match.

Run from the project root (needs site/summaries/ built, Git, and Playwright with Chromium).
The page's code is taken from REFERENCE_COMMIT; the data from the current site/summaries/:
    python -m tests.reference.make_reference

It opens the real page in a headless browser, waits for all dates to load, then runs
HUFTMetrics / HUFTTrends / HUFTInsights in the page for a list of filter cases (the same
functions the page's render() calls) and writes tests/reference/reference.json.
The file holds client-derived numbers, so it is kept out of Git like site/summaries/.
Delete nothing by hand: re-running overwrites it.
"""
import functools
import http.server
import io
import json
import subprocess
import tarfile
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
OUT = Path(__file__).with_name("reference.json")
# The page now asks the API for its numbers, so the reference comes from the last commit
# whose page still worked them out in the browser (site/metrics.js, insights.js, trends.js).
REFERENCE_COMMIT = "4d26e14"

JS = r"""
(specs) => {
  const S = window.HUFT_STATE, M = window.HUFTMetrics, T = window.HUFTTrends, I = window.HUFTInsights, UI = window.HUFT_UI;
  const ORDER = ["Blinkit", "Zepto", "Instamart"], REGIONS = ["North", "South", "East", "West", "Other"];
  const regionOf = (c) => (S.geo[c] ? S.geo[c][1] : "Other");
  const citiesInRegion = (r) => S.allCities.filter((c) => regionOf(c) === r);
  const uniq = (a) => Array.from(new Set(a));
  const allBrands = new Set(S.products.map((x) => x.brand)), allCats = new Set(S.products.map((x) => x.category));

  // Mirrors app.js productFilter().
  function productFilter(platforms, pickBrands, pickCats, pickVariants) {
    const live = S.products.filter((x) => platforms.includes(x.platform));
    const pb = new Set(pickBrands || allBrands), pc = new Set(pickCats || allCats);
    const vb = uniq(live.map((x) => x.brand));
    const vc = uniq(live.filter((x) => pb.has(x.brand)).map((x) => x.category));
    const vv = live.filter((x) => pb.has(x.brand) && pc.has(x.category));
    const pv = pickVariants ? new Set(pickVariants.map(String)) : null;
    const eff = vv.filter((x) => !pv || pv.has(String(x.product)));
    if (eff.length === live.length) return { products: null };
    return { products: eff.map((x) => x.product),
      brands: vb.every((b) => pb.has(b)) ? null : vb.filter((b) => pb.has(b)),
      categories: vc.every((c) => pc.has(c)) ? null : vc.filter((c) => pc.has(c)) };
  }
  function resolve(spec) {
    const platforms = ORDER.filter((p) => (spec.platforms || ORDER).includes(p));
    let cities = null;
    if (spec.region) cities = citiesInRegion(spec.region);
    else if (spec.cities) cities = spec.cities;
    const pf = productFilter(platforms, spec.brands, spec.categories, spec.variants);
    return Object.assign({ platforms, cities, from: spec.from, to: spec.to }, pf);
  }
  const body = (f) => ({ from: f.from, to: f.to, platforms: f.platforms, cities: f.cities,
    brands: f.brands === undefined ? null : f.brands, categories: f.categories === undefined ? null : f.categories,
    products: f.products ? f.products.map(String) : null });

  function regionTotals(filters) {
    const byRegion = new Map();
    M.applyFilters(S.records.rows, filters).forEach((r) => {
      const g = regionOf(r.city);
      const t = byRegion.get(g) || { net: 0, units: 0, cities: new Set() };
      t.net += r.net_sales; t.units += r.units; if (r.units > 0) t.cities.add(r.city);
      byRegion.set(g, t);
    });
    return REGIONS.filter((g) => byRegion.has(g) && byRegion.get(g).net > 0)
      .map((g) => ({ region: g, net: byRegion.get(g).net, units: byRegion.get(g).units, cities: byRegion.get(g).cities.size }))
      .sort((a, b) => b.net - a.net);
  }
  const withCities = (filters, cities) => Object.assign({}, filters, { cities: filters.cities ? cities.filter((c) => filters.cities.includes(c)) : cities });

  function home(f) {
    const top = M.topLine(S.records, f);
    const perPlatform = f.platforms.map((p) => ({ platform: p, m: M.topLine(S.records, Object.assign({}, f, { platforms: [p] })) }));
    const allSales = M.topLine(S.records, Object.assign({}, f, { platforms: S.platforms.slice() }));
    const supplyPer = {};
    f.platforms.forEach((p) => { if (S.supplyPlatforms.includes(p)) supplyPer[p] = M.supplyTopLine(S.supply, Object.assign({}, f, { platforms: [p] })); });
    const covered = f.platforms.filter((p) => S.supplyPlatforms.includes(p));
    const supplyTop = M.supplyTopLine(S.supply, Object.assign({}, f, { platforms: covered }));
    const cityRows = M.cityTable(S.records, f);
    const unitsBy = {}; perPlatform.forEach((p) => { unitsBy[p.platform] = p.m.units_sold; });
    const mix = M.platformMixOf(f.platforms, (p) => unitsBy[p], () => allSales.units_sold);
    const unitsPicked = perPlatform.reduce((s, p) => s + p.m.units_sold, 0);
    perPlatform.forEach((p) => { p.m.platform_mix = unitsPicked ? 100 * p.m.units_sold / unitsPicked : null; });
    top.platform_mix = mix.headline;
    const regions = regionTotals(f);
    const regionTop = REGIONS.map((r) => ({ region: r, cities: citiesInRegion(r).length,
      m: M.topLine(S.records, withCities(f, citiesInRegion(r))) })).filter((x) => x.cities > 0);
    const cityTop = cityRows.slice(0, 6).map((c) => ({ city: c.city, m: M.topLine(S.records, Object.assign({}, f, { cities: [c.city] })) }));
    const supplyCities = M.supplyCityTable(S.supply, Object.assign({}, f, { platforms: covered }));
    const supplyRegionTop = REGIONS.map((r) => ({ region: r, m: M.supplyTopLine(S.supply, Object.assign(withCities(f, citiesInRegion(r)), { platforms: covered })) }));
    // As app.js render(): nothing picked shows no insights.
    const nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0);
    const insights = nothing ? [] : I.build({ fmt: UI.FMT, platforms: perPlatform, allTop: allSales, cities: cityRows, regions,
      supply: covered.map((p) => ({ platform: p, m: supplyPer[p] })) });
    return { top, perPlatform, allSales, mix, supplyPer, supplyTop, covered, cityRows, regions, regionTop, cityTop,
      platformTable: M.platformTable(S.records, f), supplyPlatformTable: M.supplyPlatformTable(S.supply, Object.assign({}, f, { platforms: covered })),
      supplyCities, supplyRegionTop, insights };
  }

  function trends(f, grain, from, to) {
    const inRange = (list) => list.filter((d) => d >= from && d <= to);
    const months = (dates) => T.monthsCovered(inRange(dates));
    const gated = (dates) => grain === "month" && months(dates) < T.MIN_MONTHS;
    const sPeriods = gated(S.salesDates) ? [] : T.periods(S.salesDates, grain, from, to);
    const uPeriods = gated(S.supplyDates) ? [] : T.periods(S.supplyDates, grain, from, to);
    const supplyPicked = f.platforms.filter((p) => S.supplyPlatforms.includes(p));
    const nothing = f.platforms.length === 0 || (f.cities && f.cities.length === 0) || (f.products && f.products.length === 0);
    const sales = sPeriods.length && !nothing ? T.salesSeries(S.records, f, sPeriods, S.platforms) : [];
    const supply = uPeriods.length && supplyPicked.length ? T.supplySeries(S.supply, f, uPeriods, S.supplyPlatforms) : [];
    return { grain, from, to, sales_months: months(S.salesDates), supply_months: months(S.supplyDates),
      sPeriods, uPeriods, sales, supply };
  }

  const out = { dates: { sales: S.salesDates, supply: S.supplyDates }, platforms: S.platforms, supplyPlatforms: S.supplyPlatforms,
    allCities: S.allCities, cases: [] };
  specs.forEach((spec) => {
    const f = resolve(spec);
    const c = { name: spec.name, request: body(f), home: home(f), trends: [] };
    (spec.trends || []).forEach((t) => c.trends.push(trends(f, t.grain, t.from, t.to)));
    out.cases.push(c);
  });
  return out;
}
"""


def specs():
    products = json.loads((SITE / "summaries" / "products.json").read_text(encoding="utf-8"))
    cols = products["columns"]
    rows = [dict(zip(cols, r)) for r in products["rows"]]
    from collections import Counter
    # A brand sold on every platform, with the most variants.
    per_brand = Counter(r["brand"] for r in rows)
    brand = max((b for b in per_brand if {r["platform"] for r in rows if r["brand"] == b} >= {"Blinkit", "Zepto", "Instamart"}),
                key=lambda b: per_brand[b])
    # A category with several brands.
    cat = max({r["category"] for r in rows}, key=lambda c: len({r["brand"] for r in rows if r["category"] == c}))
    blinkit_brand = brand
    # The biggest brand x category group on Blinkit: picking part of it makes listing an estimate.
    groups = Counter((r["brand"], r["category"]) for r in rows if r["platform"] == "Blinkit")
    gb, gc = groups.most_common(1)[0][0]
    group_rows = [r for r in rows if r["platform"] == "Blinkit" and r["brand"] == gb and r["category"] == gc]
    one_blinkit = group_rows[0]
    one_zepto = next(r for r in rows if r["platform"] == "Zepto" and r["brand"] == brand)
    two_in_group = [r["product"] for r in group_rows[:2]]
    whole_group = [r["product"] for r in group_rows]
    geo = json.loads((SITE / "summaries" / "geo.json").read_text(encoding="utf-8"))
    cities = sorted(geo["cities"])
    big = [c for c in ("Mumbai", "Delhi", "Bengaluru") if c in geo["cities"]] or cities[:3]

    D1, D30 = "2026-10-01", "2026-10-30"
    WEEK, PART, ALL, WIDE = ("2026-10-05", "2026-10-11"), ("2026-10-03", "2026-10-09"), (D1, D30), ("2026-09-15", D30)
    TR = [{"grain": "day", "from": D1, "to": D30}, {"grain": "week", "from": D1, "to": D30},
          {"grain": "week", "from": PART[0], "to": PART[1]}, {"grain": "month", "from": D1, "to": D30},
          {"grain": "day", "from": WIDE[0], "to": WIDE[1]}]
    TR2 = [{"grain": "day", "from": WEEK[0], "to": WEEK[1]}, {"grain": "week", "from": D1, "to": D30}]

    def S(name, dates, trends=None, **kw):
        return dict(name=name, **{"from": dates[0], "to": dates[1]}, trends=trends or [], **kw)

    return [
        S("all_1oct", (D1, D1), TR2),
        S("all_30oct", (D30, D30)),
        S("all_week", WEEK, TR),
        S("all_part_week", PART),
        S("all_30days", ALL, TR),
        S("all_wide_dates", WIDE, TR2),
        S("blinkit_30days", ALL, TR2, platforms=["Blinkit"]),
        S("zepto_30days", ALL, TR2, platforms=["Zepto"]),
        S("instamart_30days", ALL, TR2, platforms=["Instamart"]),
        S("blinkit_zepto_1oct", (D1, D1), TR2, platforms=["Blinkit", "Zepto"]),
        S("blinkit_instamart_week", WEEK, platforms=["Blinkit", "Instamart"]),
        S("no_platform", ALL, TR2, platforms=[]),
        S("one_city_30days", ALL, TR2, cities=[big[0]]),
        S("three_cities_week", WEEK, cities=big),
        S("no_city", ALL, TR2, cities=[]),
        S("north_region_30days", ALL, TR2, region="North"),
        S("south_region_1oct", (D1, D1), region="South"),
        S("region_other_30days", ALL, region="Other"),
        S("region_east_blinkit", WEEK, region="East", platforms=["Blinkit"]),
        S("brand_30days", ALL, TR2, brands=[brand]),
        S("brand_1oct", (D1, D1), brands=[brand]),
        S("brand_week_zepto_instamart", WEEK, platforms=["Zepto", "Instamart"], brands=[brand]),
        S("category_30days", ALL, TR2, categories=[cat]),
        S("category_1oct", (D1, D1), categories=[cat]),
        S("brand_and_category", ALL, brands=[brand], categories=[cat]),
        S("single_variant_blinkit_30days", ALL, TR2, platforms=["Blinkit"], variants=[one_blinkit["product"]]),
        S("single_variant_blinkit_1oct", (D1, D1), platforms=["Blinkit"], variants=[one_blinkit["product"]]),
        S("single_variant_zepto_week", WEEK, platforms=["Zepto"], variants=[one_zepto["product"]]),
        S("single_variant_all_platforms", ALL, variants=[one_blinkit["product"]]),
        S("part_of_group_blinkit", ALL, TR2, platforms=["Blinkit"], variants=two_in_group),
        S("whole_brand_on_blinkit", ALL, TR2, platforms=["Blinkit"], brands=[blinkit_brand]),
        S("whole_brand_on_blinkit_1oct", (D1, D1), platforms=["Blinkit"], brands=[blinkit_brand]),
        S("whole_brand_all_platforms_week", WEEK, brands=[blinkit_brand]),
        S("brand_one_city_week", WEEK, brands=[brand], cities=[big[0]]),
        S("variant_in_region_30days", ALL, platforms=["Blinkit"], region="North", variants=[one_blinkit["product"]]),
        S("no_variant", ALL, TR2, variants=[]),
        S("whole_group_blinkit_variants", ALL, platforms=["Blinkit"], variants=whole_group),
        S("brand_two_brands_30days", ALL, brands=sorted({r["brand"] for r in rows})[:2]),
        S("part_week_blinkit_city", PART, platforms=["Blinkit"], cities=[big[-1]]),
    ]


def main():
    from playwright.sync_api import sync_playwright

    tmp = tempfile.TemporaryDirectory()
    tar = subprocess.run(["git", "archive", "--format=tar", REFERENCE_COMMIT, "site"],
                         cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(tmp.name, filter="data")
    old_site = Path(tmp.name) / "site"

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def translate_path(self, path):
            # Data files come from the real site/summaries/ (gitignored, not in the archive).
            if path.split("?")[0].startswith("/summaries/"):
                self.directory = str(SITE)
            return super().translate_path(path)
    handler = functools.partial(Quiet, directory=str(old_site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.wait_for_function("window.HUFT_FULL_MS", timeout=180_000)
        result = page.evaluate(JS, specs())
        browser.close()
    server.shutdown()
    tmp.cleanup()
    if errors:
        raise SystemExit("page errors: " + "; ".join(errors))
    OUT.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(result['cases'])} cases, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
