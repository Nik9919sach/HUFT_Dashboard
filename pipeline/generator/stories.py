"""Planted stories: linked problems with a known answer, for testing the RCA (plan, before step 6).

The generator draws sales, stock and supply apart from each other, so a sales fall there never has a
supply reason behind it. A story changes every file that would show the problem, so the chain can be
followed: HUFT sends less -> the warehouse receives less -> the shops run out -> fewer units sell.

The generator also names HUFT's partner on a dispatch line at random, so its dispatch sits at the wrong
warehouse (in the real files it is right). The copies name the warehouse of the line's own PO.

plant() reads day folders in the client's layout and writes changed copies to another folder. The
source is never changed. Each story has one kind:

- short:  HUFT delivers a part of what was asked (Blinkit). The same PO lines are short in the B2B
          indent, the scorecards and the PO dump, and the variant's availability and units fall.
- stuck:  availability and units fall, and every supply file stays normal.
- offer:  a deeper discount and more units from start to end, then back to normal the day after.
- delist: listed in fewer dark stores with fewer units. Availability where it is listed is normal.

What each story should be explained by is in .answers/planted_stories.csv in the output folder.
"""
import re
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import client_format as cf
from pipeline.supply_history import short_name

from .sales import rng_for

INDENT = "B2B Indent Fill Rate - All Platforms.xlsx"
PO_DUMP = "Blinkit PO Dump.csv"
# Where each platform's PO file names the PO, the product and the warehouse, and HUFT's name for the buyer.
PO_FILES = [(PO_DUMP, "po_number", "item_id", "facility_name", "BLINK COMMERCE PRIVATE LIMITED"),
            ("Zepto PO Dump.csv", "PO No.", "SKU", "Del Location", "ZEPTO PRIVATE LIMITED"),
            ("Instamart PO Dump.csv", "PoNumber", "SkuCode", "FacilityName", "PRIVATE LIMITED")]
SCORECARD = "Blinkit PO Fill Rate Scorecard*.csv"
ANSWERS = ".answers/planted_stories.csv"
LABEL = "TEST_DATA.txt"
SEED = 42

# All in one week, 21 to 27 Dec 2026, so one RCA case can show every kind. The picks are big sellers
# in cities with a confirmed warehouse, and the POs of the "stuck" one are normal in that week.
STORIES = [
    dict(kind="short", name="HUFT runs short", platform="Blinkit", city="Mumbai", item_id="60558282",
         start="2026-12-21", end="2026-12-29", arrive_from="2026-12-14", keep=0.25),
    dict(kind="stuck", name="Stock stays at the warehouse", platform="Blinkit", city="Bengaluru", item_id="89559742",
         start="2026-12-21", end="2026-12-29", keep=0.30),
    dict(kind="offer", name="An offer ends", platform="Instamart", city=None, item_id="631313",
         start="2026-11-16", end="2026-12-20", extra_discount=12.0, lift=0.60),
    dict(kind="delist", name="Zepto delists a variant", platform="Zepto", city=None, item_id="28571f23-93ae-41c6-9e9f-ff53ff0e979b",
         start="2026-12-21", end="2026-12-29", keep=0.20),
]
REASON = {
    "short": "HUFT did not dispatch enough, so the warehouse received less and the dark stores ran out",
    "stuck": "Stock reached the warehouse but not the dark stores",
    "offer": "The offer ended",
    "delist": "Listed in fewer dark stores",
}
OSA = ["Wt. OSA %", "Avg. OSA %", "Wt. OSA % in LS", "Avg. OSA % in LS"]


def _csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _save(frame, path):
    frame.to_csv(path, index=False, lineterminator="\n")


def _num(s):
    return pd.to_numeric(s, errors="coerce").to_numpy(float)


def _text(values, digits=2):
    return ["" if np.isnan(v) else str(int(v)) if digits == 0 else f"{v:.{digits}f}" for v in values]


def _po(value):
    """A PO number as every file can agree on: the Blinkit PO dump keeps six digits (1.10502E+13)."""
    return f"{float(value):.5E}" if re.fullmatch(r"[\d.]+(E\+?\d+)?", str(value), re.I) else str(value)


# ---------------------------------------------------------------- sales
def _units(frame, m, units):
    """Set the units on these rows, and the two sales values that follow from them."""
    units = np.where(units > 0, units, np.nan)
    frame.loc[m, "Offtake (Qty)"] = _text(units, 0)
    frame.loc[m, "Offtake (MRP)"] = _text(units * _num(frame.loc[m, "MRP"]))
    frame.loc[m, "Offtake (SP)"] = _text(units * _num(frame.loc[m, "Selling Price"]))
    gone = frame.index[m][np.isnan(units)]
    frame.loc[gone, ["Est. Category Share", "Est. Category Share (SP)"]] = "0.0"


