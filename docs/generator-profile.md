# Real data profile for the generator (stage 0)

Measured from the real files in `data/` on 9 Dec 2026. The generator copies these numbers. Nothing here is a business rule from the rulebook. It is what the files show.

## Sales (1 Oct 2026, HUFT products only, matched through the product master)

| Platform | HUFT SKUs | HUFT rows | Rows with sales | Units | Median units per sales row | Mean discount on sales rows | Mean OSA (all HUFT rows) | OSA = 0 share |
|---|---|---|---|---|---|---|---|---|
| Blinkit | 294 | 51,369 | 3,245 | 18,315 | 2 | 19.4 % | 55.5 % | 34.5 % |
| Zepto | 175 | 8,227 | 519 | 2,978 | 3 | 19.9 % | 27.4 % (31 % blank) | 33.1 % |
| Instamart | 126 | 8,939 | 158 | 1,293 | 2 | 7.5 % | 13.4 % | 71.7 % |

- The unit totals match the frozen check numbers (18,315, 2,978, 1,293). Total HUFT rows 68,535.
- Only about 6% of HUFT rows carry a sale (Blinkit 6.3%, Zepto 6.3%, Instamart 1.8%). The rest are availability only. Sales are sparse, so the generator must draw sales per line from a count model, not spread them evenly.
- Units are whole numbers. Selling price is never above MRP.
- HUFT units sit in a few categories. Blinkit: Dog Treats 7,256, Fresh Dog Food 5,110, Wet Cat Food 3,372. Zepto: Dog Treats 1,171, Fresh Dog Food 1,068. Instamart: Fresh Dog Food 774, Dog Treats 435.
- Product ID style: Blinkit integer text, Zepto UUID, Instamart 10 character code.

## Supply files

| Platform | File | Date window in the file | Rows | Notes |
|---|---|---|---|---|
| Blinkit | PO dump | orders 13 to 23 Oct | 11,382 lines, 50 POs, 50 facilities, 148 items | one snapshot. Date format `2026-10-14 00:00:00 +0000 UTC`. `units_ordered = total_grn_quantity + remaining_quantity` on every line |
| Blinkit | Fill rate scorecard (19 Oct, 26 Oct) | PO issue 18 Sep to 13 Oct | 6,042 lines | status Serviced / Expired / Pending. Serviced fill rate 98.1%. Overall 77.2% |
| Zepto | PO dump | 13 to 23 Oct | 982 lines, 106 POs | date format `13 Oct 2026 05:30 am` |
| Zepto | GRN dump | created 8 Oct onward | 687 lines | ISO dates with `T00:00:00Z` |
| Zepto | Inventory dump | snapshot, no date | 2,941 rows | Units median 6, mean 41, 0.5% zero |
| Instamart | PO dump | 9 Sep to 25 Oct | 1,051 lines, 170 POs | ISO datetime |
| Instamart | GRN dump | | 486 lines | |
| Instamart | Inventory dump | snapshot, no date | 1,538 rows | WarehouseQtyAvailable median 10, mean 42. DaysOnHand median 166 |

### Linking facts to keep

- GRN quantity is never above PO quantity (0 lines break this in Blinkit, Zepto and Instamart).
- Blinkit: `ordered = grn + remaining` always.
- Instamart: `ordered = received + balance` on only 78.5% of lines. The rest are EXPIRED lines, which show balance 0. So the generator sets balance 0 on expired lines.
- Lead time from PO date to GRN: Blinkit median 8 days (p90 14), Zepto median 10 (p90 20), Instamart median 12.5 (p90 21).
- Blinkit appointment date is about 9 days after order date (max 17). Expiry is 3 days after the appointment.
- Status mix, Zepto (units): PENDING_ACKNOWLEDGEMENT 59,162, PENDING_GRN 25,052, GRN_DONE 10,203, COMPLETED 7,723, CANCELLED 2,207. Instamart: CONFIRMED 25,549, COMPLETED 22,765, EXPIRED 3,761. Blinkit: Scheduled, Unscheduled, Fulfilled, Expired, Partially Scheduled (Scheduled 156,775 units is the largest).

## One thing to decide

PO volume is larger than sales in the real files.

| Platform | Units ordered per day in the PO dump | HUFT units sold per day (1 Oct) |
|---|---|---|
| Blinkit | about 43,000 (428,000 over 10 days of orders) | 18,315 |
| Zepto | about 10,000 (104,000 over 10 days) | 2,978 |
| Instamart | about 1,100 (52,000 over 47 days) | 1,293 |

These PO dumps include open, scheduled and expired POs, so they overstate what ends up received. Received units are much closer to sales. For Zepto, received is 16,000 over 10 days, about 1,600 a day, against 2,978 sold.

Proposed rule for the generator: size POs so that over a month the received units roughly track units sold, with the open and expired share kept at the real status mix. That keeps stock from growing without limit or running dry. Nikhil to confirm, or tell us to copy the real over-ordering instead.
