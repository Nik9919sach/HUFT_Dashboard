"""PO, GRN and stock files for Blinkit, Zepto and Instamart.

One simulation per platform. Every day a batch of PO lines is raised, sized so that over
time the units received roughly track the units sold (docs/generator-profile.md, "one thing
to decide"). Each line gets a lead time, a fate (delivered, delivered short, or failed) and
a quantity received. The files for day t are snapshots of that history as of day t, in
the layout of the real dump. Nothing in a line depends on the number of days asked for, so
day 3 of a 3 day run is identical to day 3 of a 30 day run.

PO lines copy real lines (same facility, SKU, prices, taxes) so names and prices stay real.
"""
import numpy as np
import pandas as pd

from . import config as C
from .sales import rng_for

DAY = pd.Timedelta(days=1)


def _ints(series):
    return pd.to_numeric(series, errors="coerce").fillna(0).astype(int).to_numpy()


def _money(values):
    return pd.Series(np.round(values, 2)).map(lambda v: f"{v:.2f}").to_numpy()


class Sim:
    """PO line history for one platform."""

    def __init__(self, name, templates, qty_col, facility_col, d1, growth, start, seed, sku_col):
        self.name, self.t, self.qty_col, self.facility_col = name, templates, qty_col, facility_col
        # one PO line per facility and SKU per day: map every real line to its first twin
        key = templates[facility_col].astype(str) + "|" + templates[sku_col].astype(str).str.upper()
        first = pd.Series(np.arange(len(templates))).groupby(key.to_numpy()).transform("min").to_numpy()
        self.canon = first
        self.d1, self.growth, self.start, self.seed = d1, growth, pd.Timestamp(start), seed
        self.cfg = C.PLATFORMS_SUPPLY[name]
        self.tq = np.maximum(_ints(templates[qty_col]), 1)
        self._cache = {}
        # The warehouse that runs short in config.WAREHOUSE_SHORT: the one with the most PO units.
        by_fac = pd.Series(self.tq).groupby(templates[facility_col].to_numpy()).sum()
        self.short_facility = by_fac.sort_values(ascending=False, kind="stable").index[0] if len(by_fac) else None
        pf, pfull = self.cfg["p_fail"], self.cfg["p_full"]
        # expected share of ordered units that arrive
        self.eff = (1 - pf) * (pfull + (1 - pfull) * float(np.mean(C.PARTIAL_FILL_RANGE)))

    def batch(self, o):
        """PO lines raised on offset o (0 = first day of the run). Same answer every time."""
        if o in self._cache:
            return self._cache[o]
        rng = rng_for(self.seed, "po-" + self.name, o + 1000)
        target = self.d1 * self._growth(o) / self.eff
        n_t = len(self.t)
        m = int(target / max(self.tq.mean(), 1) * 1.6) + 30
        idx = rng.integers(0, n_t, size=m)
        qty = np.maximum(np.round(self.tq[idx] * np.exp(rng.normal(0, 0.25, m))), 1).astype(int)
        k = int(np.searchsorted(np.cumsum(qty), target)) + 1
        idx, qty = idx[:k], qty[:k]
        # the same facility and SKU picked twice on one day is one PO line with both quantities
        idx, inverse = np.unique(self.canon[idx], return_inverse=True)
        qty = np.bincount(inverse, weights=qty).astype(int)
        n = len(idx)
        lead = np.clip(np.round(np.exp(rng.normal(np.log(self.cfg["lead"]), self.cfg["sigma"], n))),
                       3, C.MAX_LEAD_DAYS).astype(int)
        fail = rng.random(n) < self.cfg["p_fail"]
        full = rng.random(n) < self.cfg["p_full"]
        frac = np.where(full, 1.0, rng.uniform(*C.PARTIAL_FILL_RANGE, n))
        facility = self.t[self.facility_col].to_numpy()[idx]
        lead, fail = self._events(o, lead, fail, facility)
        recv = np.where(fail, 0, np.maximum(np.floor(qty * frac), 1)).astype(int)
        # po rank: one PO per facility per day
        facs = pd.Series(facility)
        po_rank = facs.map({f: i for i, f in enumerate(sorted(facs.unique()))}).to_numpy()
        df = pd.DataFrame({
            "o": o, "tpl": idx, "qty": qty, "lead": lead, "fail": fail, "recv": recv,
            "po_rank": po_rank, "line_id": o * 100000 + np.arange(n),
            "aux": rng.random(n), "aux2": rng.random(n), "aux3": rng.integers(0, 2**31 - 1, n),
        })
        self._cache[o] = df
        return df

    def _ext_o(self):
        """Offset of config.EXTENSION_START. Lines raised before it are never changed."""
        return (pd.Timestamp(C.EXTENSION_START) - self.start).days

    def _growth(self, o):
        ext = self._ext_o()
        if o < ext:
            return (1.0 + self.growth) ** max(o, 0)
        before = max(ext - 1, 0)
        return (1.0 + self.growth) ** before * (1.0 + C.YEARLY_GROWTH[self.name]) ** ((o - before) / 365.0)

    def _events(self, o, lead, fail, facility):
        """Supply events in config: long lead times, a week of expired POs, one warehouse short.
        Only for lines raised from EXTENSION_START on, drawn from their own random numbers so
        nothing else about the line changes."""
        if o < self._ext_o():
            return lead, fail
        date = self.date(o)
        lead, fail = lead.copy(), fail.copy()
        w = C.LONG_LEAD
        if pd.Timestamp(w["start"]) <= date <= pd.Timestamp(w["end"]):
            lead = np.clip(np.round(lead * w["factor"]), 3, C.MAX_LEAD_DAYS).astype(int)
        w = C.MANY_EXPIRED
        if self.name in w["platforms"] and pd.Timestamp(w["start"]) <= date <= pd.Timestamp(w["end"]):
            extra = rng_for(self.seed, "expired-" + self.name, o + 1000).random(len(fail)) < w["p_fail"]
            fail = fail | extra
        w = C.WAREHOUSE_SHORT
        if self.name == "Blinkit" and self.short_facility is not None:
            arrive = date + pd.to_timedelta(lead, unit="D")
            hit = ((facility == self.short_facility) & (arrive >= pd.Timestamp(w["start"]))
                   & (arrive <= pd.Timestamp(w["end"])))
            fail = fail | np.asarray(hit)
        return lead, fail

    def lines(self, first_o, last_o):
        frames = [self.batch(o) for o in range(first_o, last_o + 1)]
        return pd.concat(frames, ignore_index=True)

    def date(self, o):
        return self.start + o * DAY

    def dates(self, o_series):
        return self.start + pd.to_timedelta(np.asarray(o_series), unit="D")

    def received_on(self, o_day):
        """Units that land (GRN) on offset o_day."""
        lo = o_day - C.MAX_LEAD_DAYS
        ln = self.lines(lo, o_day)
        hit = (~ln["fail"]) & (ln["o"] + ln["lead"] == o_day)
        return int(ln.loc[hit, "recv"].sum())


