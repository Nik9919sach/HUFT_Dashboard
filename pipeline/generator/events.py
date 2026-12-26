"""Odd events in the test data after 29 Dec 2026 (Nikhil's pick, 26 Dec 2026: the full list).

Sale days, the Zepto discount war and the seasons live in config and sales.py (they move demand
before the sales are drawn). Supply events live in supply.py. This file holds the rest, which change
a day's sales rows after they are drawn, or the files written for a day:

- one SKU out of stock for 7 days in one city
- an MRP rise on a few SKUs from 1 Apr 2027
- a new SKU launched in the middle of March, a SKU delisted in April, a city added on Instamart
- data problems: a missing day, the same day uploaded twice, a wrong file and its corrected
  re-upload, a file with one extra column, a day with one platform missing, a category share
  above 100% in a small city

Every event is written to the answer file (.answers/test_data_events.csv in the output folder,
which the dashboard engine skips because the folder name starts with a dot), so a check can see
the dashboard shows it. Who and what each event hits is picked from the real 1 Oct rows by a fixed
rule, so the same data folder always gives the same picks.
"""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .sales import rng_for

ANSWERS_DIR = ".answers"
ANSWERS_FILE = "test_data_events.csv"

STOCK_OUT = dict(start="2027-02-01", end="2027-02-07", platform="Blinkit")
MRP_RISE = dict(start="2027-04-01", factor=1.08, units_kept=0.94, per_platform=2)
NEW_SKU = dict(start="2027-03-15", platform="Blinkit", ramp_days=21, first_share=0.10, full_share=0.60,
               category="Dog Treats")
DELIST = dict(start="2027-04-15", platform="Instamart")
NEW_CITY = dict(start="2027-02-15", platform="Instamart", ramp_days=30, first_share=0.30, full_share=0.60)
MISSING_DAY = "2027-01-18"
DUPLICATE_DAY = "2027-02-22"
CORRECTED_DAY = dict(date="2027-03-08", platform="Zepto", wrong_factor=2.0)
EXTRA_COLUMN = dict(date="2027-04-05", column="Remarks")
PLATFORM_MISSING = dict(date="2027-04-20", platform="Instamart")
SHARE_OVER_100 = dict(date="2027-05-10", value="140.0")

SALES = ["Offtake (MRP)", "Offtake (SP)", "Offtake (Qty)"]
OSA = ["Wt. OSA %", "Avg. OSA %", "Wt. OSA % in LS", "Avg. OSA % in LS"]


def _ts(x):
    return pd.Timestamp(x)


def _num(series):
    return pd.to_numeric(series, errors="coerce").to_numpy(float)


def _units_by(frame, by):
    q = _num(frame["Offtake (Qty)"])
    return pd.Series(np.nan_to_num(q)).groupby([frame[c].to_numpy() for c in by]).sum()


def _put(df, mask, col, values):
    """Set numbers into a column, as text when the column holds text (MRP comes through as text)."""
    if pd.api.types.is_numeric_dtype(df[col]):
        df.loc[mask, col] = values
    else:
        df.loc[mask, col] = ["" if np.isnan(v) else f"{v:.2f}" for v in values]


