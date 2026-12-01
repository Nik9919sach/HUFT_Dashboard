"""Page 1 metric formulas.

Source: HUFT Page 1 Dashboard Inputs doc (rulebook) and HUFT_SKUJurney_Dashboard_Final.xlsx.
Every ratio is worked out from totals after filtering, never by averaging ratios.
Percentages are returned as 0 to 100. A ratio with nothing to divide by returns None.
"""


def _ratio(top, bottom, scale=1.0):
    if not bottom:
        return None
    return scale * float(top) / float(bottom)


def discount_pct(net_sales, gmv):
    """1 minus net sales over GMV at MRP, as a percentage."""
    if not gmv:
        return None
    return 100.0 * (1.0 - float(net_sales) / float(gmv))


def asp(net_sales, units):
    """Average selling price: net sales per unit."""
    return _ratio(net_sales, units)


def atq(units, cities):
    """Average transaction quantity (estimate): units per selling city."""
    return _ratio(units, cities)


def aov(net_sales, cities):
    """AOV (estimate): net sales per selling city."""
    return _ratio(net_sales, cities)


def share_pct(part, total):
    """Part over total, as a percentage."""
    return _ratio(part, total, 100.0)


def contribution_pct(net_sales, category_size):
    """HUFT net sales over Gobble Cube category size (SP), as a percentage."""
    return _ratio(net_sales, category_size, 100.0)


def row_units_without_discount(df):
    """Per row: units times (1 minus that row's weighted discount).

    Where Gobble Cube leaves the weighted discount blank, the row's own discount
    (1 minus SP over MRP) is used instead. A row with neither counts at full price.
    """
    weighted = df["wt_discount_pct"].astype(float) / 100.0
    gmv = df["gmv"].where(df["gmv"] != 0)
    own = 1.0 - df["net_sales"] / gmv
    discount = weighted.fillna(own).fillna(0.0)
    return df["units"] * (1.0 - discount)


def units_without_discount(df):
    """Estimate: sum of row_units_without_discount."""
    return float(row_units_without_discount(df).sum())


def units_without_discount_pct(units_without_discount, units):
    """Estimate: units sold without discount as a share of units sold."""
    return _ratio(units_without_discount, units, 100.0)


def out_of_stock_pct(weighted_osa_pct):
    """Out-of-stock rate: 100% minus weighted OSA (one day of data, so a share of
    shelf time, not a count of days)."""
    if weighted_osa_pct is None:
        return None
    return 100.0 - float(weighted_osa_pct)


def cities_where_sold(df):
    """Unique cities with at least 1 unit sold. A city on two platforms counts once."""
    return int(df.loc[df["units"] > 0, "city"].nunique())


def weighted_osa(df):
    """Gobble Cube weighted OSA, weighted by units sold."""
    selling = df[(df["units"] > 0) & df["wt_osa_pct"].notna()]
    weight = selling["units"].sum()
    if not weight:
        return None
    return float((selling["wt_osa_pct"] * selling["units"]).sum() / weight)


def dark_store_listing(df):
    """Plain average of Gobble Cube DS listing over every row with a value,
    including cities where nothing sold (as in the Excel)."""
    values = df["ds_listing_pct"].dropna()
    if values.empty:
        return None
    return float(values.mean())


def apply_filters(df, platforms=None, cities=None, date_from=None, date_to=None):
    """Apply the page filters. None means no filter (all)."""
    mask = None

    def add(condition):
        nonlocal mask
        mask = condition if mask is None else (mask & condition)

    if platforms is not None:
        add(df["platform"].isin(list(platforms)))
    if cities is not None:
        add(df["city"].isin(list(cities)))
    if date_from is not None:
        add(df["date"] >= str(date_from))
    if date_to is not None:
        add(df["date"] <= str(date_to))
    return df if mask is None else df[mask]


def top_line(df, platforms=None, cities=None, date_from=None, date_to=None):
    """All top line numbers for the filtered rows."""
    rows = apply_filters(df, platforms, cities, date_from, date_to)
    gmv = float(rows["gmv"].sum())
    net = float(rows["net_sales"].sum())
    units = float(rows["units"].sum())
    cities_sold = cities_where_sold(rows)
    uwd = units_without_discount(rows)
    return {
        "gmv_mrp": gmv,
        "net_sales": net,
        "discount_pct": discount_pct(net, gmv),
        "units_sold": units,
        "units_without_discount": uwd,
        "units_without_discount_pct": units_without_discount_pct(uwd, units),
        "asp": asp(net, units),
        "cities_where_sold": cities_sold,
        "atq": atq(units, cities_sold),
        "aov": aov(net, cities_sold),
    }