def _po_numbers(sim, ln, fmt):
    return [fmt(o, r) for o, r in zip(ln["o"].to_numpy(), ln["po_rank"].to_numpy())]


# ---------------------------------------------------------------- Zepto

def zepto_po(sim, o_day):
    ln = sim.lines(o_day - sim.cfg["po_window"], o_day)
    ln = ln[ln["o"] <= o_day].reset_index(drop=True)
    age = o_day - ln["o"].to_numpy()
    lead, fail = ln["lead"].to_numpy(), ln["fail"].to_numpy()
    recv, qty = ln["recv"].to_numpy(), ln["qty"].to_numpy()
    arrived = (~fail) & (age >= lead)
    shipped = (~fail) & (age >= 2)
    cancelled = fail & (age >= 4)
    status = np.where(cancelled, "CANCELLED",
             np.where(arrived, np.where(ln["aux"].to_numpy() < 0.1, "GRN_DONE", "COMPLETED"),
             np.where(shipped, "PENDING_GRN", "PENDING_ACKNOWLEDGEMENT")))
    out = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True).copy()
    d = sim.dates(ln["o"])
    time_part = out["PO Date"].str.split(" ", n=3).str[3].to_numpy()
    out["PO No."] = ["P" + str(3000000 + int(o + 100) * 60 + int(r)) for o, r in zip(ln["o"], ln["po_rank"])]
    out["PO Date"] = d.strftime("%d %b %Y").to_numpy() + " " + time_part
    out["PO Expiry Date"] = (d + pd.Timedelta(days=C.ZEPTO_PO_VALID_DAYS)).strftime("%d %b %Y").to_numpy() + " 11:59 pm"
    out["Status"] = status
    out["Qty"] = qty
    out["ASN Quantity"] = np.where(shipped, recv, 0)
    out["GRN Quantity"] = np.where(arrived, recv, 0)
    landing = pd.to_numeric(out["Landing Cost"], errors="coerce").fillna(0).to_numpy()
    total = np.round(landing * qty, 2)
    out["Total Amount"] = _money(total)
    out["PO Amount"] = pd.Series(total).groupby(out["PO No."].to_numpy()).transform("sum").round(2).to_numpy()
    return out[list(sim.t.columns)]


