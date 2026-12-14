"""'What stands out': short, factual observations from numbers already worked out.
A port of site/insights.js. No maths of its own beyond comparing those numbers."""
from . import fmt as f

RULES = {
    "discountGapPts": 5,        # platforms whose discounts differ by 5+ points
    "lowOsaPct": 80,            # weighted OSA below this
    "lowListingPct": 50,        # dark store listing below this
    "highContributionPct": 25,  # contribution to category above this looks off
    "lowFillRatePct": 85,       # GRN fill rate below this
}


def _max_by(arr, k):
    best = None
    for b in arr:
        if b["m"].get(k) is not None and (best is None or b["m"][k] > best["m"][k]):
            best = b
    return best


def _min_by(arr, k):
    best = None
    for b in arr:
        if b["m"].get(k) is not None and (best is None or b["m"][k] < best["m"][k]):
            best = b
    return best


def build(platforms, all_top, cities, regions, supply):
    """platforms: [{platform, m}] for the picked platforms; all_top: topLine on every platform;
    cities: city table rows; regions: region totals; supply: [{platform, m}] for covered platforms."""
    out = []
    plats = [p for p in platforms or [] if p["m"] and p["m"]["units_sold"] > 0]
    if len(plats) > 1:
        lead = _max_by(plats, "net_sales")
        total = sum(p["m"]["net_sales"] for p in plats)
        out.append({"tone": "info", "icon": "crown", "title": lead["platform"] + " leads net sales",
                    "text": lead["platform"] + " brings " + f.pct(100 * lead["m"]["net_sales"] / total)
                    + " of net sales (" + f.money(lead["m"]["net_sales"]) + ") in the picked filters.",
                    "action": {"type": "platform", "value": lead["platform"]}})
        hi, lo = _max_by(plats, "discount_pct"), _min_by(plats, "discount_pct")
        if hi and lo and hi is not lo and hi["m"]["discount_pct"] - lo["m"]["discount_pct"] >= RULES["discountGapPts"]:
            out.append({"tone": "watch", "icon": "percent", "title": "Discounts differ a lot",
                        "text": hi["platform"] + " gives " + f.pct(hi["m"]["discount_pct"]) + " off MRP against "
                        + f.pct(lo["m"]["discount_pct"]) + " on " + lo["platform"]
                        + ". Check whether the deeper discount is buying more units.",
                        "action": {"type": "platform", "value": hi["platform"]}})
    elif len(plats) == 1 and all_top and all_top["net_sales"]:
        p = plats[0]
        out.append({"tone": "info", "icon": "pie", "title": p["platform"] + "'s share of HUFT sales",
                    "text": p["platform"] + " is " + f.pct(100 * p["m"]["net_sales"] / all_top["net_sales"])
                    + " of HUFT net sales across all platforms in these locations.", "action": None})

    cities = cities or []
    if cities:
        top5 = sum((c["share_of_net_sales_pct"] or 0) for c in cities[:5])
        out.append({"tone": "info", "icon": "pin", "title": cities[0]["city"] + " is the top city",
                    "text": cities[0]["city"] + " makes " + f.pct(cities[0]["share_of_net_sales_pct"]) + " of net sales"
                    + (", and the top 5 cities make " + f.pct(top5) + "." if len(cities) >= 5 else "."),
                    "action": {"type": "city", "value": cities[0]["city"]}})

    regions = [r for r in regions or [] if r["net"] > 0]
    if len(regions) > 1:
        total = sum(r["net"] for r in regions)
        top = regions[0]
        out.append({"tone": "info", "icon": "map", "title": top["region"] + " is the biggest region",
                    "text": top["region"] + " brings " + f.pct(100 * top["net"] / total) + " of net sales ("
                    + f.money(top["net"]) + ").", "action": {"type": "region", "value": top["region"]}})

    osa_low = _min_by(plats, "weighted_osa_pct")
    if osa_low and osa_low["m"]["weighted_osa_pct"] < RULES["lowOsaPct"]:
        w = osa_low["m"]["weighted_osa_pct"]
        out.append({"tone": "watch", "icon": "shelf", "title": "Shelf availability is low on " + osa_low["platform"],
                    "text": osa_low["platform"] + " is out of stock " + f.pct(100 - w) + " of the time (weighted OSA "
                    + f.pct(w) + ", below " + str(RULES["lowOsaPct"]) + "%). Lost shelf time means lost sales even where demand exists.",
                    "action": {"type": "platform", "value": osa_low["platform"]}})
    list_low = _min_by(plats, "ds_listing_pct")
    if list_low and list_low["m"]["ds_listing_pct"] < RULES["lowListingPct"]:
        out.append({"tone": "watch", "icon": "store", "title": "Thin listing on " + list_low["platform"],
                    "text": "HUFT is listed in " + f.pct(list_low["m"]["ds_listing_pct"]) + " of " + list_low["platform"]
                    + " dark stores on average. Wider listing is the first lever for reach.",
                    "action": {"type": "platform", "value": list_low["platform"]}})
    contrib = _max_by(plats, "contribution_pct")
    if contrib and contrib["m"]["contribution_pct"] > RULES["highContributionPct"]:
        out.append({"tone": "watch", "icon": "alert", "title": "Check " + contrib["platform"] + " category size",
                    "text": "HUFT's share of category sales on " + contrib["platform"] + " is "
                    + f.pct(contrib["m"]["contribution_pct"]) + ", far above the rest. Gobble Cube's category size may be "
                    "under-counted there. Confirm before sharing.", "action": None})

    sup = [s for s in supply or [] if s["m"] and s["m"]["units_ordered"] > 0]
    fill_low = None
    for b in sup:
        if b["m"]["grn_fill_rate_pct"] is not None and (fill_low is None or b["m"]["grn_fill_rate_pct"] < fill_low["m"]["grn_fill_rate_pct"]):
            fill_low = b
    if fill_low and fill_low["m"]["grn_fill_rate_pct"] < RULES["lowFillRatePct"]:
        out.append({"tone": "watch", "icon": "truck", "title": fill_low["platform"] + " fill rate is " + f.pct(fill_low["m"]["grn_fill_rate_pct"]),
                    "text": "On closed POs, " + fill_low["platform"] + " received " + f.pct(fill_low["m"]["grn_fill_rate_pct"])
                    + " of units ordered. " + f.whole(fill_low["m"]["units_lost"]) + " units were lost.",
                    "action": {"type": "supply", "value": fill_low["platform"]}})

    return ([x for x in out if x["tone"] == "watch"] + [x for x in out if x["tone"] != "watch"])[:6]
