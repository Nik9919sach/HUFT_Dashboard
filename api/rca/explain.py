"""The likely reason for one city and variant, its proof and what to do (plan 4.6 and 4.7).

Every cause is supported, ruled out (both with the numbers) or cannot be checked (with what is
missing). It says "likely" and shows the evidence. It never says that one thing caused another."""

LOW_SUPPLY = 0.70        # received or delivered under this share is short
POINTS = 10.0            # availability and listing: a change of this many points counts
OFFER_POINTS = 2.0       # discount
MRP_RISE = 0.02
MARKET = -5.0            # % change of the category, and at least half of the item's own change
ASK = "Needs your input."

CAUSES = {   # key: (side, label for a fall, label for a rise)
    "dispatch": ("HUFT", "HUFT did not dispatch enough", None),
    "received": ("HUFT", "The warehouse received less than usual", None),
    "offer": ("HUFT", "Offer ended or got smaller", "Offer started or got bigger"),
    "discount": ("HUFT", "Deeper discount did not pay back", None),
    "mrp": ("HUFT", "MRP changed", "MRP changed"),
    "osa": ("Platform", "Out of stock in dark stores", "Back in stock in dark stores"),
    "stuck": ("Platform", "Stock reached the warehouse but not the dark stores", None),
    "listing": ("Platform", "Listed in fewer dark stores", "Listed in more dark stores"),
    "category": ("Market", "The whole category fell", "The whole category grew"),
    "competitor": ("Market", "Competitor offer, ads or search rank", "Competitor offer, ads or search rank"),
}
ACTIONS = {  # key: (fix now, stop it next time)
    "dispatch": ("Check HUFT's stock of this variant and send the units still due.", "Raise the safety stock for this variant."),
    "sister": ("Move stock from the sister location the dispatch file mentions.", "Raise the safety stock for this variant."),
    "received": ("Check for POs still open, or raise a new one.", "Bring the PO date forward."),
    "stuck": ("Ask the platform to move stock from the warehouse to this city's dark stores.", "Track availability for this city every week."),
    "osa": ("Ask the platform when the dark stores will be refilled.", "Track availability for this city every week."),
    "listing": ("Ask the platform to list it again in the dark stores it left.", "Check listing after each range change."),
    "offer": ("Review the offer for this variant.", "Put offer end dates in the event calendar."),
    "discount": ("Review how deep the discount is.", "Try new discount depths in a few cities first."),
    "mrp": ("Check the price list with the platform.", "Put MRP changes in the event calendar."),
    "category": ("Watch it. No HUFT action yet.", None),
}
YES, NO, UNKNOWN = "supported", "ruled out", "cannot check"


def _p(v):
    return f"{v:.1f}%"


def _of(part, whole):
    return f"{100 * part / whole:.0f}%"


def _change(old, new):
    return 100 * (new - old) / old if old else 0.0


def _moved(what, old, new, up, missing):
    """Availability and listing: moved by 10 points or more, the way sales moved."""
    if old is None or new is None:
        return UNKNOWN, missing
    hit = (new - old if up else old - new) >= POINTS
    return (YES if hit else NO), f"{what} went from {_p(old)} to {_p(new)}."