def zepto_grn(sim, o_day, grn_templates):
    ln = sim.lines(o_day - C.MAX_LEAD_DAYS - sim.cfg["grn_window"], o_day)
    arrival = ln["o"].to_numpy() + ln["lead"].to_numpy()
    keep = (~ln["fail"].to_numpy()) & (arrival <= o_day) & (arrival >= o_day - sim.cfg["grn_window"])
    ln, arrival = ln[keep].reset_index(drop=True), arrival[keep]
    po = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True)
    store = po["Del Location"].to_numpy()
    by_store = {s: g.index.to_numpy() for s, g in grn_templates.groupby("To Store Name")}
    everything = grn_templates.index.to_numpy()
    pick = np.array([
        (by_store.get(s, everything))[int(a * len(by_store.get(s, everything)))]
        for s, a in zip(store, ln["aux2"].to_numpy())
    ], dtype=int)
    out = grn_templates.loc[pick].reset_index(drop=True).copy()
    z = lambda s: s.strftime("%Y-%m-%dT00:00:00Z").to_numpy()
    d_po, d_arr = sim.dates(ln["o"]), sim.dates(arrival)
    out["PO Code"] = ["P" + str(3000000 + int(o + 100) * 60 + int(r)) for o, r in zip(ln["o"], ln["po_rank"])]
    out["PO Created Date"] = z(d_po)
    out["PO Approved Date"] = z(d_po + DAY)
    out["PO Delivery Date"] = z(d_po + 3 * DAY)
    out["PO Expiry Date"] = (d_po + pd.Timedelta(days=C.ZEPTO_PO_VALID_DAYS)).strftime("%Y-%m-%dT23:59:59Z").to_numpy()
    out["SKU ID"], out["Product Name"], out["Brand Name"] = po["SKU"].str.lower().to_numpy(), po["SKU Desc"].to_numpy(), po["Brand"].to_numpy()
    out["MRP"], out["Cost Price"] = po["MRP/RSP"].to_numpy(), po["Unit Base Cost"].to_numpy()
    out["PO Quantity"], out["ASN Quantity"], out["GRN Quantity"] = ln["qty"].to_numpy(), ln["recv"].to_numpy(), ln["recv"].to_numpy()
    out["ASN Date"], out["ASN Confirmed Date"], out["GRN Date"] = z(d_arr - DAY), z(d_arr - DAY), z(d_arr)
    out["GRN Code"] = ["GrnCode" + str(10000000 + int(i)) for i in ln["line_id"] + 5000000]
    cost = pd.to_numeric(po["Landing Cost"], errors="coerce").fillna(0).to_numpy()
    out["Total Amount"] = _money(cost * ln["recv"].to_numpy())
    out["Invoice Amount"] = out["Total Amount"]
    return out[list(grn_templates.columns)]


