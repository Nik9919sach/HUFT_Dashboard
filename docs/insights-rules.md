# Insight rules for Home and Trends

Written 23 Dec 2026 (fix 4 of the dashboard fixes plan). Code: `api/insights.py`. Tests: `tests/api/test_insights.py`.

Home's "What stands out" and the Trends headline cards now come from one set of rules on the server. Home asks `/home/insights`, Trends asks `/trends/insights` with its Compare switch and its day, week or month view. Every number in a card comes from the same sums as the cards, charts and tables on the page.

## What Nikhil picked (23 Dec)

- All 22 rules below.
- One day is compared with the same weekday a week before. A range is compared with the same number of days right before it. On Trends this differs from the dashed Compare line for one day, which uses the day before.
- Up to 4 cards.
- The 3 old Trends headlines without numbers are gone. Trends shows these rules instead.

## How the 4 cards are picked

Each card gets a score, the size of what it describes in rupees. Up to 2 "Watch" cards come first. Only 1 of those can be a standing check (rules 20 and 21), so the same platform warning does not take a place on every filter. Then come the cards about what you filtered on (a city, region, brand or category), then what changed, then the rest. Home always compares. Trends compares only when Compare is on. No card compares when the earlier period is before the first day of data.

## The rules

Changes over time

1. Net sales rose or fell, with the amount now and before. Within 2% it says net sales held steady.
2. The part that moved net sales most: cities buying, units per city, or price per unit.
3. Best and worst day, only for a range of 3 days or more.
4. Discount moved by half a point or more, and the platform that moved it most.
5. Weighted OSA moved by 2 points or more on a platform.

Platforms

6. The platform that leads net sales and its share.
7. Two platforms whose discounts differ by 5 points or more.
8. The fastest and slowest growing platform, when they are 3 points or more apart.
9. With one platform picked, its share of HUFT net sales on all platforms.

Locations

10. The top city and the share of the top 5, when more than one city is in view.
11. With a city or region picked, its share of HUFT net sales, its rank (city only), and its growth against all cities.
12. OSA in the picked place, or in one of the top 10 cities, 10 points or more below all cities.
13. The biggest region and its share.

Brands and categories

14. With a whole brand picked, its share of HUFT net sales and its growth against the other HUFT brands.
15. The brand's discount 2 points or more above or below the other HUFT brands.
16. With a whole category picked, HUFT's share of it, and HUFT's growth against the category.
17. The variant that brought 30% or more of the change in net sales.

Problems

18. The biggest drop of any city, and of any variant: 10% or more, and at least 2% of the earlier net sales.
19. A city where OSA fell 5 points or more along with that sales drop. When it is the same city as rule 18, only this card shows.
20. A platform whose closed POs filled under 85%. Supply follows dates, platforms and cities, not products, as the supply cards do.
21. The checks kept from before: OSA under 80%, listing under 50%, a category share over 25% that may mean the category size is under-counted.

Trends only

22. In the weekly or monthly view, net sales rose or fell 3 periods or more in a row, and the latest full period being the best so far.

## Speed

The variant rules read one table of net sales per day, platform and variant, kept in memory after each data load. On the made-up 3 months, 10 of the 11 timed clicks stay under 150 ms for their slowest call. The one brand click was already over budget before this change (0.31 s). With the earlier period it now takes about 0.6 s the first time, and the same click again is instant.