def _rows(frame, story):
    m = frame["Platform"].eq(story["platform"]) & frame["Item ID"].str.lower().eq(story["item_id"])
    if story["city"]:
        m &= frame["City"].eq(story["city"])
    return m.to_numpy()


def _sales(frame, story, day):
    m = _rows(frame, story)
    if not m.any():
        return
    rng = rng_for(SEED, "story-" + story["name"], int(day.replace("-", "")))
    sold = np.nan_to_num(_num(frame.loc[m, "Offtake (Qty)"])).astype(int)
    if story["kind"] == "offer":
        extra = story["extra_discount"]
        now = _num(frame.loc[m, "Wt. Discount %"])
        price = _num(frame.loc[m, "Selling Price"]) - _num(frame.loc[m, "MRP"]) * extra / 100
        frame.loc[m, "Wt. Discount %"] = _text(now + extra)
        frame.loc[m, "Selling Price"] = _text(price)
        _units(frame, m, sold + rng.poisson(sold * story["lift"]))
        return
    cut = np.clip(rng.normal(story["keep"], 0.02, m.sum()), 0.01, 1)      # the same cut for all of a row's figures
    for c in ["DS Listing %"] if story["kind"] == "delist" else OSA:
        frame.loc[m, c] = _text(_num(frame.loc[m, c]) * cut)
    _units(frame, m, rng.binomial(sold, story["keep"]))


# ---------------------------------------------------------------- supply (short only)
def _short_pos(folders, story, names):
    """{PO: received} of the lines that land at the city's warehouses from arrive_from on."""
    found = {}
    for path in sorted(p for f in folders for p in f.glob(SCORECARD)):
        s = _csv(path)
        m = (s["item_id"].str.lower().eq(story["item_id"]) & s["facility_name"].map(short_name).isin(names)
             & s["grn_date"].str[:10].ge(story["arrive_from"]))
        for po, q in zip(s.loc[m, "po_number"], _num(s.loc[m, "po_qty"])):
            found[_po(po)] = int(q * story["keep"])
    return found


def _scorecard(s, story):
    m = (s["item_id"].str.lower().eq(story["item_id"]) & s["facility_name"].map(short_name).isin(story["names"])
         & s["po_number"].map(_po).isin(story["pos"]) & _positive(s["grn_qty"])).to_numpy()
    got = np.array([story["pos"][_po(p)] for p in s.loc[m, "po_number"]], float)
    if m.any():
        s.loc[m, "grn_value"] = _text(_num(s.loc[m, "grn_value"]) * got / _num(s.loc[m, "grn_qty"]))
        s.loc[m, "grn_qty"] = _text(got, 0)
        s.loc[m, "item_status"], s.loc[m, "new_po_status"] = "Item Partially Serviced", "PO Partially Serviced"
    return m.any()


def _positive(series):
    return pd.to_numeric(series, errors="coerce").fillna(0).gt(0)


def _in_story(frame, story, item, place, po, day):
    """Lines of the short POs, and of the ones raised after them that have not landed yet."""
    return (frame[item].str.lower().eq(story["item_id"]) & frame[place].map(short_name).isin(story["names"])
            & (frame[po].map(_po).isin(story["pos"]) | day.ge(story["arrive_from"]))).to_numpy()


def _po_dump(b, story):
    m = _in_story(b, story, "item_id", "facility_name", "po_number", b["order_date"].str[:10]) & _positive(b["total_grn_quantity"]).to_numpy()
    asked = _num(b.loc[m, "units_ordered"])
    got = np.floor(asked * story["keep"])
    b.loc[m, "total_grn_quantity"], b.loc[m, "remaining_quantity"] = _text(got, 0), _text(asked - got, 0)
    return m.any()


def _name_warehouses(i, folder):
    """Name the warehouse of the PO on every dispatch line whose PO is in the day's PO files."""
    where = {}
    for name, po, item, place, buyer in PO_FILES:
        if (folder / name).exists():
            f = pd.read_csv(folder / name, dtype=str, keep_default_na=False, usecols=[po, item, place])
            where |= {(_po(p), x.lower()): f"{buyer} - {w}" for p, x, w in zip(f[po], f[item], f[place])}
    i["Partner"] = [where.get((_po(p), x.lower()), old) for p, x, old in zip(i["Source"], i["External Product ID"], i["Partner"])]