# ---------------------------------------------------------------- Instamart

def instamart_po(sim, o_day):
    ln = sim.lines(o_day - sim.cfg["po_window"], o_day)
    ln = ln[ln["o"] <= o_day].reset_index(drop=True)
    age = o_day - ln["o"].to_numpy()
    lead, fail = ln["lead"].to_numpy(), ln["fail"].to_numpy()
    recv, qty = ln["recv"].to_numpy(), ln["qty"].to_numpy()
    expected = lead
    expiry_age = expected + 3
    arrived = (~fail) & (age >= lead)
    expired = fail & (age > expiry_age)
    status = np.where(arrived, "COMPLETED", np.where(expired, "EXPIRED", "CONFIRMED"))
    out = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True).copy()
    d = sim.dates(ln["o"])
    clock = out["PoCreatedAt"].str.slice(11).to_numpy()
    prefix = out["PoNumber"].str.extract(r"^([A-Z0-9]*?PO)")[0].fillna("PO").to_numpy()
    out["PoNumber"] = [f"{p}{100000 + (int(o) + 100) * 600 + int(r)}" for p, o, r in zip(prefix, ln["o"], ln["po_rank"])]
    out["PoCreatedAt"] = d.strftime("%Y-%m-%d").to_numpy() + " " + clock
    arrive_d = sim.dates(ln["o"].to_numpy() + lead)
    modified = np.where(arrived, arrive_d.strftime("%Y-%m-%d").to_numpy() + " " + clock, out["PoCreatedAt"].to_numpy())
    out["PoModifiedAt"] = np.where(expired, (sim.dates(ln["o"].to_numpy() + expiry_age + 1)).strftime("%Y-%m-%d").to_numpy() + " " + clock, modified)
    out["Status"] = status
    out["OrderedQty"] = qty
    out["ReceivedQty"] = np.where(arrived, recv, 0)
    out["BalancedQty"] = np.where(status == "CONFIRMED", qty, 0)
    out["ExpectedDeliveryDate"] = arrive_d.strftime("%Y-%m-%d").to_numpy()
    out["PoExpiryDate"] = sim.dates(ln["o"].to_numpy() + expiry_age).strftime("%Y-%m-%d").to_numpy()
    out["PoAgeing"] = age
    cost = pd.to_numeric(out["UnitBasedCost"], errors="coerce").fillna(0).to_numpy()
    old_wo = pd.to_numeric(sim.t.iloc[ln["tpl"].to_numpy()]["PoLineValueWithoutTax"], errors="coerce").to_numpy()
    old_tax = pd.to_numeric(sim.t.iloc[ln["tpl"].to_numpy()]["Tax"], errors="coerce").to_numpy()
    rate = np.where(old_wo > 0, old_tax / np.where(old_wo > 0, old_wo, 1), 0.05)
    wo = np.round(cost * qty, 2)
    tax = np.round(wo * rate, 2)
    out["PoLineValueWithoutTax"], out["Tax"], out["PoLineValueWithTax"] = _money(wo), _money(tax), _money(wo + tax)
    out["PoAmount"] = pd.Series(wo + tax).groupby(out["PoNumber"].to_numpy()).transform("sum").round(2).to_numpy()
    return out[list(sim.t.columns)]


