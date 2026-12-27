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
# Blinkit stock file (made up, 27 Dec 2026): Blinkit sends none yet. Each warehouse and item starts
# with about this many days of Blinkit's HUFT sales, shared out by the item's usual PO size.
BLINKIT_START_COVER_DAYS = 10

# ------------------------------------------------------------------ after 29 Dec 2026
# Test data from 30 Dec 2026 on (Nikhil, 26 Dec 2026: 30 Dec to 31 May 2027 with the full event
# list). Everything below only changes dates from EXTENSION_START on, so the 90 days already in
# Drive (1 Oct to 29 Dec) come out exactly as before.
EXTENSION_START = "2026-12-30"
# From EXTENSION_START the daily compounding of TREND_PER_DAY stops (over a year it would make
# Zepto about 9 times bigger). Demand then grows at this rate a year, from the level of 29 Dec.
YEARLY_GROWTH = {"Blinkit": 0.25, "Zepto": 0.35, "Instamart": 0.20}

# Sale days. units_lift and extra_discount are on top of the normal day. platforms None = all.
SALE_WINDOWS = [
    dict(name="New Year sale", start="2026-12-31", end="2027-01-01", platforms=None,
         units_lift=0.20, extra_discount=0.05),
    dict(name="Republic Day sale", start="2027-01-23", end="2027-01-26", platforms=None,
         units_lift=0.30, extra_discount=0.07),
    dict(name="Zepto discount war", start="2027-02-08", end="2027-02-14", platforms={"Zepto"},
         units_lift=0.18, extra_discount=0.08),
    dict(name="Holi sale", start="2027-03-20", end="2027-03-22", platforms=None,
         units_lift=0.25, extra_discount=0.06),
    dict(name="Summer sale", start="2027-05-14", end="2027-05-16", platforms=None,
         units_lift=0.25, extra_discount=0.06),
]

# Seasons after 29 Dec. Each point list starts flat at 1.0 up to a date after 29 Dec, so the
# days before do not move. The winter season above also gets two closing points (added there).
SEASONS += [
    dict(name="Summer grooming and tick season, north and west", regions={"North", "West"},
         categories={"Dog Shampoos", "Cat Shampoos", "Pet Grooming", "Pet Tick & Flea Spray",
                     "Pet Health & Hygiene"},
         points={"2026-10-01": 1.00, "2027-03-15": 1.00, "2027-04-30": 1.50, "2027-06-15": 1.50}),
    dict(name="Summer heat, fresh food dips in the north", regions={"North"},
         categories={"Fresh Dog Food"},
         points={"2026-10-01": 1.00, "2027-04-10": 1.00, "2027-05-15": 0.88, "2027-06-30": 0.88}),
    dict(name="Monsoon starts, west", regions={"West"},
         categories={"Dog Shampoos", "Cat Shampoos", "Pet Tick & Flea Spray", "Pet Grooming", "Dog Raincoat"},
         points={"2026-10-01": 1.00, "2027-05-15": 1.00, "2027-06-15": 1.25}),
]
SEASONS[1]["points"].update({"2027-02-28": 1.10, "2027-03-31": 1.00})   # winter warmers taper off

# Supply events (PO lines raised or landing in these windows).
LONG_LEAD = dict(name="Long lead times", start="2027-03-01", end="2027-03-31", factor=1.7)
MANY_EXPIRED = dict(name="Many expired POs", start="2027-04-12", end="2027-04-18",
                    platforms={"Blinkit", "Instamart"}, p_fail=0.50)
WAREHOUSE_SHORT = dict(name="One Blinkit warehouse short", start="2027-02-09", end="2027-02-11")