def _indent(i, story):
    day = pd.to_datetime(i["Indent Date"], format="%d-%m-%Y", errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
    m = _in_story(i, story, "External Product ID", "Partner", "Source", day) & i["Partner"].str.upper().str.contains("BLINK").to_numpy()
    waiting = i["Sale Status"].eq("Order Confirmed").to_numpy()
    asked = _num(i.loc[m, "Demand Qty."])
    got = np.floor(asked * story["keep"])
    i.loc[m, "Reserved Qty."] = _text(got, 0)
    i.loc[m, "Delivered Qty."] = _text(np.where(waiting[m], 0, got), 0)
    i.loc[m, "Indent Status"] = "Out of Stock"
    i.loc[m, "Exception Reason"] = "-"
    i.loc[m, "Inventory Remark"] = "31 qty available at sister location"
    i.loc[m & ~waiting, "Sale Status"] = "Partially Delivered"


# ---------------------------------------------------------------- one day, then all of them
def _day(job):
    """Write one day folder. Returns the names of the stories that changed its sales."""
    src, out, stories, supply_from = job
    out.mkdir(parents=True)
    day, hit = src.name[:10], set()
    running = [s for s in stories if s["start"] <= day <= s["end"]]
    short = [s for s in stories if s["kind"] == "short" and day >= supply_from]
    for path in sorted(p for p in src.iterdir() if p.is_file() and p.name != "desktop.ini"):
        target = out / path.name
        if path.name == cf.CLIENT_SALES_FILE and running:
            frame = _csv(path)
            for s in running:
                if _rows(frame, s).any():
                    hit.add(s["name"])
                    _sales(frame, s, day)
            _save(frame, target)
            continue
        if path.name == INDENT:
            frame = pd.read_excel(path, dtype=str, keep_default_na=False)
            _name_warehouses(frame, src)
            for s in short:
                _indent(frame, s)
            frame.to_excel(target, index=False, sheet_name="B2B Fill Rate", engine="openpyxl")
            continue
        change = _po_dump if path.name == PO_DUMP else _scorecard if path.match(SCORECARD) else None
        if change and short:
            frame = _csv(path)
            if any([change(frame, s) for s in short]):
                _save(frame, target)
                continue
        shutil.copyfile(path, target)
    return hit


def _answers(stories):
    rows = []
    for s in stories:
        detail = {"short": "HUFT delivered {:.0%} of what was asked, at every warehouse of the city",
                  "stuck": "availability and units at {:.0%} of usual, supply normal",
                  "delist": "listing and units at {:.0%} of usual"}.get(s["kind"], "").format(s.get("keep", 0))
        if s["kind"] == "offer":
            detail = f"{s['extra_discount']:.0f} points deeper discount and {s['lift']:.0%} more units, normal again after the last day"
        rows.append(dict(event=s["name"], kind=s["kind"], start=s["start"], end=s["end"], platform=s["platform"],
                         city=s["city"] or "all", item_id=s["item_id"], detail=detail, likely_reason=REASON[s["kind"]]))
    return pd.DataFrame(rows)


def plant(src, out, stories, places, first=None, last=None, workers=1):
    """Copy the day folders first..last from src to out with the stories in them. places is
    [(platform, warehouse, city)], the confirmed warehouses. Returns the answers."""
    src, out = Path(src), Path(out)
    if src.resolve() == out.resolve() or (out.exists() and any(out.iterdir())):
        raise ValueError(f"{out} is the source or already has files. Give a new folder.")
    folders = [p for p in sorted(src.iterdir()) if p.is_dir() and re.match(r"\d{4}-\d\d-\d\d", p.name)
               and (first or "") <= p.name[:10] <= (last or "9999")]
    ready = []
    for s in stories:
        s = dict(s)
        if s["kind"] == "short":
            if s["platform"] != "Blinkit":
                raise ValueError("A short story is only built for Blinkit.")
            s["names"] = {short_name(w) for p, w, c in places if (p, c) == (s["platform"], s["city"])}
            s["pos"] = _short_pos(folders, s, s["names"])
            if not s["pos"]:
                raise ValueError(f"{s['name']}: no PO line lands at a warehouse of {s['city']} from {s['arrive_from']} on.")
        ready.append(s)
    # A PO is dispatched the day after it is raised and can land up to four weeks later.
    supply_from = min((f"{pd.Timestamp(s['arrive_from']) - pd.Timedelta(days=28):%Y-%m-%d}" for s in ready if s["kind"] == "short"), default="9999")
    jobs = [(f, out / f.name, ready, supply_from) for f in folders]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            hits = list(pool.map(_day, jobs))
    else:
        hits = [_day(j) for j in jobs]
    unused = [s["name"] for s in ready if not any(s["name"] in h for h in hits)]
    if unused:
        raise ValueError(f"No sales rows match: {', '.join(unused)}")
    answers = _answers(ready)
    (out / ANSWERS).parent.mkdir(parents=True, exist_ok=True)
    _save(answers, out / ANSWERS)
    (out / LABEL).write_text("Test data with planted stories", encoding="utf-8")
    return answers
