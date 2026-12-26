"""Day by day Gobble Cube offtake files.

Day 1 is the real file. Every later day keeps the same rows (same city and product
grid, same MRP) and moves four things:

- availability (OSA, listing): small drift, some lines go out of stock and some come back
- price: discount wobbles by city and day, and lifts on promo days
- sales: a Poisson draw per line. Lines that sold on day 1 sell a little less than on day 1,
  lines that did not sell may sell a unit or two. The total stays near day 1 and moves with
  the weekday, a slow trend, a promo and noise.
- category share: follows the sales.
"""
import zlib

import numpy as np
import pandas as pd

from . import config as C

NUMERIC = [
    "Offtake (MRP)", "Offtake (SP)", "Offtake (Qty)", "Est. Category Share", "Est. Category Share (SP)",
    "Wt. OSA %", "Avg. OSA %", "DS Listing %", "Wt. OSA % in LS", "Avg. OSA % in LS",
    "Wt. Discount %", "MRP", "Selling Price",
]


def rng_for(seed, label, day):
    return np.random.default_rng([int(seed), zlib.crc32(label.encode()), int(day)])


def season_factor(region, category, date, start):
    """Demand factor for one region and category on a date, against the first day.

    1.0 when no season in config.SEASONS covers the region and category.
    """
    factor = 1.0
    for season in C.SEASONS:
        if region in season["regions"] and category in season["categories"]:
            factor *= _season_level(season, date) / _season_level(season, start)
    return factor


def _season_level(season, date):
    pts = sorted((pd.Timestamp(k), v) for k, v in season["points"].items())
    x = [p[0].value for p in pts]
    y = [p[1] for p in pts]
    return float(np.interp(pd.Timestamp(date).value, x, y))


def season_multiplier(regions, categories, date, start):
    """season_factor for many rows at once (arrays of region and category)."""
    out = np.ones(len(regions))
    regions, categories = np.asarray(regions), np.asarray(categories)
    for season in C.SEASONS:
        mask = np.isin(regions, list(season["regions"])) & np.isin(categories, list(season["categories"]))
        if mask.any():
            out[mask] *= _season_level(season, date) / _season_level(season, start)
    return out


def growth_factor(platform, t, date):
    """Trend on day t against the real day. Up to 29 Dec 2026 it compounds TREND_PER_DAY every day,
    as the 90 days in Drive were made. From config.EXTENSION_START it grows at YEARLY_GROWTH from
    the level the day before."""
    date = pd.Timestamp(date)
    ext = pd.Timestamp(C.EXTENSION_START)
    if date < ext:
        return (1.0 + C.TREND_PER_DAY[platform]) ** (t - 1)
    since = (date - ext).days + 1                     # 1 on EXTENSION_START
    t_before = t - since                              # day number of the day before EXTENSION_START
    return ((1.0 + C.TREND_PER_DAY[platform]) ** (t_before - 1)
            * (1.0 + C.YEARLY_GROWTH[platform]) ** (since / 365.0))


def sale_window(platform, date):
    """The sale in config.SALE_WINDOWS that covers this platform and date, or None.
    Only dates from config.EXTENSION_START on (earlier days use PROMO_DAYS)."""
    date = pd.Timestamp(date)
    if date < pd.Timestamp(C.EXTENSION_START):
        return None
    for w in C.SALE_WINDOWS:
        if pd.Timestamp(w["start"]) <= date <= pd.Timestamp(w["end"]) and (
                w["platforms"] is None or platform in w["platforms"]):
            return w
    return None


def promo_lift(platform, t, date):
    w = sale_window(platform, date)
    if w is not None:
        return 1.0 + w["units_lift"]
    return (1.0 + C.PROMO_UNITS_LIFT) if t in C.PROMO_DAYS else 1.0


def promo_discount(platform, t, date):
    w = sale_window(platform, date)
    if w is not None:
        return w["extra_discount"]
    return C.PROMO_EXTRA_DISCOUNT if t in C.PROMO_DAYS else 0.0


def market_factor(platform, t, date):
    """Planned demand on day t against the real day: weekday x trend x promo."""
    return C.WEEKDAY_FACTOR[date.weekday()] * growth_factor(platform, t, date) * promo_lift(platform, t, date)