def _supply(f, osa):
    """Dispatch, received and stuck. A short supply only explains a fall when the shops ran out too."""
    shops = f"availability was {_p(f['osa1'])}" if f["osa1"] is not None else ""
    got = f["received"] is not None and f["received"] < LOW_SUPPLY * f["usual"]
    text = None if f["received"] is None else (
        f"The city's warehouses received {_of(f['received'], f['usual'])} of their usual units ({f['received']:,.0f} against {f['usual']:,.0f}) in 2 weeks.")
    if f["received"] is None:
        received = UNKNOWN, f["supply_missing"]
    elif got and osa == NO:
        received = NO, f"{text} But the dark stores still had stock, {shops}."
    else:
        received = (YES if got else NO), text

    if f["dispatch_missing"] or not f["asked"]:
        dispatch = UNKNOWN, f["dispatch_missing"] or "No dispatch data."
    else:
        sent = f["delivered"] < LOW_SUPPLY * f["asked"]
        say = f"HUFT delivered {_of(f['delivered'], f['asked'])} of what was asked ({f['delivered']:,.0f} of {f['asked']:,.0f}) in 3 weeks."
        if sent and osa == NO:
            dispatch = NO, f"{say} But the dark stores still had stock, {shops}."
        elif sent and f["received"] is not None and not got:
            dispatch = NO, f"{say} But the warehouses still received {_of(f['received'], f['usual'])} of their usual units."
        else:
            dispatch = (YES if sent else NO), say

    if osa == UNKNOWN:
        stuck = UNKNOWN, "No availability data for one of the periods."
    elif osa == NO:
        stuck = NO, f"The dark stores had stock, {shops}."
    elif f["received"] is None:
        stuck = UNKNOWN, f["supply_missing"]
    else:
        stuck = (NO if got else YES), text
    return dispatch, received, stuck


def _price(f, up):
    """Offer, discount and MRP. The effect of discount is only ever compared, never shown in INR."""
    if None in (f["off0"], f["off1"], f["mrp0"], f["mrp1"]):
        none = UNKNOWN, "It did not sell in one of the periods, so there is no price to compare."
        return none, none, none
    lighter, units = f["off0"] - f["off1"], _change(f["u0"], f["u1"])
    r0, r1 = 1 - f["off0"] / 100, 1 - f["off1"] / 100
    mrp_effect, off_effect = f["u1"] * (f["mrp1"] - f["mrp0"]) * r0, f["u1"] * f["mrp1"] * (r1 - r0)
    units_effect = (f["u1"] - f["u0"]) * f["mrp0"] * r0
    said = f"The discount went from {_p(f['off0'])} to {_p(f['off1'])} and units changed by {units:+.0f}%."
    offer = (-lighter >= OFFER_POINTS and units > 0) if up else (lighter >= OFFER_POINTS and units < 0)
    deeper = -lighter >= OFFER_POINTS and off_effect < min(units_effect, mrp_effect, 0)
    rise = f["mrp1"] / f["mrp0"] - 1
    if up:
        mrp = (rise <= -MRP_RISE and units > 0) or mrp_effect > max(units_effect, off_effect, 0)
    else:
        mrp = (rise >= MRP_RISE and units < 0) or mrp_effect < min(units_effect, off_effect, 0)
    return ((YES if offer else NO), said), ((YES if deeper else NO), said), (
        (YES if mrp else NO), f"MRP went from ₹{f['mrp0']:,.0f} to ₹{f['mrp1']:,.0f} per unit and units changed by {units:+.0f}%.")


def _category(f, up):
    if not f["category0"] or f["category1"] is None:
        return UNKNOWN, "No category sales for one of the periods."
    cat, own = _change(f["category0"], f["category1"]), _change(f["n0"], f["n1"])
    hit = (cat >= -MARKET if up else cat <= MARKET) and abs(cat) >= abs(own) / 2
    return (YES if hit else NO), f"The category's sales in this city changed by {cat:+.0f}%, this variant's by {own:+.0f}%."


def _rank(key, f):
    """Which supported cause to name first. Availability and listing come first when they moved enough
    to explain at least half of the change in units, and last when they did not."""
    pair = ("listing0", "listing1") if key == "listing" else ("osa0", "osa1")
    if key in ("dispatch", "received", "stuck", "osa", "listing"):
        if None in (f[pair[0]], f[pair[1]]):
            return 1, 0
        moved = abs(_change(f[pair[0]], f[pair[1]])) if f[pair[0]] else 100.0
        return (0 if moved >= abs(_change(f["u0"], f["u1"])) / 2 else 3), -moved
    return (2 if key == "category" else 1), 0