def instamart_grn(sim, o_day, grn_templates):
    ln = sim.lines(o_day - C.MAX_LEAD_DAYS - sim.cfg["grn_window"], o_day)
    arrival = ln["o"].to_numpy() + ln["lead"].to_numpy()
    keep = (~ln["fail"].to_numpy()) & (arrival <= o_day) & (arrival >= o_day - sim.cfg["grn_window"])
    keep &= ln["o"].to_numpy() >= o_day - sim.cfg["po_window"]  # the PO must still be in the PO dump
    ln, arrival = ln[keep].reset_index(drop=True), arrival[keep]
    po = instamart_po_lines(sim, ln)
    by_fac = {s: g.index.to_numpy() for s, g in grn_templates.groupby("FacilityName")}
    everything = grn_templates.index.to_numpy()
    pick = np.array([
        (by_fac.get(f, everything))[int(a * len(by_fac.get(f, everything)))]
        for f, a in zip(po["FacilityName"], ln["aux2"].to_numpy())
    ], dtype=int)
    out = grn_templates.loc[pick].reset_index(drop=True).copy()
    d_arr = sim.dates(arrival)
    out["GrnNumber"] = ["GRN" + str(100000000 + int(i)) for i in ln["line_id"] + 7000000]
    out["PurchaseOrderNumber"] = po["PoNumber"].to_numpy()
    out["FacilityName"] = po["FacilityName"].to_numpy()
    out["SkuCode"], out["SkuDescription"], out["BrandName"] = po["SkuCode"].to_numpy(), po["SkuDescription"].to_numpy(), po["BrandName"].to_numpy()
    out["ReceivedQty"] = ln["recv"].to_numpy()
    out["InvoiceDate"] = (d_arr - 2 * DAY).strftime("%Y-%m-%d").to_numpy()
    clock = (pd.Series(ln["aux3"] % 86400).map(lambda s: f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}")).to_numpy()
    out["CreatedAtDate"] = d_arr.strftime("%Y-%m-%d").to_numpy() + " " + clock
    out["LotMrp"] = po["Mrp"].to_numpy()
    cost = pd.to_numeric(po["UnitBasedCost"], errors="coerce").fillna(0).to_numpy()
    rate = np.where(po["_wo"] > 0, po["_tax"] / np.where(po["_wo"] > 0, po["_wo"], 1), 0.05)
    wo = np.round(cost * ln["recv"].to_numpy(), 2)
    tax = np.round(wo * rate, 2)
    out["GrnLineValueWithoutTax"], out["GrnLineValueWithTax"] = _money(wo), _money(wo + tax)
    out["TotalTax"], out["TotalAmount"] = _money(tax), _money(wo + tax)
    return out[list(grn_templates.columns)]


def instamart_po_lines(sim, ln):
    """Rebuild the PO fields for given lines (same as instamart_po, without the snapshot filter)."""
    t = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True).copy()
    prefix = t["PoNumber"].str.extract(r"^([A-Z0-9]*?PO)")[0].fillna("PO").to_numpy()
    t["PoNumber"] = [f"{p}{100000 + (int(o) + 100) * 600 + int(r)}" for p, o, r in zip(prefix, ln["o"], ln["po_rank"])]
    t["_wo"] = pd.to_numeric(t["PoLineValueWithoutTax"], errors="coerce").fillna(0).to_numpy()
    t["_tax"] = pd.to_numeric(t["Tax"], errors="coerce").fillna(0).to_numpy()
    return t


# ---------------------------------------------------------------- Blinkit

def _blinkit_stamp(dates, clock):
    return dates.strftime("%Y-%m-%d").to_numpy() + " " + clock + " +0000 UTC"


