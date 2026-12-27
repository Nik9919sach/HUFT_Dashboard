# RCA module plan for the mentor meeting

Old draft from 22 Dec 2026, kept for reference. The current plan is `docs/superpowers/specs/2026-12-23-rca-module-plan.md`.

## Why we are building this

In the 19 Dec call with Kshitij we agreed to try a basic sales RCA module. The idea is simple. When sales move in a way we did not expect, the dashboard should tell the team why, in plain words, without someone opening Excel and digging for an hour.

Kshitij does not need dashboard changes right now. The forecast is his main priority. So this module should stay small, and it should be ready to plug into the forecast when the forecast is final.

## What the module does

1. Something looks off. This can happen two ways. The dashboard spots it by itself after the daily run, or a team member presses "Investigate this" on any card or chart.
2. The dashboard creates a case. A case is one saved investigation. It records what was checked, who started it, the dates, the filters and the status.
3. The RCA logic runs. It breaks the change into parts and ranks them.
4. The case appears on a Notifications page. A small badge shows how many cases are open.
5. The team opens the case and sees the steps and the result.
6. The dashboard builds an Excel file for the case.
7. A person checks the email preview and presses Send. The Excel goes to the team and to HUFT.

## How the RCA logic works

It is a fixed calculation, not a guess.

1. Scope. Which metric, which dates, which platforms and cities.
2. Baseline. What we expected for that period.
3. Gap. Actual minus expected.
4. Break down. We use the tree already on the Trends page. Net sales is orders times AOV. AOV is ASP times APQ. Then we split the gap by platform, city, product, discount and availability.
5. Rank. Each part gets its share of the gap. The shares add up to the total. Whatever we cannot explain is shown as "unexplained".
6. Write up. Each finding becomes one plain sentence with the numbers behind it.

The report says what moved. It does not claim to know why a competitor or a promo did something. Those items are marked "needs your input", and the team can type the real cause into the case.

## How we decide something is off

This is the main question for the mentor. My proposal for version 1 is simple.

Expected value is the median of the same day of the week over the last 4 weeks. A metric is flagged when it is far outside its usual spread (about 3 times) and the gap is big enough to matter (for example at least 3% of net sales).

We check total and platform level first, then go into cities only after a flag. If we watched all 270 cities on their own, we would get false alarms every day.

When the forecast is final, the expected value switches to the forecast. The rest of the logic stays the same.

Known events like Diwali or a big promo go into a small event calendar in Settings, so they do not raise alarms.

## How we test it

We only have 1 real day of sales. The rest is generated data, so we cannot prove the thresholds on real behaviour yet.

So we plant known shocks in the generated data. For example, Blinkit Hyderabad drops 20% for 3 days. Then we count how many planted shocks the check catches and how many false alerts it raises each week.

Targets I would suggest are to catch at least 9 out of 10 shocks of 10% or more, with at most 1 false alert a week. We run the same test again on the real history when Kshitij sends the dumps.

## What the Excel has

- Summary with the headline, the size of the gap and the top three reasons.
- Change bridge from expected to actual.
- Breakdown by platform, city, product, discount and availability.
- The supporting data behind every number.
- A sheet that explains how it was worked out, so anyone can repeat it.

## What the dashboard shows

- A Notifications page with the list of cases and their status.
- A case page that shows the steps one after another, each with its own numbers.
- A button to download the Excel.
- A box where the team adds the real cause and marks the case as useful or wrong.

## Build order until 30 Dec

1. The RCA calculation on top of the Trends numbers, with tests first.
2. The "Investigate this" button and the case page with the steps.
3. The Excel download.
4. The Notifications page and the badge.
5. Email preview and Send, using a free Gmail app password.
6. Automatic detection after the daily run, tested with the planted shocks.

We have 8 days. The next client call is 26 Dec. My aim is to show steps 1 to 3 working by then. Steps 4 to 6 come after, and step 6 is the one I would drop first if time runs out.

## Not in version 1

- Reasons that need outside data, like competitor prices.
- Automatic emails with no person checking.
- A fancy model for trend and seasonality. We need more real history first.
- Watching every city on its own.

## What I need to ask the mentor

1. Is a same day last 4 weeks baseline fine for version 1, or does he expect it to compare against the forecast from day one?
2. Should the cut off be a percentage, like 10% off, or a statistical one, like 3 times the usual spread? I suggest using both together.
3. What is a gap that matters to HUFT? I suggested 3% of net sales. Does he agree, or should Kshitij set it?
4. How should we handle Diwali, sales days and promos? I suggest an event calendar in Settings.
5. Which metrics and which levels should be watched automatically? I suggest net sales, orders and discount at total and platform level.
6. Is it fine to report "what moved" and leave "why" to the team, or does he want us to try to name causes?
7. Is a person pressing Send on the email the right call, or does he want automatic mails after some trial period?
8. With only 1 real day of data, is testing with planted shocks enough for the final review, or does he want something more?
9. If we run short on time, does he agree with dropping automatic detection and keeping the manual button?
10. Who at HUFT should get these emails, and does he want to ask Kshitij or should we?
