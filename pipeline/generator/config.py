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
    #            median lead, sigma of lead, share of POs that fail, window kept in the PO dump (days)
    "Blinkit":   dict(lead=8.0,  sigma=0.44, p_fail=0.12, po_window=14, grn_window=30),
    "Zepto":     dict(lead=10.0, sigma=0.54, p_fail=0.07, po_window=14, grn_window=30),
    "Instamart": dict(lead=12.5, sigma=0.40, p_fail=0.08, po_window=45, grn_window=45),
}
P_FULL_FILL = 0.55               # share of good PO lines delivered in full
PARTIAL_FILL_RANGE = (0.60, 1.00)
ZEPTO_PO_VALID_DAYS = 27
BLINKIT_EXPIRY_AFTER_APPT_DAYS = 3