def _ladder(f, state, likely):
    """Why, and why again, until the data ends."""
    if likely not in ("dispatch", "received", "stuck", "osa"):
        return []
    steps = [("Why did sales fall?", f"Units went from an expected {f['u0']:,.0f} to {f['u1']:,.0f}.")]
    if f["osa0"] is not None and f["osa1"] is not None:
        steps.append(("Why fewer units?", f"Availability went from {_p(f['osa0'])} to {_p(f['osa1'])}."))
    if f["received"] is None:
        steps.append(("Why was it out of stock?", f"Cannot check. {f['supply_missing']}"))
        if state["dispatch"] != YES:
            return steps
    else:
        steps.append(("Why was it out of stock?", f"The city's warehouses received {_of(f['received'], f['usual'])} of their usual units."))
        if likely == "stuck":
            return steps + [("Why did it not reach the dark stores?", ASK)]
    if state["dispatch"] == UNKNOWN:
        return steps + [("Why did they receive less?", f"Cannot check. {f['dispatch_missing']}")]
    steps.append(("Why did they receive less?", f"HUFT delivered {_of(f['delivered'], f['asked'])} of what was asked."))
    if state["dispatch"] != YES:
        return steps + [("Why did the rest not arrive?", ASK)]
    if f["stock_status"] or f["remark"]:
        said = " and ".join(f'"{x}"' for x in (f["stock_status"], f["remark"]) if x)
        steps.append(("Why did HUFT deliver less?", f"The dispatch file says {said}."))
    return steps + [("Why was it short?", ASK)]


def explain(f):
    """f: evidence.facts. The causes with their proof, the likely one, the ladder and the action."""
    up = f["n1"] > f["n0"]
    found = {"osa": _moved("Availability", f["osa0"], f["osa1"], up, "No availability data for one of the periods."),
             "listing": _moved("Listing in dark stores", f["listing0"], f["listing1"], up, "No listing data for one of the periods."),
             "category": _category(f, up), "competitor": (UNKNOWN, "There is no data on this. Needs your input.")}
    found["offer"], found["discount"], found["mrp"] = _price(f, up)
    if up:
        del found["discount"]
    else:
        found["dispatch"], found["received"], found["stuck"] = _supply(f, found["osa"][0])
    state = {k: v[0] for k, v in found.items()}
    yes = [k for k in CAUSES if state.get(k) == YES]
    # "Out of stock" is a step on the way when a deeper reason is known.
    deep = next((k for k in ("dispatch", "received", "stuck") if k in yes), None)
    named = sorted((k for k in yes if not (deep and k in ("osa", "received", "stuck") and k != deep)), key=lambda k: _rank(k, f))
    likely = named[0] if named else None
    order = {YES: 0, UNKNOWN: 2, NO: 1}
    first = {k: i for i, k in enumerate(named)}
    keys = sorted(found, key=lambda k: (order[state[k]], first.get(k, 99), list(CAUSES).index(k)))

    def label(k):
        return CAUSES[k][2 if up else 1]
    now, later = ACTIONS["sister" if likely == "dispatch" and "sister" in (f["remark"] or "") else likely] if likely else (ASK, None)
    pos = [po for w in f["warehouses"] for po in w["pos"]]
    if likely == "received" and pos:
        now = f"Chase the short POs ({', '.join(pos[:5])}) or raise a new one."
    if likely and up:       # a rise from a bigger offer can still cost margin (client review C5)
        now, later = ("Review whether the bigger offer paid off, and check that stock can keep up." if likely == "offer"
                      else "No action needed. Check that stock can keep up."), None
    return {"likely": {"key": likely, "label": label(likely), "side": CAUSES[likely][0]} if likely else None,
            "sentence": f"Likely reason: {label(likely)}. {found[likely][1]}" if likely else
            f"Nothing we can check explains it. {ASK}",
            "causes": [{"key": k, "side": CAUSES[k][0], "label": label(k), "state": state[k], "text": found[k][1]} for k in keys],
            "ladder": [{"question": q, "answer": a} for q, a in ([] if up else _ladder(f, state, likely))],
            "warehouses": f["warehouses"], "warehouse_note": f["supply_missing"], "supply_until": f["until"],
            "action": {"now": now, "next": later}}
