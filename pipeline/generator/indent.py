"""HUFT's B2B indent file: HUFT's side of every platform PO line.

One row per platform PO line raised in the last 14 days, written daily as an xlsx with the
real sheet name and columns. Rules:
- Demand = what the platform ordered. HUFT dispatches the day after the indent.
- HUFT sends at least what the platform later receives (GRN). On some lines it sends a
  little more and the platform accepts less.
- Lines where the platform got nothing were out of stock at HUFT (or, now and then, an
  exception: the SKU could not be traded).
- Sale status is per sale order (one per platform PO): Fully Delivered, Partially Delivered,
  Cancelled (nothing sent), Order Confirmed (not dispatched yet).
"""
import zlib

import numpy as np
import pandas as pd

from . import config as C
from .supply import blinkit_lines

PLATFORM_PARTNER = {"Blinkit": ("BLINK",), "Zepto": ("ZEPTO",)}


def _ddmmyyyy(dates):
    return dates.strftime("%d-%m-%Y").to_numpy()


def _lines(sim, o_day, platform):
    """Lines for one platform with the fields the indent needs."""
    lo = o_day - C.INDENT_WINDOW_DAYS + 1
    if platform == "Blinkit":
        ln = blinkit_lines(sim, lo, o_day, o_day)
        t = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True)
        ln["po"] = ln["po_full"]
        ln["ext"] = t["item_id"].to_numpy()
        ln["ean"] = [str(int(round(float(u)))) if u not in ("", None) else "" for u in t["upc"]]
        ln["facility"] = t["facility_name"].to_numpy()
    else:
        ln = sim.lines(lo, o_day)
        ln = ln[ln["o"] <= o_day].reset_index(drop=True)
        ln["age"] = o_day - ln["o"].to_numpy()
        ln["grn"] = np.where(ln["age"] >= ln["lead"], ln["recv"], 0)
        t = sim.t.iloc[ln["tpl"].to_numpy()].reset_index(drop=True)
        if platform == "Zepto":
            ln["po"] = ["P" + str(3000000 + int(o + 100) * 60 + int(r)) for o, r in zip(ln["o"], ln["po_rank"])]
            ln["ext"] = t["SKU"].str.upper().to_numpy()
            ln["ean"] = t["EAN"].to_numpy()
            ln["facility"] = t["Del Location"].to_numpy()
        else:
            prefix = t["PoNumber"].str.extract(r"^([A-Z0-9]*?PO)")[0].fillna("PO").to_numpy()
            ln["po"] = [f"{p}{100000 + (int(o) + 100) * 600 + int(r)}" for p, o, r in zip(prefix, ln["o"], ln["po_rank"])]
            ln["ext"] = t["SkuCode"].to_numpy()
            ln["ean"] = ""
            ln["facility"] = t["FacilityName"].to_numpy()
    ln["platform"] = platform
    return ln[["platform", "o", "age", "qty", "recv", "grn", "fail", "lead", "line_id", "aux", "aux2", "aux3",
               "po", "ext", "ean", "facility"]]


def _partner_pools(templates):
    upper = templates["Partner"].str.upper()
    pools = {}
    for plat, prefixes in PLATFORM_PARTNER.items():
        pools[plat] = templates[upper.str.startswith(prefixes)].drop_duplicates("Partner").reset_index(drop=True)
    others = ~upper.str.startswith(("BLINK", "ZEPTO"))
    pools["Instamart"] = templates[others].drop_duplicates("Partner").reset_index(drop=True)
    return pools


