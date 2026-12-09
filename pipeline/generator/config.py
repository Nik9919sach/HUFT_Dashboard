"""All the dials of the data generator in one place.

Numbers come from docs/generator-profile.md (measured on the real 1 Oct files).
Change a dial here, not in the code. The seed lives in the generate() call.
"""

# Sales
# Thursday is 1 Oct 2026, the real day, so its factor is 1.0. Monday = index 0.
WEEKDAY_FACTOR = [0.96, 0.97, 0.98, 1.00, 1.03, 1.10, 1.12]
TREND_PER_DAY = {"Blinkit": 0.004, "Zepto": 0.006, "Instamart": 0.003}
PROMO_DAYS = {5, 6}              # day numbers (1 = first day) with a promo
PROMO_UNITS_LIFT = 0.12          # 12% more units on promo days
PROMO_EXTRA_DISCOUNT = 0.04      # 4 points more discount on promo days
CITY_DEMAND_SIGMA = 0.10         # day to day wobble per city
PLATFORM_DEMAND_SIGMA = 0.03     # day to day wobble per platform
CITY_DISCOUNT_SIGMA = 0.012      # day to day wobble of discount per city
ROW_DISCOUNT_SIGMA = 0.004
SHRINK_SALE_ROWS = 0.85          # rows that sold on day 1 sell 85% of that on a normal day
P_STOCK_OUT = 0.04               # chance a stocked line goes to zero availability on a day
P_RESTOCK = 0.10                 # chance an out of stock line comes back
OSA_JITTER = 3.0                 # points
LISTING_JITTER = 1.5

# Supply
WARM_UP_DAYS = 30                # PO history built before day 1 so GRN can land on day 1
MAX_LEAD_DAYS = 28
PLATFORMS_SUPPLY = {
    # lead: median days PO to GRN, sigma: spread of lead, p_fail: share of lines that get nothing,
    # p_full: share of the other lines delivered in full (the rest arrive short),
    # po_window / grn_window: days kept in the PO dump and the GRN dump.
    # Blinkit lines are all or nothing in the real file: 79% full, 20% zero, 0.5% short.
    "Blinkit":   dict(lead=8.0,  sigma=0.44, p_fail=0.20, p_full=0.993, po_window=14, grn_window=30),
    "Zepto":     dict(lead=10.0, sigma=0.54, p_fail=0.07, p_full=0.55,  po_window=14, grn_window=30),
    "Instamart": dict(lead=12.5, sigma=0.40, p_fail=0.08, p_full=0.55,  po_window=45, grn_window=45),
}
PARTIAL_FILL_RANGE = (0.60, 1.00)

# Blinkit weekly scorecard: written on Mondays, POs issued 31 to 6 days before.
SCORECARD_WEEKDAY = 0
SCORECARD_FROM_DAYS, SCORECARD_TO_DAYS = 31, 6

# HUFT B2B indent file: a 14 day snapshot of every platform PO line, written daily.
INDENT_WINDOW_DAYS = 14
P_SEND_EXTRA = 0.10              # share of lines where HUFT sends more than the platform accepts
P_EXCEPTION = 0.05               # share of failed lines that are an exception, not out of stock
P_SISTER_STOCK_REMARK = 0.30     # share of out of stock lines with "qty available at sister location"

# Regional seasons (Kshitij, 6 Dec 2026). Demand for these categories in these regions is
# multiplied by the factor on each date, against the factor on the first day, so day 1 stays
# real. Factors between the dated points are straight lines.
SEASONS = [
    dict(name="Monsoon grooming, west", regions={"West"},
         categories={"Dog Shampoos", "Cat Shampoos", "Pet Tick & Flea Spray", "Pet Grooming"},
         points={"2026-07-15": 1.40, "2026-09-15": 1.30, "2026-10-31": 1.00}),
    dict(name="Winter warmers, north", regions={"North"},
         categories={"Dog Broth", "Pet Apparel", "Pet Beds"},
         points={"2026-10-01": 1.00, "2026-12-15": 1.60, "2027-01-31": 1.60}),
]
ZEPTO_PO_VALID_DAYS = 27
BLINKIT_EXPIRY_AFTER_APPT_DAYS = 3
