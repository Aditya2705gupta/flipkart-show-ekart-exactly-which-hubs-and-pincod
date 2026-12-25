# Find the Ekart hubs where "customer not available" has no call behind it

An independent project on **Flipkart**, built with public information by Aditya Gupta, B.Tech, NSUT.
It is not affiliated with or endorsed by Flipkart.

**Live prototype:** https://flipkart-show-ekart-exactly-w-aditya2705guptagmailcoms-projects.vercel.app  |  **Report:** [report/report.pdf](report/report.pdf)

> Synthetic data, generated to match public facts. Findings are illustrative, not the company's real numbers.

## Problem

When a first delivery attempt fails, the reason ("customer not available", "pincode-address mismatch") is typed in
by the last mile, and nobody checks it against the call log or the hub scans. In the ~15 recent buyer reviews in my
research, failed delivery attempts were the joint top complaint (about 5 of 15): orders marked "Out for Delivery"
that never arrive, and fake "Delivery unsuccessful" updates
([App Store reviews mirrored on mwm.ai](https://mwm.ai/apps/flipkart-online-shopping-app/742044692)). Each fake
attempt pays for a trip again and often a support contact, while Walmart has asked Flipkart to reach EBITDA
breakeven by end-FY27 ([inc42](https://inc42.com/features/flipkarts-losing-its-edge-and-walmarts-patience/)).

## The customer

A buyer in a smaller town who stays home on the delivery day. Tier 2+ cities gave ~60% of Big Billion Days 2026
buyers ([tamtam.ai](https://www.tamtam.ai/c/flipkart-bangalore/account-plan)).

1. Morning: "Out for delivery". They stay in.
2. No call all day.
3. Evening: "Delivery unsuccessful: customer not available". They know it is false and the app gives no way to say so.
4. Rescheduled. They chat with support. The parcel comes days late.

> "My package sat 16 km away for over a week with false 'Pincode-Address mismatch' and fake 'Delivery Unsuccessful'
> updates—without a single call from a delivery agent." ([mwm.ai](https://mwm.ai/apps/flipkart-online-shopping-app/742044692))

> "Orders are repeatedly marked as 'Out for Delivery', but the delivery executives neither visit the delivery address
> nor contact the customer." ([mwm.ai](https://mwm.ai/apps/flipkart-online-shopping-app/742044692))

## Business question

Which hubs and pincodes report failed first delivery attempts that no call and no movement evidence supports?

**The rule (v1):** a failed first attempt is *unsupported* when, on that day and before the failure was reported,
there was no call to the customer **and** no hub-departure scan. One of the two missing is *weak evidence*.

## Findings

Synthetic sample: 9,000 first attempts, 12 hubs, 120 pincodes, 9 Nov to 20 Dec 2026.

![Unsupported failed first attempts by hub](report/hub_chart.png)

1. **Hub 03: 40.5% of failed first attempts unsupported, against 14.8% for the region** (51 of 126; 164 of 1,109).
   Hub 03 and Hub 08 hold 58.5% of all unsupported attempts.
2. **Ranking by failure rate blames the wrong hub.** Hub 11 has the 2nd-highest failure rate (21.7%) but ranks 10th
   on unsupported attempts (3.7%): its failures come with calls and scans. Against the synthetic answer key, the
   unsupported rate tracks the true fake rate by hub (Spearman 0.97); the raw failure rate does not (0.35).
3. **It is a few far pincodes.** Hub 03's three pincodes 11 km or more out hold 51.0% of its unsupported attempts.
   Region-wide the share rises from 10.5% within 5 km to 24.3% at 15 km and more.
4. **"Customer not available" is where it hides:** 64.6% of unsupported attempts. "Customer refused" has none.
5. **The customer pays in days.** After an unsupported attempt, delivery took 2.37 extra days on average and 46.3%
   contacted support; after a failure with a call and a scan, 1.55 days and 12.4%.
6. **Cost:** the 164 unsupported attempts were followed by 189 re-attempts and 76 support contacts in six weeks:
   ₹12,120 at my assumed ₹40 per re-attempt and ₹60 per contact.
7. **The strict rule rarely accuses a genuine failure.** Precision 99.4%, recall 62.9%, 1 genuine failure flagged
   (0.1%). The looser "either signal missing" rule: precision 80.1%, recall 96.1%, 62 genuine failures flagged (7.3%).

## Recommendations

1. **Add "unsupported first-attempt share" to the weekly last-mile MIS, by hub.** Owner: supply-chain analytics.
   Impact: the audit list goes to the hubs with the least evidence, not the most failures (Hub 08 replaces Hub 11
   here). Test: four weeks in shadow mode; ops audits the top two hubs and one random control hub each week; the
   audited hubs' share should fall and the control's should not.
2. **Audit far pincodes first.** Owner: regional last-mile operations. In Hub 03, three pincodes explain half the
   problem; a route or staffing fix there is cheaper than acting on the whole hub.
3. **Don't show an unverified reason to the customer.** Owner: tracking product team. With neither signal, show
   "attempt not confirmed, first on tomorrow's route" and ask "Were you home?". Test: A/B in one region; primary
   metric support contacts per failed attempt, guardrail re-attempt success rate.

## Product thinking

- **Why this first:** it is the loudest complaint in the reviews, it costs a paid trip each time, and it needs only
  data Ekart already captures (rider-app call logs and gate scans).
- **Success metric:** unsupported share of failed first attempts, by hub, week on week.
- **Guardrail:** genuine failures wrongly flagged. v1 flags hubs, never individual riders, and uses the strict rule
  (0.1% wrongly flagged here) so a genuine failure is not punished.
- **Smallest version worth shipping:** one region, two hard signals, a ranking every Monday.
- **Trade-off:** GPS traces and call content are messy, so v1 uses only two yes/no signals. That gives up a third of
  the fakes (riders who scan out, or place a 1–4 second call) to keep false accusations near zero.
- **What to test next:** the anomaly score as a v2 review queue (it found 9 fakes in its top 25, against a 10.2% base
  rate), and the customer's "I was home" tap as a third signal.

## SQL queries

All in [sql/queries.sql](sql/queries.sql), Postgres on Neon. Row counts from `python helpers.py`.

| Query | Purpose | Rows |
|---|---|---|
| `region_summary` | the evidence rule and the region's unsupported share | 1 |
| `hub_ranking` | unsupported share per hub, RANK by it and by failure rate, re-attempts and contacts | 12 |
| `pincode_drilldown` | pincodes within a hub, RANK within the hub, share of the hub's unsupported attempts | 120 |
| `hub_weekly_trend` | weekly share per hub, LAG change, running total | 72 |
| `reason_mix` | unsupported share by failure reason | 5 |
| `distance_band` | unsupported share by distance from the hub | 4 |
| `customer_impact` | extra days to delivery, 3+ day waits and support contacts, by evidence | 3 |
| `flagged_attempts` | every unsupported and weak attempt, for the drill-down | 311 |

## Walkthrough

1. Customer view (default): tap **Next update**. The attempt fails in the evening; the records on the left show no
   call and no departure scan.
2. Tap **I was home, no one called** in the phone, then **Next update** until it is delivered the next day.
3. Tap **Today's app** and step through again: the false reason reaches the customer, and delivery takes two more days.
4. Flip the switch to **Ekart team view**: hubs ranked by unsupported share, with the action for each.
5. Change the rule to "no call or no departure scan": more attempts are flagged and the ranking shifts. Change the
   costs: the ₹ figure recomputes. Pick a hub: its pincodes and weeks appear.
6. **Check the numbers** links each number to its SQL lines and CSV files.

## Tested with

`tests/test_evidence.py`, three cases that differ from the main data:

1. **Remote hub, genuine failures:** 4 of 10 attempts fail, each with a call and a departure scan. Result: 0 flagged.
2. **Call after the report, departure scan the day before:** neither counts. Result: flagged as unsupported.
3. **Ghost call (2 seconds), no departure scan:** Result: weak evidence under v1, flagged under the either rule.

`tests/test_project.py` also checks that the data reproduces, every query returns rows on Neon, the pandas rule and
the SQL give the same counts, and the guardrail holds (under 1% of genuine failures flagged).

## How I used AI and how I checked it

Claude wrote the generator, the SQL, the Python and the prototype from my plan. I checked that the pandas rule and
the SQL give identical counts (a test), re-ran every number in this README and the report from the code, and read
each query. One correction: the first draft of `flagged_attempts` sorted "weak" above "unsupported" (alphabetical,
descending); I changed it so unsupported attempts come first. The hub notes in `model/hub_notes.json` are a
template filled from the SQL, not LLM text: no model runs offline, and this way every number in a note is checkable.

## Decisions

- **Synthetic data.** Attempt, call and scan records are internal to Ekart; see `dataSource.why` in project.json.
- **One region, 12 hubs, 6 weeks.** Fresher scale, as the idea's "first version = one region".
- **Pincodes are fake six-digit codes starting with 99** (99 + hub + pincode number), so none can be mistaken for a
  real area. Hubs are "Hub 01" to "Hub 12".
- **No rider column.** The guardrail says flag hubs, not riders, so the data never names one.
- **The strict two-signal rule is v1**, the either rule is a switch in the prototype, and the anomaly score is a v2
  review queue, because the strict rule's false-flag rate is what makes it safe to share with hubs.
- **A call counts only if placed that day before the failure was reported**, of any length. Ghost calls pass v1 on
  purpose: the rule stays simple, and the anomaly score handles them later.
- **Answer key outside the database** (`model/truth.csv`): only synthetic data has one, so it scores the rule and is
  never shown as data.
- **AI-drafted hub notes became template notes:** the build has no LLM access; a template keeps every figure traceable.
- **Font: Roboto**, for Flipkart's app look. I could not open flipkart.com's CSS without web access, so this is a
  best guess.
- **Customer-facing change** (asking "Were you home?" instead of showing an unverified reason) is my proposal, not a
  Flipkart feature.

## Limitations

- Synthetic data: the fake rates, the distance effect and the ₹ costs are my assumptions; real numbers will differ.
- The rule's precision is high because I made genuine failures nearly always leave evidence. Real call logs and gate
  scans have gaps (dead phones, missed scans), which would raise false flags; hence a hub ranking for audit, not a penalty.
- A rider who scans out and places a ghost call passes v1; the anomaly score only partly catches this.
- There was no phone walk-through of the tracking screens; the journey and quotes come from reviews in RESEARCH.md.
- Tableau dashboard is specified (`tableau/dashboard_spec.md`) but not yet published.

## Reproduce

Needs a Postgres connection string in `.env` as `DATABASE_URL` (a free Neon database works).

```bash
pip install -r requirements.txt
python generate_dataset.py      # writes data/*.csv and model/truth.csv (fixed seed)
python helpers.py               # loads the CSVs into Postgres and runs every query in sql/queries.sql
python model/evidence.py        # rule vs answer key, anomaly score, chart, Tableau extracts
python -m pytest -q
```