def blinkit_lines(sim, first_o, last_o, o_day):
    """Blinkit PO lines raised between first_o and last_o, as they stand on o_day."""
    ln = sim.lines(first_o, last_o)
    ln = ln[ln["o"] <= o_day].reset_index(drop=True)
    age = o_day - ln["o"].to_numpy()
    lead, fail = ln["lead"].to_numpy(), ln["fail"].to_numpy()
    expiry_age = lead + C.BLINKIT_EXPIRY_AFTER_APPT_DAYS
    closed = age >= lead
    grn = np.where(closed, ln["recv"].to_numpy(), 0)
    # Real dump: about a third of closed lines show Expired once past expiry, a bit more
    # often when nothing arrived (27% of Expired lines are zero, 17% of Fulfilled).
    expired = closed & (age > expiry_age) & (ln["aux"].to_numpy() < np.where(fail, 0.5, 0.37))
    state = np.where(closed, np.where(expired, "Expired", "Fulfilled"),
            np.where(age < 3, "Unscheduled",
            np.where((age < 5) & (ln["aux2"].to_numpy() < 0.05), "Partially Scheduled", "Scheduled")))
    ln["age"], ln["grn"], ln["state"], ln["expiry_age"] = age, grn, state, expiry_age
    ln["po_sci"] = [f"{(100000 + (int(o) + 100) * 60 + int(r)) * 1e8:.5E}" for o, r in zip(ln["o"], ln["po_rank"])]
    ln["po_full"] = [str(int(round(float(x)))) for x in ln["po_sci"]]
    return ln


def blinkit_po(sim, o_day):
    ln = blinkit_lines(sim, o_day - sim.cfg["po_window"], o_day, o_day)
    lead, qty = ln["lead"].to_numpy(), ln["qty"].to_numpy()
    state, grn = ln["state"].to_numpy(), ln["grn"].to_numpy()
    out = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True).copy()
    d = sim.dates(ln["o"])
    appt_clock = out["appointment_date"].str.slice(11, 19).replace("", "08:00:00").to_numpy()
    out["po_number"] = ln["po_sci"].to_numpy()
    out["order_date"] = _blinkit_stamp(d, "00:00:00")
    # Real file: Unscheduled lines have no appointment yet, so the field is blank.
    appt = _blinkit_stamp(d + pd.to_timedelta(lead, unit="D"), appt_clock)
    out["appointment_date"] = np.where(state == "Unscheduled", "", appt)
    out["expiry_date"] = _blinkit_stamp(d + pd.to_timedelta(ln["expiry_age"].to_numpy(), unit="D"), "18:29:59")
    out["po_state"] = state
    out["units_ordered"] = qty
    out["total_grn_quantity"] = grn
    out["remaining_quantity"] = qty - grn
    landing = pd.to_numeric(out["landing_rate"], errors="coerce").fillna(0).to_numpy()
    out["total_amount"] = _money(landing * qty)
    return out[list(sim.t.columns)]


def _ms(dates):
    return dates.strftime("%Y-%m-%d 00:00:00.000").to_numpy()