def indent_snapshot(sims, o_day, templates, start):
    ln = pd.concat([_lines(sims[p], o_day, p) for p in ["Blinkit", "Zepto", "Instamart"]], ignore_index=True)
    pools = _partner_pools(templates)
    # one partner per platform facility, picked by a stable hash of the facility name
    rows = []
    for plat, fac in zip(ln["platform"], ln["facility"]):
        pool = pools[plat] if len(pools[plat]) else templates
        rows.append(pool.iloc[zlib.crc32(str(fac).encode()) % len(pool)])
    out = pd.DataFrame(rows).reset_index(drop=True)[list(templates.columns)].copy()

    qty, recv, grn, fail = ln["qty"].to_numpy(), ln["recv"].to_numpy(), ln["grn"].to_numpy(), ln["fail"].to_numpy()
    age = ln["age"].to_numpy()
    aux, aux2, aux3 = ln["aux"].to_numpy(), ln["aux2"].to_numpy(), ln["aux3"].to_numpy()
    dispatched_yet = age >= 1
    exception = fail & (aux2 < C.P_EXCEPTION)
    extra = np.where((aux < C.P_SEND_EXTRA) & ~fail, np.minimum(qty - recv, np.ceil(0.05 * qty)), 0).astype(int)
    send = np.where(fail | ~dispatched_yet, 0, recv + extra)
    reserved = np.where(fail, 0, np.where(dispatched_yet, send, qty))

    d = pd.Timestamp(start) + pd.to_timedelta(ln["o"].to_numpy(), unit="D")
    so_key = ln["platform"] + "|" + ln["po"]
    so_codes, so_uniques = pd.factorize(so_key)
    po_dem = pd.Series(qty).groupby(so_codes).transform("sum").to_numpy()
    po_sent = pd.Series(np.where(exception, 0, send)).groupby(so_codes).transform("sum").to_numpy()
    po_dem_ok = pd.Series(np.where(exception, 0, qty)).groupby(so_codes).transform("sum").to_numpy()
    sale_status = np.where(~dispatched_yet, "Order Confirmed",
                  np.where(po_sent == 0, "Cancelled",
                  np.where(po_sent == po_dem_ok, "Fully Delivered", "Partially Delivered")))
    sale_status = np.where(exception, "-", sale_status)
    indent_status = np.where(exception, "Exception", np.where(fail, "Out of Stock", "Done"))

    out["Indent Source"] = "B2B"
    out["Type (UCR / Manual)"] = "manual"
    out["Indent Number"] = [str(9000000 + (c * 7919) % 990000) for c in so_codes]
    out["Indent Date"] = _ddmmyyyy(d)
    out["Source Document Date"] = _ddmmyyyy(d)
    out["Invoice/Dispatch Date"] = np.where(send > 0, _ddmmyyyy(d + pd.Timedelta(days=1)), "-")
    out["Invoice No"] = np.where(send > 0, [f"BMNBE/2027/{1000 + (c * 31) % 9000}" for c in so_codes], "-")
    out["Source"] = ln["po"].to_numpy()
    out["External Product ID"] = ln["ext"].to_numpy()
    out["SKU Code"] = np.where(ln["ean"].to_numpy() != "", ln["ean"].to_numpy(), out["SKU Code"].to_numpy())
    out["Sale Order"] = [f"SO/B/26/{800000 + (c * 104729) % 199999}" for c in so_codes]
    out["Sale Status"] = sale_status
    out["Original Demand Qty."] = qty
    out["Demand Qty."] = qty
    out["Reserved Qty."] = reserved
    out["Delivered Qty."] = send
    out["Remarks"] = np.where(aux3 % 10 < 7, ln["platform"].to_numpy(), "-")
    out["Exception Reason"] = np.where(exception, "No active tradable product found for SKU Code " + out["SKU Code"].astype(str), "-")
    out["Indent Status"] = indent_status
    sister = fail & ~exception & ((aux3 % 1000) / 1000 < C.P_SISTER_STOCK_REMARK)
    out["Inventory Remark"] = np.where(sister, [f"{1 + int(a % 60)} qty available at sister location" for a in aux3], "-")
    return out


def write_indent(df, path):
    with pd.ExcelWriter(path, engine="openpyxl") as xl:
        df.to_excel(xl, sheet_name="B2B Fill Rate", index=False)