class Calendar:
    """The events after 29 Dec, with their picks made once from the real day."""

    def __init__(self, chains, huft_ids, master, cities, sizes, sims, seed):
        self.seed = seed
        self.ext = _ts(C.EXTENSION_START)
        day1 = pd.concat([ch.df for ch in chains.values()], ignore_index=True)
        huft = day1[[pid in huft_ids.get(p, ()) for p, pid in zip(day1["Platform"], day1["Product ID"])]]
        units = _units_by(huft, ["Platform", "Product ID"])
        self.master = master

        def top(platform, k=1, skip=(), category=None):
            pool = units.loc[platform] if platform in units.index.get_level_values(0) else pd.Series(dtype=float)
            if category is not None:
                ok = set(huft.loc[(huft["Platform"] == platform) & (huft["Category"] == category), "Product ID"])
                pool = pool[pool.index.isin(ok)]
            pool = pool[~pool.index.isin(list(skip))]
            return list(pool.sort_values(ascending=False, kind="stable").index[:k])

        # stock out: Blinkit's best HUFT product, in its best city
        p = STOCK_OUT["platform"]
        self.stock_out_product = top(p)[0]
        rows = huft[(huft["Platform"] == p) & (huft["Product ID"] == self.stock_out_product)]
        self.stock_out_city = _units_by(rows, ["City"]).sort_values(ascending=False, kind="stable").index[0]
        # MRP rise: the two best HUFT products of each platform, other than the stock out one
        self.mrp_products = {plat: top(plat, MRP_RISE["per_platform"], skip={self.stock_out_product})
                             for plat in ["Blinkit", "Zepto", "Instamart"]}
        # new SKU: a copy of Blinkit's best Dog Treats product not picked above
        taken = {self.stock_out_product} | set(self.mrp_products["Blinkit"])
        self.new_template = top(NEW_SKU["platform"], skip=taken, category=NEW_SKU["category"])[0]
        used = set(master.loc[master["Platform"] == NEW_SKU["platform"], "Product ID"])
        new_id = 900001
        while str(new_id) in used:
            new_id += 1
        self.new_product = str(new_id)
        tpl = master[(master["Platform"] == NEW_SKU["platform"]) & (master["Product ID"] == self.new_template)].iloc[0]
        item_ids = set(master["Item ID"].astype(str))
        item = 99000001
        while str(item) in item_ids:
            item += 1
        self.new_master_row = {c: tpl.get(c, "") for c in master.columns}
        self.new_master_row.update({"Product ID": self.new_product, "Item ID": str(item),
                                    "Product Title": f"{tpl['Product Title']} New Pack"})
        if "Own Brand SKU (has Item ID)" in master.columns:
            self.new_master_row["Own Brand SKU (has Item ID)"] = "Yes"
        # delist: Instamart's tenth best HUFT product (a steady seller, not a top one)
        ranked = top(DELIST["platform"], 10, skip=set(self.mrp_products["Instamart"]))
        self.delisted = ranked[-1]
        # new city on Instamart: the city where Blinkit sells most HUFT units among cities with a
        # known state that Instamart does not have yet; its rows copy Instamart's best city in that state
        state = dict(zip(cities["City"].astype(str).str.strip(), cities["State"].astype(str).str.strip()))
        im_cities = set(day1.loc[day1["Platform"] == "Instamart", "City"])
        im_units = _units_by(huft[huft["Platform"] == "Instamart"], ["City"])
        bl_units = _units_by(huft[huft["Platform"] == "Blinkit"], ["City"]).sort_values(ascending=False, kind="stable")
        self.new_city = self.new_city_source = None
        for city in bl_units.index:
            st = state.get(city, "")
            if city in im_cities or not st:
                continue
            same = [c for c in im_cities if state.get(c, "") == st and c in im_units.index]
            if same:
                self.new_city = city
                self.new_city_source = max(same, key=lambda c: (im_units[c], c))
                break
        # a small city for the share above 100%: the Zepto HUFT city with the fewest units sold
        z = _units_by(huft[huft["Platform"] == "Zepto"], ["City"])
        z = z[z > 0].sort_values(kind="stable")
        self.small_city = z.index[0] if len(z) else None
        self.short_facility = sims["Blinkit"].short_facility if sims else None

    # ------------------------------------------------------------- sales rows

    def active(self, date):
        return _ts(date) >= self.ext

    def apply_sales(self, platform, df, date, t):
        """Change one offtake file's rows for one day. Returns a new frame."""
        date = _ts(date)
        if not self.active(date):
            return df
        df = df.copy()
        if platform == STOCK_OUT["platform"] and _ts(STOCK_OUT["start"]) <= date <= _ts(STOCK_OUT["end"]):
            m = ((df["Product ID"] == self.stock_out_product) & (df["City"] == self.stock_out_city)).to_numpy()
            for c in SALES:
                df.loc[m, c] = np.nan
            for c in OSA:
                df.loc[m, c] = 0.0
            df.loc[m, ["Est. Category Share", "Est. Category Share (SP)"]] = 0.0
        if date >= _ts(MRP_RISE["start"]):
            m = df["Product ID"].isin(self.mrp_products.get(platform, [])).to_numpy()
            if m.any():
                rng = rng_for(self.seed, "mrp-rise-" + platform, t)
                f = MRP_RISE["factor"]
                mrp = np.round(_num(df.loc[m, "MRP"]) * f, 2)
                sp = np.round(_num(df.loc[m, "Selling Price"]) * f, 2)
                q = _num(df.loc[m, "Offtake (Qty)"])
                kept = np.where(np.isnan(q), np.nan, rng.binomial(np.nan_to_num(q).astype(int), MRP_RISE["units_kept"]))
                kept = np.where(kept == 0, np.nan, kept)
                _put(df, m, "MRP", mrp)
                _put(df, m, "Selling Price", sp)
                df.loc[m, "Offtake (Qty)"] = kept
                df.loc[m, "Offtake (MRP)"] = np.where(np.isnan(kept), np.nan, np.round(kept * mrp, 2))
                df.loc[m, "Offtake (SP)"] = np.where(np.isnan(kept), np.nan, np.round(kept * sp, 2))
        if platform == DELIST["platform"] and date >= _ts(DELIST["start"]):
            df = df[df["Product ID"] != self.delisted]
        add = []
        if platform == NEW_SKU["platform"] and date >= _ts(NEW_SKU["start"]):
            tpl = df[df["Product ID"] == self.new_template]
            if len(tpl):
                days = (date - _ts(NEW_SKU["start"])).days
                share = NEW_SKU["first_share"] + (NEW_SKU["full_share"] - NEW_SKU["first_share"]) * min(days / NEW_SKU["ramp_days"], 1.0)
                add.append(self._copy_rows(tpl, share, rng_for(self.seed, "new-sku", t), product=self.new_product))
        if platform == NEW_CITY["platform"] and self.new_city and date >= _ts(NEW_CITY["start"]):
            src = df[df["City"] == self.new_city_source]
            if len(src):
                days = (date - _ts(NEW_CITY["start"])).days
                share = NEW_CITY["first_share"] + (NEW_CITY["full_share"] - NEW_CITY["first_share"]) * min(days / NEW_CITY["ramp_days"], 1.0)
                add.append(self._copy_rows(src, share, rng_for(self.seed, "new-city", t), city=self.new_city))
        if add:
            df = pd.concat([df] + add, ignore_index=True)
        return df.reset_index(drop=True)

    @staticmethod
    def _copy_rows(rows, share, rng, product=None, city=None):
        out = rows.copy()
        if product is not None:
            out["Product ID"] = product
        if city is not None:
            out["City"] = city
        q = _num(out["Offtake (Qty)"])
        kept = rng.binomial(np.nan_to_num(q).astype(int), share).astype(float)
        kept = np.where(kept > 0, kept, np.nan)
        mrp, sp = _num(out["MRP"]), _num(out["Selling Price"])
        out["Offtake (Qty)"] = kept
        out["Offtake (MRP)"] = np.where(np.isnan(kept), np.nan, np.round(kept * np.nan_to_num(mrp), 2))
        out["Offtake (SP)"] = np.where(np.isnan(kept), np.nan, np.round(kept * np.nan_to_num(sp), 2))
        out.loc[np.isnan(kept), ["Est. Category Share", "Est. Category Share (SP)"]] = 0.0
        return out

    def apply_sizes(self, sizes, date):
        """Category size rows for the new Instamart city: half of its source city's sizes."""
        date = _ts(date)
        if not (self.active(date) and self.new_city and date >= _ts(NEW_CITY["start"])):
            return sizes
        src = sizes[(sizes["Platform"] == NEW_CITY["platform"]) & (sizes["City"] == self.new_city_source)].copy()
        if src.empty:
            return sizes
        src["City"] = self.new_city
        for c in ["Est. Category Size", "Est. Category Size (SP)"]:
            v = _num(src[c]) * 0.5
            src[c] = pd.Series(np.round(v, 2)).map(lambda x: "" if np.isnan(x) else f"{x:.2f}").to_numpy()
        return pd.concat([sizes, src], ignore_index=True)

    def master_for(self, master, date):
        """The product master with the new SKU from its launch day (the client's file carries the
        product's details on each row, so the dashboard learns it from the file)."""
        if self.active(date) and _ts(date) >= _ts(NEW_SKU["start"]):
            return pd.concat([master, pd.DataFrame([self.new_master_row])], ignore_index=True)
        return master

    def huft_products(self, platform, date):
        if platform == NEW_SKU["platform"] and self.active(date) and _ts(date) >= _ts(NEW_SKU["start"]):
            return {self.new_product}
        return set()

    # ------------------------------------------------------------- files

    def after_write(self, out_dir, date, sales_path):
        """Data problems, made on the sales file just written for this day. Returns the path the
        day's true numbers are in (None when the day has no sales file)."""
        day = _ts(date).strftime("%Y-%m-%d")
        if not self.active(date):
            return sales_path
        out_dir = Path(out_dir)
        if day == MISSING_DAY:
            truth = out_dir / ANSWERS_DIR / "missing_day" / day / sales_path.name
            truth.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(sales_path), truth)
            return None
        if day == DUPLICATE_DAY:
            dup = out_dir / f"{day} copy"
            dup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sales_path, dup / sales_path.name)
        if day == CORRECTED_DAY["date"]:
            frame = pd.read_csv(sales_path, dtype=str, keep_default_na=False)
            good = frame.copy()
            m = frame["Platform"].eq(CORRECTED_DAY["platform"]) & frame["Offtake (Qty)"].ne("")
            for c in SALES:
                v = _num(frame.loc[m, c]) * CORRECTED_DAY["wrong_factor"]
                frame.loc[m, c] = [str(int(round(x))) if c == "Offtake (Qty)" else f"{x:.2f}" for x in v]
            frame.to_csv(sales_path, index=False, lineterminator="\n")          # the wrong file first
            fixed = out_dir / f"{day} corrected"
            fixed.mkdir(parents=True, exist_ok=True)
            good.to_csv(fixed / sales_path.name, index=False, lineterminator="\n")   # then the fix, newer
            return fixed / sales_path.name
        if day == EXTRA_COLUMN["date"]:
            frame = pd.read_csv(sales_path, dtype=str, keep_default_na=False)
            frame[EXTRA_COLUMN["column"]] = "checked"
            frame.to_csv(sales_path, index=False, lineterminator="\n")
        if day == PLATFORM_MISSING["date"]:
            frame = pd.read_csv(sales_path, dtype=str, keep_default_na=False)
            truth = out_dir / ANSWERS_DIR / "platform_missing" / day / sales_path.name
            truth.parent.mkdir(parents=True, exist_ok=True)
            frame.to_csv(truth, index=False, lineterminator="\n")
            frame[frame["Platform"] != PLATFORM_MISSING["platform"]].to_csv(sales_path, index=False, lineterminator="\n")
            return truth
        if day == SHARE_OVER_100["date"] and self.small_city:
            frame = pd.read_csv(sales_path, dtype=str, keep_default_na=False)
            m = (frame["Platform"].eq("Zepto") & frame["City"].eq(self.small_city) & frame["Offtake (Qty)"].ne("")).to_numpy()
            if m.any():
                i = np.flatnonzero(m)[0]
                frame.loc[frame.index[i], "Est. Category Share"] = SHARE_OVER_100["value"]
                frame.to_csv(sales_path, index=False, lineterminator="\n")
        return sales_path

    # ------------------------------------------------------------- answer file

    def answers(self):
        r = []

        def add(event, kind, start, end, platform="", city="", product="", detail="", shows=""):
            r.append(dict(event=event, kind=kind, start=start, end=end, platform=platform, city=city,
                          product_id=product, detail=detail, dashboard_should_show=shows))

        for w in C.SALE_WINDOWS:
            plats = "all" if w["platforms"] is None else ", ".join(sorted(w["platforms"]))
            add(w["name"], "sale", w["start"], w["end"], plats,
                detail=f"units up {w['units_lift']:.0%}, discount up {w['extra_discount'] * 100:.0f} points",
                shows="higher units and discount on these days than the days around them")
        for s in C.SEASONS:
            pts = sorted(s["points"].items())
            later = [(d, v) for d, v in pts if _ts(d) >= self.ext]
            if not later:
                continue
            add(s["name"], "season", later[0][0], later[-1][0], "all", ", ".join(sorted(s["regions"])),
                detail="categories: " + ", ".join(sorted(s["categories"])) + "; levels " +
                ", ".join(f"{d} {v:.2f}" for d, v in pts),
                shows="these categories in these regions move with the levels")
        add("Yearly growth", "trend", C.EXTENSION_START, "",
            "all", detail="; ".join(f"{p} {g:.0%} a year" for p, g in C.YEARLY_GROWTH.items()),
            shows="slow steady growth, no runaway")
        add("SKU out of stock in one city", "stock out", STOCK_OUT["start"], STOCK_OUT["end"],
            STOCK_OUT["platform"], self.stock_out_city, self.stock_out_product,
            "no sales, OSA 0 for 7 days", "zero units and OSA 0 for this product in this city on these days")
        for plat, prods in self.mrp_products.items():
            for p in prods:
                add("MRP rise", "price", MRP_RISE["start"], "", plat, product=p,
                    detail=f"MRP and selling price up {MRP_RISE['factor'] - 1:.0%}, about 6% fewer units",
                    shows="higher ASP for this product from this date, discount % unchanged")
        add("New SKU launched", "range", NEW_SKU["start"], "", NEW_SKU["platform"], product=self.new_product,
            detail=f"copy of {self.new_template} ({self.new_master_row['Product Title']}), ramps up over {NEW_SKU['ramp_days']} days",
            shows="a new HUFT product with sales only from this date")
        add("SKU delisted", "range", DELIST["start"], "", DELIST["platform"], product=self.delisted,
            detail="no rows at all from this date", shows="this product stops showing from this date")
        if self.new_city:
            add("City added", "range", NEW_CITY["start"], "", NEW_CITY["platform"], self.new_city,
                detail=f"rows copied from {self.new_city_source}, ramps up over {NEW_CITY['ramp_days']} days",
                shows="a new Instamart city from this date, city count up by one")
        add("Long lead times", "supply", C.LONG_LEAD["start"], C.LONG_LEAD["end"], "all",
            detail=f"PO lines raised in these days take {C.LONG_LEAD['factor']}x longer to arrive",
            shows="longer PO to GRN days for POs raised in March")
        add("Many expired POs", "supply", C.MANY_EXPIRED["start"], C.MANY_EXPIRED["end"],
            ", ".join(sorted(C.MANY_EXPIRED["platforms"])),
            detail=f"half of the PO lines raised in these days get nothing", shows="lower fill rate for these POs")
        add("One warehouse short", "supply", C.WAREHOUSE_SHORT["start"], C.WAREHOUSE_SHORT["end"], "Blinkit",
            product="", city=str(self.short_facility or ""),
            detail="every PO line due to land at this warehouse in these days gets nothing (city column holds the warehouse)",
            shows="lower fill rate for this warehouse")
        add("Missing day", "data problem", MISSING_DAY, MISSING_DAY, "all",
            detail="no sales file that day (supply files are there); the true file is in .answers/missing_day",
            shows="a gap in sales on this day")
        add("Same day uploaded twice", "data problem", DUPLICATE_DAY, DUPLICATE_DAY, "all",
            detail=f"the same sales file also sits in the folder '{DUPLICATE_DAY} copy'",
            shows="numbers counted once, not twice")
        add("Wrong file then corrected re-upload", "data problem", CORRECTED_DAY["date"], CORRECTED_DAY["date"],
            CORRECTED_DAY["platform"],
            detail=f"day folder file has {CORRECTED_DAY['platform']} sales doubled; the right file is in '{CORRECTED_DAY['date']} corrected' and is newer",
            shows="the corrected numbers, not the doubled ones")
        add("File with one extra column", "data problem", EXTRA_COLUMN["date"], EXTRA_COLUMN["date"], "all",
            detail=f"extra column '{EXTRA_COLUMN['column']}' at the end", shows="the day loads as normal")
        add("One platform missing for a day", "data problem", PLATFORM_MISSING["date"], PLATFORM_MISSING["date"],
            PLATFORM_MISSING["platform"],
            detail="the sales file has no Instamart rows; the full file is in .answers/platform_missing",
            shows="no Instamart sales on this day")
        if self.small_city:
            add("Category share above 100%", "data problem", SHARE_OVER_100["date"], SHARE_OVER_100["date"], "Zepto",
                self.small_city, detail=f"one row has Est. Category Share {SHARE_OVER_100['value']}",
                shows="the dashboard works out its own share and is not thrown off")
        return pd.DataFrame(r)

    def write_answers(self, out_dir):
        path = Path(out_dir) / ANSWERS_DIR / ANSWERS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        self.answers().to_csv(path, index=False, lineterminator="\n")
        return path
