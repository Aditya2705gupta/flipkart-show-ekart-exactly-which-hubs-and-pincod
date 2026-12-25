# Plan: which Ekart hubs and pincodes report failed first attempts that no evidence supports

Track: data (DA lens). Synthetic data, labelled as such everywhere.

## Who uses it at the company

A regional last-mile operations manager at Ekart, with the supply-chain analytics team that builds the weekly
MIS. Every Monday they look at one screen and choose which two or three hubs to audit that week.

## The one question

**Which hubs and pincodes report failed first delivery attempts that no call and no movement evidence supports?**

Today the failure reason ("customer not available", "pincode-address mismatch") is typed in by the last mile
and nobody checks it against the call log or the hub scans (RESEARCH.md, review theme 1 and 5).

## Data model (synthetic, one region, 12 hubs, 6 weeks: 9 Nov to 20 Dec 2026)

| Table | One row per | Key columns |
|---|---|---|
| `hubs` | hub | hub_id, hub_name, tier, fetched_at (the date the sample was generated) |
| `pincodes` | pincode | pincode, hub_id, tier, distance_km from the hub |
| `attempts` | delivery attempt | attempt_id, shipment_id, pincode, attempt_no, attempt_date, status, failure_reason, reported_at |
| `calls` | call from the rider app to the customer | shipment_id, call_at, duration_sec |
| `scans` | hub scan | shipment_id, scan_type (hub_inbound, hub_departure), scan_at |
| `support_contacts` | customer contact about a failed delivery | shipment_id, contact_at |

`model/truth.csv` is the answer key only synthetic data can have (which failures were faked). It is used only
to score the rule, never loaded into the database or shown as data.

Shaped to public facts (RESEARCH.md): ~60% of Big Billion Days buyers come from Tier 2+ cities, so ~60% of
shipments go to Tier 2+ pincodes; the "16 km away for a week" review, so fakes rise with distance from the hub.
Failure rates, fake rates and costs are my assumptions and are labelled so.

## The analysis

**The evidence rule (v1, two hard signals, as the idea says):** a failed first attempt is *unsupported* when
1. no call to the customer was placed on that day before the failure was reported, and
2. the shipment has no hub-departure scan on that day before the failure was reported.

One signal missing = *weak evidence*; shown, but not in the headline.

**SQL (sql/queries.sql, 9 queries):** region summary; hub ranking (RANK by unsupported rate vs RANK by raw
failure rate); pincode drill-down (RANK within hub); weekly trend per hub (LAG); reason mix; distance band;
extra days to delivery (window functions over attempts); cost drivers (re-attempts and support contacts);
the flagged-attempt list for the drill-down.

**Python (model/evidence.py):** the same rule in pandas (a test checks it matches the SQL), a simple anomaly
score (IsolationForest on attempt patterns: call length, minutes from departure to report, report hour,
distance) as a v2 review queue for attempts the rule lets through, scored against the answer key
(precision and recall of the rule vs rule + anomaly score). Writes `model/metrics.json`, the Tableau
extracts, the README chart and a short note per hub (a template filled from the numbers; no LLM runs offline).

## The prototype screen

- Stage: headline, the one number, Today/Fix flowchart.
- Customer view: Flipkart order tracking in a phone. Today: "Delivery unsuccessful, customer not available",
  no call, rescheduled. With the check: the attempt is caught as unsupported, the false reason is not shown,
  the re-attempt goes first on tomorrow's route, and one tap ("I was home, no one called") adds the customer's
  word as a third signal.
- Ekart team view: hub ranking with a bar per hub, click a hub for its pincodes, a rule switch (both signals
  missing vs either), cost inputs that recompute the ₹ cost, a weekly trend, and "Check the numbers".

## Three test scenarios that differ from the main data (tests/test_evidence.py)

1. **Remote hub, genuine failures:** every failure has a call and a departure scan, failure rate 40%.
   Expect 0 unsupported attempts (the guardrail: high failure is not proof of faking).
2. **Call placed after the report, or a scan on another day:** neither counts. Expect the attempt flagged.
3. **Ghost call (2 seconds) and no departure scan:** the two-signal rule calls it weak evidence, not
   unsupported; the either-signal rule flags it. Expect exactly that split.

## Headline number

% of failed first attempts with no call and no departure scan, at the worst hub vs the whole region
(filled from `region_summary` and `hub_ranking` after running the code).
