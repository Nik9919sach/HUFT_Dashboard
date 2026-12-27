"""Runs the sales and supply generators day by day and writes one folder per day.

The real day (data_dir) can be in the old layout (four offtake files, product master, category size,
city and state list) or the client's layout (one sales file, pipeline/client_format.py).
layout="client" (the default from 25 Dec 2026) writes each day as the client sends it: one sales
file in place of those seven files, supply files as before. huft_only=True keeps only HUFT's rows
in that file (about 13 MB a day in place of about 110 MB), with the same dashboard numbers.
layout="old" writes the seven files as before.
"""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import client_format as cf
from pipeline import geo, load

from . import config as C
from . import supply as S
from .indent import indent_snapshot, write_indent
from .events import Calendar
from .sales import OfftakeChain, category_size_day, rng_for

OFFTAKE = {
    "QC_Offtake_Fact_Blinkit_Dog.csv": "Blinkit",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv": "Blinkit",
    "QC_Offtake_Fact_Zepto.csv": "Zepto",
    "QC_Offtake_Fact_Instamart.csv": "Instamart",
}
PRODUCT_MASTER = "QC_Product_Master.csv"
ZEPTO_INV, IM_INV = "Zepto Inventory Dump.csv", "Instamart Inventory Dump.csv"
BLINKIT_INV = "Blinkit Inventory Dump.csv"   # made up: Blinkit sends no stock file yet (27 Dec 2026)
CATEGORY_SIZE = "QC_Category_Size.csv"
INDENT = "B2B Indent Fill Rate - All Platforms.xlsx"
SCORECARDS = ["Blinkit PO Fill Rate Scorecard - 19 Oct 2026.csv", "Blinkit PO Fill Rate Scorecard - 26 Oct 2026.csv"]


