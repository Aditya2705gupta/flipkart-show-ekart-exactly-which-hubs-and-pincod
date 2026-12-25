# Tableau dashboard spec: unsupported failed first attempts by hub and pincode

Aditya publishes this on Tableau Public from the extracts in this folder. `model/evidence.py` writes them from the
SQL on Neon, so they match the prototype. Synthetic data: put "Synthetic data" in the dashboard title.

## Data source

| Extract | Query in `sql/queries.sql` | Grain |
|---|---|---|
| `hub_ranking.csv` | `hub_ranking` | one row per hub |
| `pincode_drilldown.csv` | `pincode_drilldown` | one row per pincode |
| `hub_weekly_trend.csv` | `hub_weekly_trend` | one row per hub and week |
| `flagged_attempts.csv` | `flagged_attempts` | one row per unsupported or weak attempt |

Relationships: `hub_ranking.hub_id` = `pincode_drilldown.hub_id` = `hub_weekly_trend.hub_id` = `flagged_attempts.hub_id`.

## KPIs (top row)

- Unsupported share, region: `SUM([unsupported]) / SUM([failed])` on `hub_ranking` (14.8%).
- Hubs to audit: count of hubs with unsupported_pct at least twice the region share (2).
- Cost of re-attempts and contacts: `SUM([re_attempts_unsupported]) * [Cost per re-attempt] + SUM([contacts_unsupported]) * [Cost per contact]`,
  with two parameters, default ₹40 and ₹60 (my assumptions).

## Sheets

1. **Hub ranking:** horizontal bar. Rows `hub_name` sorted by `unsupported_pct` descending, columns `unsupported_pct`,
   colour: blue if unsupported_pct ≥ 2 × region, grey otherwise. Label: `unsupported_pct` and `failed_pct`.
   Tooltip: failed, unsupported, rank_failed.
2. **Failure rate vs evidence:** scatter. Columns `failed_pct`, rows `unsupported_pct`, one mark per hub, label
   `hub_name`. Shows Hub 11 (high failure, low unsupported).
3. **Pincode drill-down:** table. Rows `pincode`, columns `distance_km`, `failed`, `unsupported`,
   `share_of_hub_unsupported`. Filtered by the hub picked in sheet 1.
4. **Week by week:** column chart. Columns `week`, rows `unsupported_pct`. Filtered by the hub picked in sheet 1.
5. **Flagged attempts:** table of `flagged_attempts`, filtered by hub and by `evidence` (unsupported, weak).

## Layout

Title and the synthetic-data note across the top, then the three KPIs. Left two thirds: sheet 1. Right third:
sheet 2. Below: sheets 3 and 4 side by side, then sheet 5. One blue (#2263d6) for "audit" hubs; everything else grey.

## Click steps

1. Connect to Text file, add the four CSVs, and relate them on `hub_id`.
2. Create the parameters `Cost per re-attempt` (integer, 40) and `Cost per contact` (integer, 60) and the cost field above.
3. Build sheets 1–5 as listed.
4. New dashboard, 1200 × 900, place the sheets as in Layout.
5. Dashboard → Actions → Add Action → Filter: source sheet 1, targets sheets 3, 4 and 5, run on select, field `hub_id`.
6. Show the parameter controls next to the KPIs. Publish to Tableau Public.

## Published link

Not published yet. Until then the README shows `report/hub_chart.png`.
