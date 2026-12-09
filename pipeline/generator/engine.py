"""Runs the sales and supply generators day by day and writes one folder per day."""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import load

from . import config as C
from . import supply as S
from .sales import OfftakeChain, category_size_day, rng_for

OFFTAKE = {
    "QC_Offtake_Fact_Blinkit_Dog.csv": "Blinkit",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv": "Blinkit",
    "QC_Offtake_Fact_Zepto.csv": "Zepto",
    "QC_Offtake_Fact_Instamart.csv": "Instamart",
}
PRODUCT_MASTER = "QC_Product_Master.csv"
ZEPTO_INV, IM_INV = "Zepto Inventory Dump.csv", "Instamart Inventory Dump.csv"
CATEGORY_SIZE = "QC_Category_Size.csv"


def _read_str(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _write(df, path):
    df.to_csv(path, index=False, na_rep="", lineterminator="\n")


def generate(start="2026-10-01", days=7, seed=42, data_dir="data", out_dir="data/generated"):
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    start_ts = pd.Timestamp(start)
    keys = load.huft_product_keys(data_dir)
    huft_ids = {p: set(keys.loc[keys["Platform"] == p, "Product ID"]) for p in ["Blinkit", "Zepto", "Instamart"]}

    chains = {name: OfftakeChain(name, data_dir / name, plat, huft_ids[plat], seed) for name, plat in OFFTAKE.items()}
    d1 = {p: 0.0 for p in huft_ids}
    for ch in chains.values():
        d1[ch.platform] += float(np.nansum(np.where(ch.huft, ch.qty1, np.nan)))

    tpl = {n: _read_str(data_dir / n) for n in [
        "Blinkit PO Dump.csv", "Zepto PO Dump.csv", "Zepto GRN Dump.csv", "Instamart PO Dump.csv", "Instamart GRN Dump.csv"]}
    sims = {
        "Blinkit": S.Sim("Blinkit", tpl["Blinkit PO Dump.csv"], "units_ordered", "facility_name",
                         d1["Blinkit"], C.TREND_PER_DAY["Blinkit"], start_ts, seed),
        "Zepto": S.Sim("Zepto", tpl["Zepto PO Dump.csv"], "Qty", "Del Location",
                       d1["Zepto"], C.TREND_PER_DAY["Zepto"], start_ts, seed),
        "Instamart": S.Sim("Instamart", tpl["Instamart PO Dump.csv"], "OrderedQty", "FacilityName",
                           d1["Instamart"], C.TREND_PER_DAY["Instamart"], start_ts, seed),
    }

    category = _read_str(data_dir / CATEGORY_SIZE)
    zinv = _read_str(data_dir / ZEPTO_INV)
    iinv = _read_str(data_dir / IM_INV)
    z_units = pd.to_numeric(zinv["Units"]).to_numpy()
    i_units = pd.to_numeric(iinv["WarehouseQtyAvailable"]).to_numpy()

    for t in range(1, days + 1):
        o = t - 1
        date = start_ts + pd.Timedelta(days=o)
        folder = out_dir / date.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(data_dir / PRODUCT_MASTER, folder / PRODUCT_MASTER)
        if t == 1:
            shutil.copyfile(data_dir / CATEGORY_SIZE, folder / CATEGORY_SIZE)
        else:
            _write(category_size_day(category, t, date, seed), folder / CATEGORY_SIZE)

        sold = {p: 0.0 for p in huft_ids}
        for name, ch in chains.items():
            if t == 1:
                shutil.copyfile(data_dir / name, folder / name)
                sold[ch.platform] += float(np.nansum(np.where(ch.huft, ch.qty1, np.nan)))
            else:
                df, huft_units = ch.day(t, date)
                _write(df, folder / name)
                sold[ch.platform] += huft_units

        _write(S.blinkit_po(sims["Blinkit"], o), folder / "Blinkit PO Dump.csv")
        _write(S.zepto_po(sims["Zepto"], o), folder / "Zepto PO Dump.csv")
        _write(S.zepto_grn(sims["Zepto"], o, tpl["Zepto GRN Dump.csv"]), folder / "Zepto GRN Dump.csv")
        im_po = S.instamart_po(sims["Instamart"], o)
        _write(im_po, folder / "Instamart PO Dump.csv")
        _write(S.instamart_grn(sims["Instamart"], o, tpl["Instamart GRN Dump.csv"]), folder / "Instamart GRN Dump.csv")

        if t == 1:
            shutil.copyfile(data_dir / ZEPTO_INV, folder / ZEPTO_INV)
            shutil.copyfile(data_dir / IM_INV, folder / IM_INV)
            continue
        z_units = S.step_stock(z_units, sims["Zepto"].received_on(o), sold["Zepto"], rng_for(seed, "zinv", t))
        out = zinv.copy()
        out["Units"] = z_units
        _write(out, folder / ZEPTO_INV)

        i_units = S.step_stock(i_units, sims["Instamart"].received_on(o), sold["Instamart"], rng_for(seed, "iinv", t))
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
    return out_dir
