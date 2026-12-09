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

    def __init__(self, name, templates, qty_col, facility_col, d1, growth, start, seed):
        self.name, self.t, self.qty_col, self.facility_col = name, templates, qty_col, facility_col
        self.d1, self.growth, self.start, self.seed = d1, growth, pd.Timestamp(start), seed
        self.cfg = C.PLATFORMS_SUPPLY[name]
        self.tq = np.maximum(_ints(templates[qty_col]), 1)
        self._cache = {}
        pf = self.cfg["p_fail"]
        # expected share of ordered units that arrive
        self.eff = (1 - pf) * (C.P_FULL_FILL + (1 - C.P_FULL_FILL) * float(np.mean(C.PARTIAL_FILL_RANGE)))

    def batch(self, o):
        """PO lines raised on offset o (0 = first day of the run). Same answer every time."""
        if o in self._cache:
            return self._cache[o]
        rng = rng_for(self.seed, "po-" + self.name, o + 1000)
        target = self.d1 * (1.0 + self.growth) ** max(o, 0) / self.eff
        n_t = len(self.t)
        m = int(target / max(self.tq.mean(), 1) * 1.6) + 30
        idx = rng.integers(0, n_t, size=m)
        qty = np.maximum(np.round(self.tq[idx] * np.exp(rng.normal(0, 0.25, m))), 1).astype(int)
        k = int(np.searchsorted(np.cumsum(qty), target)) + 1
        idx, qty = idx[:k], qty[:k]
        n = len(idx)
        lead = np.clip(np.round(np.exp(rng.normal(np.log(self.cfg["lead"]), self.cfg["sigma"], n))),
                       3, C.MAX_LEAD_DAYS).astype(int)
        fail = rng.random(n) < self.cfg["p_fail"]
        full = rng.random(n) < C.P_FULL_FILL
        frac = np.where(full, 1.0, rng.uniform(*C.PARTIAL_FILL_RANGE, n))
        recv = np.where(fail, 0, np.maximum(np.floor(qty * frac), 1)).astype(int)
        facility = self.t[self.facility_col].to_numpy()[idx]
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


def blinkit_po(sim, o_day):
    ln = sim.lines(o_day - sim.cfg["po_window"] - C.MAX_LEAD_DAYS, o_day)
    ln = ln[(ln["o"] <= o_day) & (ln["o"] >= o_day - sim.cfg["po_window"])].reset_index(drop=True)
    age = o_day - ln["o"].to_numpy()
    lead, fail = ln["lead"].to_numpy(), ln["fail"].to_numpy()
    recv, qty = ln["recv"].to_numpy(), ln["qty"].to_numpy()
    expiry_age = lead + C.BLINKIT_EXPIRY_AFTER_APPT_DAYS
    # failed lines still get a partial delivery for some, as in the real Expired lines
    partial = np.where(fail, np.floor(qty * ln["aux"].to_numpy() * 0.6).astype(int), recv)
    delivered = np.where(age >= lead, partial, 0)
    expired = (age > expiry_age) & (delivered < qty) & (fail | (recv < qty))
    fulfilled = (~fail) & (age >= lead)
    state = np.where(fulfilled, "Fulfilled",
            np.where(expired | (fail & (age > expiry_age)), "Expired",
            np.where(age < 3, "Unscheduled",
            np.where((age < 5) & (ln["aux2"].to_numpy() < 0.05), "Partially Scheduled", "Scheduled"))))
    grn = np.where(np.isin(state, ["Fulfilled", "Expired"]), delivered, 0)
    out = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True).copy()
    d = sim.dates(ln["o"])
    appt_clock = out["appointment_date"].str.slice(11, 19).replace("", "08:00:00").to_numpy()
    out["po_number"] = [f"{(100000 + (int(o) + 100) * 60 + int(r)) * 1e8:.5E}" for o, r in zip(ln["o"], ln["po_rank"])]
    out["order_date"] = _blinkit_stamp(d, "00:00:00")
    # Real file: Unscheduled lines have no appointment yet, so the field is blank.
    appt = _blinkit_stamp(d + pd.to_timedelta(lead, unit="D"), appt_clock)
    out["appointment_date"] = np.where(state == "Unscheduled", "", appt)
    out["expiry_date"] = _blinkit_stamp(d + pd.to_timedelta(expiry_age, unit="D"), "18:29:59")
    out["po_state"] = state
    out["units_ordered"] = qty
    out["total_grn_quantity"] = grn
    out["remaining_quantity"] = qty - grn
    landing = pd.to_numeric(out["landing_rate"], errors="coerce").fillna(0).to_numpy()
    out["total_amount"] = _money(landing * qty)
    return out[list(sim.t.columns)]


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
