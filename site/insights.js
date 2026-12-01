// "What stands out": short, factual observations built from the numbers on the page.
// Pure function: takes the computed metrics, returns a list. No maths of its own
// beyond comparing numbers that metrics.js already worked out.
(function (global) {
  "use strict";

  // Thresholds for "watch" items. Simple, visible, easy to change.
  const RULES = {
    discountGapPts: 5,        // platforms whose discounts differ by 5+ points
    lowOsaPct: 80,            // weighted OSA below this
    lowListingPct: 50,        // dark store listing below this
    highContributionPct: 25,  // contribution to category above this looks off
    lowFillRatePct: 85,       // GRN fill rate below this
  };

  function build(ctx) {
    const f = ctx.fmt;
    const out = [];
    const plats = (ctx.platforms || []).filter((p) => p.m && p.m.units_sold > 0);
    const multi = plats.length > 1;
    const maxBy = (arr, k) => arr.reduce((a, b) => (b.m[k] != null && (a == null || b.m[k] > a.m[k]) ? b : a), null);
    const minBy = (arr, k) => arr.reduce((a, b) => (b.m[k] != null && (a == null || b.m[k] < a.m[k]) ? b : a), null);

    if (multi) {
      const lead = maxBy(plats, "net_sales");
      const total = plats.reduce((s, p) => s + p.m.net_sales, 0);
      out.push({ tone: "info", icon: "crown", title: lead.platform + " leads net sales",
        text: lead.platform + " brings " + f.pct(100 * lead.m.net_sales / total) + " of net sales (" + f.money(lead.m.net_sales) + ") in the picked filters.",
        action: { type: "platform", value: lead.platform } });
      const hi = maxBy(plats, "discount_pct"), lo = minBy(plats, "discount_pct");
      if (hi && lo && hi !== lo && hi.m.discount_pct - lo.m.discount_pct >= RULES.discountGapPts) {
        out.push({ tone: "watch", icon: "percent", title: "Discounts differ a lot",
          text: hi.platform + " gives " + f.pct(hi.m.discount_pct) + " off MRP against " + f.pct(lo.m.discount_pct) + " on " + lo.platform + ". Check whether the deeper discount is buying more units.",
          action: { type: "platform", value: hi.platform } });
      }
    } else if (plats.length === 1 && ctx.allTop && ctx.allTop.net_sales) {
      const p = plats[0];
      out.push({ tone: "info", icon: "pie", title: p.platform + "'s share of HUFT sales",
        text: p.platform + " is " + f.pct(100 * p.m.net_sales / ctx.allTop.net_sales) + " of HUFT net sales across all platforms in these locations.", action: null });
    }

    const cities = ctx.cities || [];
    if (cities.length) {
      const top5 = cities.slice(0, 5).reduce((s, c) => s + (c.share_of_net_sales_pct || 0), 0);
      out.push({ tone: "info", icon: "pin", title: cities[0].city + " is the top city",
        text: cities[0].city + " makes " + f.pct(cities[0].share_of_net_sales_pct) + " of net sales" +
          (cities.length >= 5 ? ", and the top 5 cities make " + f.pct(top5) + "." : "."),
        action: { type: "city", value: cities[0].city } });
    }

    const regions = (ctx.regions || []).filter((r) => r.net > 0);
    if (regions.length > 1) {
      const total = regions.reduce((s, r) => s + r.net, 0);
      const top = regions[0];
      out.push({ tone: "info", icon: "map", title: top.region + " is the biggest region",
        text: top.region + " brings " + f.pct(100 * top.net / total) + " of net sales (" + f.money(top.net) + ").",
        action: { type: "region", value: top.region } });
    }

    const osaLow = minBy(plats, "weighted_osa_pct");
    if (osaLow && osaLow.m.weighted_osa_pct < RULES.lowOsaPct) {
      out.push({ tone: "watch", icon: "shelf", title: "Shelf availability is low on " + osaLow.platform,
        text: osaLow.platform + " is out of stock " + f.pct(100 - osaLow.m.weighted_osa_pct) + " of the time (weighted OSA " + f.pct(osaLow.m.weighted_osa_pct) + ", below " + RULES.lowOsaPct + "%). Lost shelf time means lost sales even where demand exists.",
        action: { type: "platform", value: osaLow.platform } });
    }
    const listLow = minBy(plats, "ds_listing_pct");
    if (listLow && listLow.m.ds_listing_pct < RULES.lowListingPct) {
      out.push({ tone: "watch", icon: "store", title: "Thin listing on " + listLow.platform,
        text: "HUFT is listed in " + f.pct(listLow.m.ds_listing_pct) + " of " + listLow.platform + " dark stores on average. Wider listing is the first lever for reach.",
        action: { type: "platform", value: listLow.platform } });
    }
    const contrib = maxBy(plats, "contribution_pct");
    if (contrib && contrib.m.contribution_pct > RULES.highContributionPct) {
      out.push({ tone: "watch", icon: "alert", title: "Check " + contrib.platform + " category size",
        text: "HUFT's share of category sales on " + contrib.platform + " is " + f.pct(contrib.m.contribution_pct) + ", far above the rest. Gobble Cube's category size may be under-counted there. Confirm before sharing.",
        action: null });
    }

    const sup = (ctx.supply || []).filter((s) => s.m && s.m.units_ordered > 0);
    const fillLow = sup.reduce((a, b) => (b.m.grn_fill_rate_pct != null && (a == null || b.m.grn_fill_rate_pct < a.m.grn_fill_rate_pct) ? b : a), null);
    if (fillLow && fillLow.m.grn_fill_rate_pct < RULES.lowFillRatePct) {
      out.push({ tone: "watch", icon: "truck", title: fillLow.platform + " fill rate is " + f.pct(fillLow.m.grn_fill_rate_pct),
        text: "On closed POs, " + fillLow.platform + " received " + f.pct(fillLow.m.grn_fill_rate_pct) + " of units ordered. " + f.whole(fillLow.m.units_lost) + " units were lost.",
        action: { type: "supply", value: fillLow.platform } });
    }

    // Watch items first, then the rest, at most six.
    return out.filter((x) => x.tone === "watch").concat(out.filter((x) => x.tone !== "watch")).slice(0, 6);
  }

  global.HUFTInsights = { build: build, RULES: RULES };
})(typeof window !== "undefined" ? window : globalThis);