def blinkit_scorecard(sim, o_day, card_templates):
    """Weekly Blinkit PO fill rate scorecard, as of o_day (a Monday)."""
    ln = blinkit_lines(sim, o_day - C.SCORECARD_FROM_DAYS, o_day - C.SCORECARD_TO_DAYS, o_day)
    po = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True)
    by_item = card_templates.drop_duplicates("item_id").set_index("item_id")
    fac = card_templates.drop_duplicates("facility_name").set_index("facility_name")
    items = po["item_id"].to_numpy()
    rows = [by_item.loc[i] if i in by_item.index else card_templates.iloc[k % len(card_templates)]
            for k, i in enumerate(items)]
    out = pd.DataFrame(rows).reset_index(drop=True)
    out["item_id"] = items
    facilities = po["facility_name"].to_numpy()
    out["facility_name"] = facilities
    out["facility_id"] = [fac.loc[f, "facility_id"] if f in fac.index else out["facility_id"].iloc[k]
                          for k, f in enumerate(facilities)]
    out["city"] = [fac.loc[f, "city"] if f in fac.index else out["city"].iloc[k] for k, f in enumerate(facilities)]
    qty, grn = ln["qty"].to_numpy(), ln["grn"].to_numpy()
    d = sim.dates(ln["o"])
    arrival = sim.dates(ln["o"].to_numpy() + ln["lead"].to_numpy())
    landing = pd.to_numeric(po["landing_rate"], errors="coerce").fillna(0).to_numpy()
    out["po_number"] = ln["po_full"].to_numpy()
    out["po_type"] = "Parent_PO"
    out["po_issue_date"] = _ms(d)
    out["po_expiry_date"] = _ms(d + pd.to_timedelta(ln["expiry_age"].to_numpy(), unit="D"))
    out["product_name"] = po["name"].to_numpy()
    out["po_qty"] = qty
    out["cost_price"], out["landing_price"] = po["cost_price"].to_numpy(), po["landing_rate"].to_numpy()
    out["po_value"] = _money(landing * qty)
    out["po_mrp"] = po["mrp"].to_numpy()
    got = grn > 0
    code = out["grn_id"].str.split("/").str[1].fillna("").replace("", "WH").to_numpy()
    out["grn_id"] = np.where(got, [f"GRN/{c}/D/{p[:6]}/2627/{a:%d%m%Y}/{int(i) % 10**9:09d}"
                                   for c, p, a, i in zip(code, ln["po_full"], arrival, ln["line_id"])], "")
    out["grn_qty"] = grn
    out["grn_value"] = np.where(got, _money(landing * grn), "0.0")
    out["grn_date"] = np.where(got, _ms(arrival), "")
    out["grn_landing_price"] = np.where(got, po["landing_rate"].to_numpy(), "")
    out["grn_mrp"] = np.where(got, po["mrp"].to_numpy(), "")
    expired = (ln["age"].to_numpy() > ln["expiry_age"].to_numpy())
    out["po_status"] = np.where(got, "Serviced", np.where(expired, "Expired", "Pending"))
    po_grn = pd.Series(grn).groupby(out["po_number"].to_numpy()).transform("sum").to_numpy()
    po_qty = pd.Series(qty).groupby(out["po_number"].to_numpy()).transform("sum").to_numpy()
    out["item_status"] = np.where(grn == qty, "Item Fully Serviced",
                         np.where(got, "Item Partially Serviced",
                         np.where(po_grn > 0, "Item Zero Fill but PO Delivered", "Item Zero Fill - PO Not Delivered")))
    out["new_po_status"] = np.where(po_grn == 0, "Zero Fill PO",
                           np.where(po_grn == po_qty, "PO Fully Serviced", "PO Partially Serviced"))
    out["insert_dt_ist"] = _ms(sim.dates(np.full(len(ln), o_day)))
    return out[list(card_templates.columns)]


# ---------------------------------------------------------------- stock

def step_stock(units, received, sold, rng):
    """Move an integer stock array by + received - sold. Never negative, total exact.

    Raises if sold is more than the stock plus received, so the caller can see it.
    """
    units = units.astype(np.int64).copy()
    n = len(units)
    if received > 0:
        units += rng.multinomial(int(received), np.full(n, 1.0 / n))
    remaining = int(sold)
    if remaining > units.sum():
        raise ValueError(f"sold {remaining} is more than stock {int(units.sum())}")
    guard = 0
    while remaining > 0:
        total = units.sum()
        take = np.minimum(rng.multinomial(remaining, units / total), units)
        units -= take
        remaining -= int(take.sum())
        guard += 1
        if guard > 200:  # last few units: take them one row at a time
            for i in np.flatnonzero(units):
                step = min(units[i], remaining)
                units[i] -= step
                remaining -= int(step)
                if remaining == 0:
                    break
    return units


# ---------------------------------------------------------------- Blinkit stock (made up)
BLINKIT_STOCK_COLUMNS = ["facility_id", "facility_name", "city", "item_id", "upc", "item_name",
                         "sellable_quantity", "open_po_quantity"]