def category_size_day(df, t, date, seed, region_of_city=None, start=None):
    """Category size for day t: the real day moved by the market factor, the regional
    seasons and a little noise."""
    rng = rng_for(seed, "category-size", t)
    out = df.copy()
    out["Date"] = date.strftime("%Y-%m-%d")
    factor = out["Platform"].map(lambda p: market_factor(p, t, date)).to_numpy()
    if region_of_city is not None:
        regions = out["City"].map(region_of_city).fillna("Other").to_numpy()
        factor = factor * season_multiplier(regions, out["Category"].to_numpy(), date, start)
    noise = np.exp(rng.normal(0, 0.05, len(out)))
    for col in ["Est. Category Size", "Est. Category Size (SP)"]:
        v = pd.to_numeric(out[col], errors="coerce").to_numpy() * factor * noise
        out[col] = pd.Series(np.round(v, 2)).map(lambda x: "" if np.isnan(x) else f"{x:.2f}").to_numpy()
    return out


class OfftakeChain:
    """One offtake file followed from day 1 to the last day."""

    def __init__(self, name, path, platform, huft_ids, seed, region_of_city=None, start=None):
        self.name, self.platform, self.seed = name, platform, seed
        self.start = pd.Timestamp(start) if start is not None else None
        # path: an old offtake file, or the same rows already read as text (from the client's file)
        self.df = path.copy() if isinstance(path, pd.DataFrame) else pd.read_csv(path, dtype=str, keep_default_na=False)
        regions = self.df["City"].map(region_of_city or {}).fillna("Other")
        self.regions = regions.to_numpy()
        self.categories = self.df["Category"].to_numpy()
        n = len(self.df)
        self.n = n
        num = {c: pd.to_numeric(self.df[c], errors="coerce").to_numpy(float) for c in NUMERIC}
        self.mrp = num["MRP"]
        self.sp1 = num["Selling Price"]
        self.qty1 = num["Offtake (Qty)"]
        self.share1 = num["Est. Category Share"]
        self.share_sp1 = num["Est. Category Share (SP)"]
        self.osa = num["Wt. OSA %"].copy()
        self.listing = num["DS Listing %"].copy()
        self.ls_present = ~np.isnan(num["Wt. OSA % in LS"])
        self.has_price = ~np.isnan(self.mrp) & ~np.isnan(self.sp1) & (self.mrp > 0)
        self.d1 = np.where(self.has_price, 1.0 - self.sp1 / np.where(self.mrp > 0, self.mrp, 1), np.nan)
        self.disc_present = ~np.isnan(num["Wt. Discount %"])
        codes, uniques = pd.factorize(self.df["City"])
        self.city_codes, self.n_cities = codes, len(uniques)
        self.huft = self.df["Product ID"].isin(huft_ids).to_numpy()
        self.sold_rows = ~np.isnan(self.qty1)
        self.osa1 = self.osa.copy()
        self.listing1 = self.listing.copy()
        total = float(np.nansum(self.qty1))
        # Expected number of non-selling lines that can sell on an average day, so the small
        # chance of a sale on those lines adds up to the planned share of the day's units.
        # Only products that carry sales figures in the real file can sell. In the real files
        # that is HUFT's own products; other brands' rows have blank offtake columns.
        tracked = self.df["Product ID"].isin(set(self.df.loc[self.sold_rows, "Product ID"])).to_numpy()
        self.can_sell = self.has_price & tracked
        ns = self.can_sell & ~self.sold_rows
        up1, zero1, blank1 = self.osa1 > 0, self.osa1 == 0, np.isnan(self.osa1)
        avail = np.where(up1, 1 - C.P_STOCK_OUT, np.where(zero1, C.P_RESTOCK, 1.0))
        # A line that did not sell on day 1 sells at a rate that follows its product's real
        # sales per line, so the product mix (and so the ASP) stays like the real day.
        pid = self.df["Product ID"]
        rate = (pd.Series(np.nan_to_num(self.qty1)).groupby(pid.to_numpy()).transform("sum")
                / pid.map(pid.value_counts()).to_numpy()).to_numpy()
        weight = np.where(ns, rate, 0.0)
        k = (1.0 - C.SHRINK_SALE_ROWS) * total / max(float((weight * avail).sum()), 1e-9)
        self.eps = k * weight
        pos = self.share1[~np.isnan(self.share1) & (self.share1 > 0)]
        pos_sp = self.share_sp1[~np.isnan(self.share_sp1) & (self.share_sp1 > 0)]
        self.share_fill = float(np.median(pos)) if len(pos) else 0.5
        self.share_sp_fill = float(np.median(pos_sp)) if len(pos_sp) else 0.5

    def day(self, t, date):
        """Return (DataFrame for day t, HUFT units sold that day). t >= 2."""
        rng = rng_for(self.seed, self.name, t)
        n = self.n
        # availability
        # Availability moves around the real 1 Oct state, it does not wander away from it:
        # a stocked line has an occasional out of stock day, an out of stock line sometimes
        # comes back for a day.
        base = self.osa1
        valid = ~np.isnan(base)
        u = rng.random(n)
        jitter = rng.normal(0, C.OSA_JITTER, n)
        restock = rng.uniform(40, 100, n)
        up = valid & (base > 0)
        new = base.copy()
        new[up] = np.clip(base[up] + jitter[up], 1, 100)
        new[up & (u < C.P_STOCK_OUT)] = 0.0
        back = valid & (base == 0) & (u < C.P_RESTOCK)
        new[back] = restock[back]
        new = np.round(new, 2)
        self.osa = new
        lj = rng.normal(0, C.LISTING_JITTER, n)
        lst = np.where(np.isnan(self.listing1), np.nan, np.round(np.clip(self.listing1 + lj, 0, 100), 2))
        self.listing = lst
        ls = np.where(self.ls_present, np.where(new > 0, np.round(np.clip(new * 1.03, 0, 100), 2), 0.0), np.nan)
        # price
        city_noise = rng.normal(0, C.CITY_DISCOUNT_SIGMA, self.n_cities)[self.city_codes]
        d = self.d1 + city_noise + rng.normal(0, C.ROW_DISCOUNT_SIGMA, n) + promo_discount(self.platform, t, date)
        d = np.clip(d, 0.0, 0.7)
        sp = np.where(self.has_price, np.round(self.mrp * (1.0 - d), 2), np.nan)
        disc_pct = np.where(self.disc_present & self.has_price, np.round(d * 100.0, 2), np.nan)
        # sales
        factor = market_factor(self.platform, t, date) * float(np.exp(rng.normal(0, C.PLATFORM_DEMAND_SIGMA)))
        city_factor = np.exp(rng.normal(0, C.CITY_DEMAND_SIGMA, self.n_cities))[self.city_codes]
        if self.start is not None:
            city_factor = city_factor * season_multiplier(self.regions, self.categories, date, self.start)
        # Lines that sold on day 1 lose a few days to stock outs, so lift them by the same share.
        base = np.where(self.sold_rows, C.SHRINK_SALE_ROWS * np.nan_to_num(self.qty1) / (1 - C.P_STOCK_OUT), self.eps)
        eligible = self.can_sell & (np.isnan(new) | (new > 0))
        lam = np.where(eligible, base * factor * city_factor, 0.0)
        qty = rng.poisson(lam).astype(float)
        sale = qty > 0
        q = np.where(sale, qty, np.nan)
        mrp_sum = np.where(sale, np.round(qty * np.nan_to_num(self.mrp), 2), np.nan)
        sp_sum = np.where(sale, np.round(qty * np.nan_to_num(sp), 2), np.nan)
        share = np.where(sale, np.where(self.share1 > 0, self.share1, self.share_fill), 0.0)
        share_sp = np.where(sale, np.where(self.share_sp1 > 0, self.share_sp1, self.share_sp_fill), 0.0)
        out = self.df.copy()
        out["Date"] = date.strftime("%Y-%m-%d")
        for col, arr in [
            ("Offtake (MRP)", mrp_sum), ("Offtake (SP)", sp_sum), ("Offtake (Qty)", q),
            ("Est. Category Share", share), ("Est. Category Share (SP)", share_sp),
            ("Wt. OSA %", new), ("Avg. OSA %", new), ("DS Listing %", lst),
            ("Wt. OSA % in LS", ls), ("Avg. OSA % in LS", ls),
            ("Selling Price", sp), ("Wt. Discount %", disc_pct),
        ]:
            out[col] = arr
        return out, float(np.nansum(np.where(self.huft, q, np.nan)))
