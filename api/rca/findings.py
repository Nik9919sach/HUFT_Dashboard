"""One line for each case on the list: what moved net sales and where (client review L1 and L4, 30 Dec 2026).

It is worked out from a saved result, so a case saved before this line existed still gets one without
Run again. It names the drivers of the net sales tree and the biggest city and region that moved the
same way as the total. It never says why."""

DRIVERS = {   # tree key: (words for a rise, words for a fall)
    "orders": ("More cities with sales", "Fewer cities with sales"),
    "atq": ("More units per city", "Fewer units per city"),
    "asp": ("Higher selling prices", "Lower selling prices"),
}
SMALL = 0.20     # a driver is named when it moved at least this share of the gap
MOST = 2         # and at most this many are named


def amount(v):
    """₹9.17 lakh from 1 lakh up, ₹63,233 below."""
    a = abs(v)
    return f"₹{a / 1e5:.2f} lakh" if a >= 1e5 else f"₹{a:,.0f}"


def _top(rows, gap):
    same = [r for r in rows if r.get("gap") and r["gap"] * gap > 0 and r.get("label")]
    return max(same, key=lambda r: abs(r["gap"]), default=None)


def findings(result):
    """{finding, unusual_cities, unusual_variants} for a saved result, or None when the case did not run."""
    if not result:
        return None
    gap = result["expected"].get("gap") or 0.0
    said = []
    if gap:
        tree = {b["key"]: b for b in result.get("tree") or []}
        moved = [(abs(tree[k]["effect"]), k) for k in DRIVERS if tree.get(k, {}).get("effect") and abs(tree[k]["effect"]) >= SMALL * abs(gap)]
        for _, k in sorted(moved, reverse=True)[:MOST]:
            e = tree[k]["effect"]
            said.append(f"{DRIVERS[k][0]} added {amount(e)}." if e > 0 else f"{DRIVERS[k][1]} took away {amount(e)}.")
        levels = {lv["by"]: lv["rows"] for lv in result.get("levels") or []}
        city, region = _top(levels.get("city", []), gap), _top(levels.get("region", []), gap)
        word = "rise" if gap > 0 else "fall"
        if city and region and city.get("region") == region["label"]:
            said.append(f"{city['label']}, in the {region['label']} region, led the {word}.")
        elif city and region:
            said.append(f"{city['label']} and the {region['label']} region led the {word}.")
        elif city or region:
            said.append(f"{(city or region)['label']} led the {word}.")
    movers = result.get("movers") or {}
    return {"finding": " ".join(said), "unusual_cities": len(movers.get("city") or []),
            "unusual_variants": len(movers.get("variant") or [])}