def blinkit_stock_template(po_templates, card_templates):
    """One row per warehouse and item in Blinkit's PO file, with the scorecard's facility ID and city.
    weight: the item's usual PO size there, used to share stock moves out."""
    po = po_templates.copy()
    po["_q"] = pd.to_numeric(po["units_ordered"], errors="coerce").fillna(0).clip(lower=1)
    rows = (po.groupby(["facility_name", "item_id"], sort=False)
            .agg(upc=("upc", "first"), item_name=("name", "first"), weight=("_q", "sum")).reset_index())
    fac = card_templates.drop_duplicates("facility_name").set_index("facility_name")
    ids = {f: str(9000 + i) for i, f in enumerate(sorted(rows["facility_name"].unique()))}
    rows["facility_id"] = [fac.loc[f, "facility_id"] if f in fac.index else ids[f] for f in rows["facility_name"]]
    rows["city"] = [fac.loc[f, "city"] if f in fac.index else str(f).split(" ")[0] for f in rows["facility_name"]]
    return rows


def blinkit_start_stock(template, total, rng):
    w = template["weight"].to_numpy(float)
    return rng.multinomial(int(max(total, 0)), w / w.sum()).astype(np.int64)


def step_stock_weighted(units, received, sold, weight, rng):
    """Like step_stock, but received and sold units go to rows by weight. Sold never takes stock
    below zero: anything more than the stock is not taken (the shelf ran out)."""
    units = units.astype(np.int64).copy()
    p = weight / weight.sum()
    if received > 0:
        units += rng.multinomial(int(received), p)
    remaining = min(int(sold), int(units.sum()))
    for _ in range(50):
        if remaining <= 0:
            break
        live = units > 0
        q = np.where(live, p, 0.0)
        q = q / q.sum()
        take = np.minimum(rng.multinomial(remaining, q), units)
        units -= take
        remaining -= int(take.sum())
    if remaining > 0:   # last few units: one row at a time
        for i in np.flatnonzero(units):
            step = min(int(units[i]), remaining)
            units[i] -= step
            remaining -= step
            if remaining == 0:
                break
    return units


def blinkit_outflow(sold, stock, recent_sold):
    """Units that leave Blinkit's feeder warehouses on a day. Stock there goes to dark stores in batches,
    not one customer at a time, so the outflow follows sales but is a bit more when the warehouse is
    full and a bit less when it is low. That keeps stock near BLINKIT_START_COVER_DAYS of sales as sales
    grow, instead of drifting to zero or piling up."""
    target = C.BLINKIT_START_COVER_DAYS * max(recent_sold, 1.0)
    return int(round(sold * float(np.clip(stock / target, 0.7, 1.3))))


def blinkit_open_po(sim, o_day, template):
    """Units on Blinkit POs still open on o_day, per row of the stock template."""
    ln = blinkit_lines(sim, o_day - sim.cfg["po_window"], o_day, o_day)
    ln = ln[~np.isin(ln["state"].to_numpy(), ["Fulfilled", "Expired"])]
    out = np.zeros(len(template), dtype=np.int64)
    if not len(ln):
        return out
    t = sim.t.iloc[ln["tpl"].to_numpy()]
    q = pd.DataFrame({"f": t["facility_name"].to_numpy(), "i": t["item_id"].to_numpy(),
                      "q": (ln["qty"] - ln["grn"]).to_numpy()}).groupby(["f", "i"])["q"].sum()
    key = pd.MultiIndex.from_arrays([template["facility_name"], template["item_id"]])
    got = q.reindex(key).to_numpy()
    return np.where(pd.isna(got), 0, got).astype(np.int64)


def blinkit_stock_file(template, units, open_po):
    out = template[["facility_id", "facility_name", "city", "item_id", "upc", "item_name"]].copy()
    out["sellable_quantity"] = units
    out["open_po_quantity"] = open_po
    return out[BLINKIT_STOCK_COLUMNS]