def _read_str(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _write(df, path):
    df.to_csv(path, index=False, na_rep="", lineterminator="\n")


def _real_offtake(data_dir):
    """The real day's four offtake files: the files themselves, or cut from the client's file."""
    if all((data_dir / name).exists() for name in OFFTAKE):
        return {name: data_dir / name for name in OFFTAKE}, None
    base = cf.base_file(data_dir)
    if base is None:
        raise FileNotFoundError(f"No offtake files in {data_dir}")
    frame = cf.read(base)
    return cf.split_old(frame), frame


def _real_category_size(data_dir, client_frame):
    if (data_dir / CATEGORY_SIZE).exists():
        return _read_str(data_dir / CATEGORY_SIZE)
    return cf.category_sizes(client_frame)


def _write_client_day(day_frames, master, sizes, cities, path, huft_only):
    offtake = pd.concat(list(day_frames.values()), ignore_index=True)
    _write(cf.to_client(offtake, master, sizes, cities, huft_only=huft_only), path)


def generate(start="2026-10-01", days=7, seed=42, data_dir="data", out_dir="data/generated",
             layout="client", huft_only=False, full_days=(), write_from=None, events=True, on_day=None,
             blinkit_stock_only=False):
    """full_days: day numbers (1 is the real day) written with every brand even when huft_only is on,
    for speed tests on full-size files.

    write_from: first date to write ("2026-12-30"). Every day from start is still worked out, so the
    stock and PO history carry on, but only days from write_from are written. That is how test data
    is added after days already in a folder, with no gap and without touching those days.
    events: the odd events after config.EXTENSION_START (pipeline/generator/events.py).
    on_day: called with (date, written) after each day, for progress.
    blinkit_stock_only: write only the Blinkit stock file into each day folder, for folders made before
    it existed. Every number is worked out the same way, so the file matches a full run's."""
    if layout not in ("client", "old"):
        raise ValueError("layout is 'client' or 'old'")
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sources, client_frame = _real_offtake(data_dir)
    if layout == "old" and client_frame is not None:
        raise ValueError("layout='old' needs the four old offtake files in data_dir")
    start_ts = pd.Timestamp(start)
    keys = load.huft_product_keys(data_dir)
    huft_ids = {p: set(keys.loc[keys["Platform"] == p, "Product ID"]) for p in ["Blinkit", "Zepto", "Instamart"]}

    region_of_city = geo.load_geo(data_dir).set_index("city")["region"].to_dict()
    chains = {name: OfftakeChain(name, sources[name], plat, huft_ids[plat], seed, region_of_city, start_ts)
              for name, plat in OFFTAKE.items()}
    master = load.read_master(data_dir)
    cities = geo.read_city_states(data_dir)
    d1 = {p: 0.0 for p in huft_ids}
    for ch in chains.values():
        d1[ch.platform] += float(np.nansum(np.where(ch.huft, ch.qty1, np.nan)))

    tpl = {n: _read_str(data_dir / n) for n in [
        "Blinkit PO Dump.csv", "Zepto PO Dump.csv", "Zepto GRN Dump.csv", "Instamart PO Dump.csv", "Instamart GRN Dump.csv"]}
    sims = {
        "Blinkit": S.Sim("Blinkit", tpl["Blinkit PO Dump.csv"], "units_ordered", "facility_name",
                         d1["Blinkit"], C.TREND_PER_DAY["Blinkit"], start_ts, seed, "item_id"),
        "Zepto": S.Sim("Zepto", tpl["Zepto PO Dump.csv"], "Qty", "Del Location",
                       d1["Zepto"], C.TREND_PER_DAY["Zepto"], start_ts, seed, "SKU"),
        "Instamart": S.Sim("Instamart", tpl["Instamart PO Dump.csv"], "OrderedQty", "FacilityName",
                           d1["Instamart"], C.TREND_PER_DAY["Instamart"], start_ts, seed, "SkuCode"),
    }

    category = _real_category_size(data_dir, client_frame)
    card_templates = pd.concat([_read_str(data_dir / n) for n in SCORECARDS], ignore_index=True)
    indent_templates = pd.read_excel(data_dir / INDENT, sheet_name="B2B Fill Rate", dtype=str).fillna("")
    zinv = _read_str(data_dir / ZEPTO_INV)
    iinv = _read_str(data_dir / IM_INV)
    z_units = pd.to_numeric(zinv["Units"]).to_numpy()
    i_units = pd.to_numeric(iinv["WarehouseQtyAvailable"]).to_numpy()
    first_write = pd.Timestamp(write_from) if write_from is not None else start_ts
    end_ts = start_ts + pd.Timedelta(days=days - 1)
    cal = None
    if events and end_ts >= pd.Timestamp(C.EXTENSION_START):
        cal = Calendar(chains, huft_ids, master, cities, category, sims, seed)
        if not blinkit_stock_only:
            cal.write_answers(out_dir)
    b_tpl = S.blinkit_stock_template(tpl["Blinkit PO Dump.csv"], card_templates)
    b_weight = b_tpl["weight"].to_numpy(float)
    b_units = S.blinkit_start_stock(b_tpl, round(C.BLINKIT_START_COVER_DAYS * d1["Blinkit"]), rng_for(seed, "binv", 0))
    b_sold = d1["Blinkit"]        # recent units sold a day, for the warehouse's own outflow

    for t in range(1, days + 1):
        o = t - 1
        date = start_ts + pd.Timedelta(days=o)
        stock_write = date >= first_write
        write = stock_write and not blinkit_stock_only     # every file but the Blinkit stock file
        folder = out_dir / date.strftime("%Y-%m-%d")
        if stock_write:
            folder.mkdir(parents=True, exist_ok=True)
        sizes_today = None
        if write:
            sizes_today = category if t == 1 else category_size_day(category, t, date, seed, region_of_city, start_ts)
            if cal is not None:
                sizes_today = cal.apply_sizes(sizes_today, date)
        if write and layout == "old":
            shutil.copyfile(data_dir / PRODUCT_MASTER, folder / PRODUCT_MASTER)
            if t == 1:
                shutil.copyfile(data_dir / CATEGORY_SIZE, folder / CATEGORY_SIZE)
            else:
                _write(sizes_today, folder / CATEGORY_SIZE)

        sold = {p: 0.0 for p in huft_ids}
        day_frames = {}
        for name, ch in chains.items():
            if t == 1:
                if write and layout == "old":
                    shutil.copyfile(data_dir / name, folder / name)
                day_frames[name] = ch.df
                sold[ch.platform] += float(np.nansum(np.where(ch.huft, ch.qty1, np.nan)))
            else:
                df, huft_units = ch.day(t, date)
                if cal is not None and cal.active(date):
                    df = cal.apply_sales(ch.platform, df, date, t)
                    ids = huft_ids[ch.platform] | cal.huft_products(ch.platform, date)
                    q = pd.to_numeric(df["Offtake (Qty)"], errors="coerce").to_numpy(float)
                    huft_units = float(np.nansum(np.where(df["Product ID"].isin(ids).to_numpy(), q, np.nan)))
                if write and layout == "old":
                    _write(df, folder / name)
                day_frames[name] = df
                sold[ch.platform] += huft_units
        if write and layout == "client":
            target = folder / cf.CLIENT_SALES_FILE
            slim = huft_only and t not in set(full_days)
            if t == 1 and client_frame is not None and not slim:
                shutil.copyfile(cf.base_file(data_dir), target)     # the real file, byte for byte
            else:
                day_master = cal.master_for(master, date) if cal is not None else master
                _write_client_day(day_frames, day_master, sizes_today, cities, target, slim)
            if cal is not None:
                cal.after_write(out_dir, date, target)

        if write:
            _write(S.blinkit_po(sims["Blinkit"], o), folder / "Blinkit PO Dump.csv")
            _write(S.zepto_po(sims["Zepto"], o), folder / "Zepto PO Dump.csv")
            _write(S.zepto_grn(sims["Zepto"], o, tpl["Zepto GRN Dump.csv"]), folder / "Zepto GRN Dump.csv")
            if date.weekday() == C.SCORECARD_WEEKDAY:
                card = S.blinkit_scorecard(sims["Blinkit"], o, card_templates)
                _write(card, folder / f"Blinkit PO Fill Rate Scorecard - {date:%d %b %Y}.csv")
            write_indent(indent_snapshot(sims, o, indent_templates, start_ts), folder / INDENT)
        im_po = S.instamart_po(sims["Instamart"], o) if write else None
        if write:
            _write(im_po, folder / "Instamart PO Dump.csv")
            _write(S.instamart_grn(sims["Instamart"], o, tpl["Instamart GRN Dump.csv"]), folder / "Instamart GRN Dump.csv")

        if t > 1:
            b_sold = 0.8 * b_sold + 0.2 * sold["Blinkit"]
            b_units = S.step_stock_weighted(b_units, sims["Blinkit"].received_on(o),
                                            S.blinkit_outflow(sold["Blinkit"], int(b_units.sum()), b_sold), b_weight,
                                            rng_for(seed, "binv", t))
        if stock_write:
            _write(S.blinkit_stock_file(b_tpl, b_units, S.blinkit_open_po(sims["Blinkit"], o, b_tpl)), folder / BLINKIT_INV)

        if t == 1:
            if write:
                shutil.copyfile(data_dir / ZEPTO_INV, folder / ZEPTO_INV)
                shutil.copyfile(data_dir / IM_INV, folder / IM_INV)
            continue
        z_units = S.step_stock(z_units, sims["Zepto"].received_on(o), sold["Zepto"], rng_for(seed, "zinv", t))
        i_units = S.step_stock(i_units, sims["Instamart"].received_on(o), sold["Instamart"], rng_for(seed, "iinv", t))
        if not write:
            if on_day is not None:
                on_day(date, stock_write)
            continue
        out = zinv.copy()
        out["Units"] = z_units
        _write(out, folder / ZEPTO_INV)

        out = iinv.copy()
        out["WarehouseQtyAvailable"] = i_units
        open_po = im_po[im_po["Status"] == "CONFIRMED"]
        if len(open_po):
            agg = open_po.groupby(["FacilityName", "SkuCode"]).agg(
                q=("BalancedQty", "sum"), ids=("PoNumber", lambda s: "[" + '","'.join(sorted(set(s))) + "]"))
            key = pd.MultiIndex.from_arrays([out["FacilityName"], out["SkuCode"]])
            q = agg["q"].reindex(key).to_numpy()
            ids = agg["ids"].reindex(key).to_numpy()
            out["OpenPoQuantity"] = np.where(pd.isna(q), 0, q).astype(int)
            out["OpenPos"] = np.where(pd.isna(ids), "[]", ids)
        _write(out, folder / IM_INV)
        if on_day is not None:
            on_day(date, True)
    return out_dir
