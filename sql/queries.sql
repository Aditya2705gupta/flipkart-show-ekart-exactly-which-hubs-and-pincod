-- Every query starts with "-- name: <query_name>". helpers.py runs them by name.
-- Postgres (Neon). helpers.py sets the search_path to this project's schema, so use bare table names.
-- The evidence rule (v1): a failed first attempt is "unsupported" when, on the attempt day and before the
-- failure was reported, there was (1) no call to the customer and (2) no hub-departure scan.
-- One of the two missing is "weak evidence". Each query repeats the same `ev` CTE so it runs on its own.

-- name: region_summary
WITH ev AS (
  SELECT a.attempt_id, a.shipment_id, a.failure_reason, a.attempt_date::date AS d, a.reported_at::timestamp AS reported_at,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a WHERE a.attempt_no = 1 AND a.status = 'failed'
), firsts AS (SELECT COUNT(*) AS first_attempts FROM attempts WHERE attempt_no = 1)
SELECT f.first_attempts,
       COUNT(*) AS failed_first,
       ROUND(100.0 * COUNT(*) / f.first_attempts, 1) AS failed_pct,
       COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported,
       COUNT(*) FILTER (WHERE has_call <> has_departure) AS weak,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) / COUNT(*), 1) AS unsupported_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call OR NOT has_departure) / COUNT(*), 1) AS either_pct,
       MIN(d) AS first_day, MAX(d) AS last_day
FROM ev CROSS JOIN firsts f
GROUP BY f.first_attempts;

-- name: hub_ranking
WITH ev AS (
  SELECT a.attempt_id, a.shipment_id, p.hub_id,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a JOIN pincodes p USING (pincode) WHERE a.attempt_no = 1 AND a.status = 'failed'
), trips AS (SELECT shipment_id, COUNT(*) AS re_attempts FROM attempts WHERE attempt_no > 1 GROUP BY shipment_id),
asks AS (SELECT shipment_id, COUNT(*) AS contacts FROM support_contacts GROUP BY shipment_id),
firsts AS (SELECT p.hub_id, COUNT(*) AS first_attempts FROM attempts a JOIN pincodes p USING (pincode)
           WHERE a.attempt_no = 1 GROUP BY p.hub_id),
per_hub AS (
  SELECT e.hub_id, COUNT(*) AS failed,
         COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported,
         COUNT(*) FILTER (WHERE NOT has_call OR NOT has_departure) AS either_missing,
         COALESCE(SUM(t.re_attempts) FILTER (WHERE NOT has_call AND NOT has_departure), 0) AS re_attempts_unsupported,
         COALESCE(SUM(k.contacts) FILTER (WHERE NOT has_call AND NOT has_departure), 0) AS contacts_unsupported,
         COALESCE(SUM(t.re_attempts) FILTER (WHERE NOT has_call OR NOT has_departure), 0) AS re_attempts_either,
         COALESCE(SUM(k.contacts) FILTER (WHERE NOT has_call OR NOT has_departure), 0) AS contacts_either
  FROM ev e LEFT JOIN trips t USING (shipment_id) LEFT JOIN asks k USING (shipment_id)
  GROUP BY e.hub_id
)
SELECT h.hub_id, h.hub_name, h.tier, f.first_attempts, p.failed,
       ROUND(100.0 * p.failed / f.first_attempts, 1) AS failed_pct,
       p.unsupported, ROUND(100.0 * p.unsupported / p.failed, 1) AS unsupported_pct,
       p.either_missing, ROUND(100.0 * p.either_missing / p.failed, 1) AS either_pct,
       RANK() OVER (ORDER BY 1.0 * p.unsupported / p.failed DESC) AS rank_unsupported,
       RANK() OVER (ORDER BY 1.0 * p.failed / f.first_attempts DESC) AS rank_failed,
       p.re_attempts_unsupported, p.contacts_unsupported, p.re_attempts_either, p.contacts_either
FROM hubs h JOIN firsts f USING (hub_id) JOIN per_hub p USING (hub_id)
ORDER BY rank_unsupported, h.hub_id;

-- name: pincode_drilldown
WITH ev AS (
  SELECT a.pincode,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a WHERE a.attempt_no = 1 AND a.status = 'failed'
), firsts AS (SELECT pincode, COUNT(*) AS first_attempts FROM attempts WHERE attempt_no = 1 GROUP BY pincode),
per_pin AS (
  SELECT pincode, COUNT(*) AS failed,
         COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported,
         COUNT(*) FILTER (WHERE NOT has_call OR NOT has_departure) AS either_missing
  FROM ev GROUP BY pincode
)
SELECT p.hub_id, p.pincode, p.tier, p.distance_km, f.first_attempts,
       COALESCE(x.failed, 0) AS failed, COALESCE(x.unsupported, 0) AS unsupported,
       COALESCE(x.either_missing, 0) AS either_missing,
       ROUND(100.0 * COALESCE(x.unsupported, 0) / NULLIF(x.failed, 0), 1) AS unsupported_pct,
       RANK() OVER (PARTITION BY p.hub_id ORDER BY COALESCE(x.unsupported, 0) DESC, p.distance_km DESC) AS rank_in_hub,
       ROUND(100.0 * COALESCE(x.unsupported, 0) / NULLIF(SUM(COALESCE(x.unsupported, 0)) OVER (PARTITION BY p.hub_id), 0), 1) AS share_of_hub_unsupported
FROM pincodes p JOIN firsts f USING (pincode) LEFT JOIN per_pin x USING (pincode)
ORDER BY p.hub_id, rank_in_hub;

-- name: hub_weekly_trend
WITH ev AS (
  SELECT p.hub_id, date_trunc('week', a.attempt_date::date)::date AS week,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a JOIN pincodes p USING (pincode) WHERE a.attempt_no = 1 AND a.status = 'failed'
), weekly AS (
  SELECT hub_id, week, COUNT(*) AS failed, COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported
  FROM ev GROUP BY hub_id, week
)
SELECT hub_id, week, failed, unsupported,
       ROUND(100.0 * unsupported / failed, 1) AS unsupported_pct,
       ROUND(100.0 * unsupported / failed, 1)
         - LAG(ROUND(100.0 * unsupported / failed, 1)) OVER (PARTITION BY hub_id ORDER BY week) AS change_pts,
       SUM(unsupported) OVER (PARTITION BY hub_id ORDER BY week) AS running_unsupported
FROM weekly
ORDER BY hub_id, week;

-- name: reason_mix
WITH ev AS (
  SELECT a.failure_reason,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a WHERE a.attempt_no = 1 AND a.status = 'failed'
)
SELECT failure_reason, COUNT(*) AS failed,
       COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) / COUNT(*), 1) AS unsupported_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call) / COUNT(*), 1) AS no_call_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure)
             / SUM(COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure)) OVER (), 1) AS share_of_unsupported
FROM ev
GROUP BY failure_reason
ORDER BY unsupported DESC;

-- name: distance_band
WITH ev AS (
  SELECT p.distance_km,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a JOIN pincodes p USING (pincode) WHERE a.attempt_no = 1 AND a.status = 'failed'
)
SELECT CASE WHEN distance_km < 5 THEN '0-5 km' WHEN distance_km < 10 THEN '5-10 km'
            WHEN distance_km < 15 THEN '10-15 km' ELSE '15 km and more' END AS band,
       MIN(distance_km) AS from_km,
       COUNT(*) AS failed,
       COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) AS unsupported,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT has_call AND NOT has_departure) / COUNT(*), 1) AS unsupported_pct
FROM ev
GROUP BY band
ORDER BY from_km;

-- name: customer_impact
WITH ev AS (
  SELECT a.shipment_id, a.attempt_date::date AS d,
         EXISTS (SELECT 1 FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
                 AND c.call_at::timestamp <= a.reported_at::timestamp) AS has_call,
         EXISTS (SELECT 1 FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
                 AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS has_departure
  FROM attempts a WHERE a.attempt_no = 1 AND a.status = 'failed'
), journey AS (   -- every attempt of the shipment, with the day it was finally delivered
  SELECT shipment_id, attempt_no,
         MAX(attempt_date::date) FILTER (WHERE status = 'delivered') OVER (PARTITION BY shipment_id) AS delivered_on
  FROM attempts
), per_ship AS (
  SELECT e.shipment_id,
         CASE WHEN NOT e.has_call AND NOT e.has_departure THEN 'unsupported'
              WHEN e.has_call AND e.has_departure THEN 'supported' ELSE 'weak' END AS evidence,
         MAX(j.delivered_on) - e.d AS extra_days,
         COUNT(*) FILTER (WHERE j.attempt_no > 1) AS re_attempts,
         (SELECT COUNT(*) FROM support_contacts k WHERE k.shipment_id = e.shipment_id) AS contacts
  FROM ev e JOIN journey j USING (shipment_id)
  GROUP BY e.shipment_id, e.d, e.has_call, e.has_departure
)
SELECT evidence, COUNT(*) AS shipments,
       ROUND(AVG(extra_days), 2) AS avg_extra_days,
       ROUND(100.0 * COUNT(*) FILTER (WHERE extra_days >= 3) / COUNT(*), 1) AS waited_3plus_pct,
       SUM(re_attempts) AS re_attempts,
       SUM(contacts) AS support_contacts,
       ROUND(100.0 * SUM(contacts) / COUNT(*), 1) AS contact_pct
FROM per_ship
GROUP BY evidence
ORDER BY CASE evidence WHEN 'unsupported' THEN 1 WHEN 'weak' THEN 2 ELSE 3 END;

-- name: flagged_attempts
WITH ev AS (
  SELECT a.attempt_id, a.shipment_id, a.pincode, p.hub_id, p.distance_km, a.attempt_date, a.failure_reason,
         a.reported_at,
         (SELECT MAX(c.duration_sec) FROM calls c WHERE c.shipment_id = a.shipment_id AND c.call_at::timestamp::date = a.attempt_date::date
          AND c.call_at::timestamp <= a.reported_at::timestamp) AS call_sec,
         (SELECT MAX(s.scan_at) FROM scans s WHERE s.shipment_id = a.shipment_id AND s.scan_type = 'hub_departure'
          AND s.scan_at::timestamp::date = a.attempt_date::date AND s.scan_at::timestamp <= a.reported_at::timestamp) AS departed_at
  FROM attempts a JOIN pincodes p USING (pincode) WHERE a.attempt_no = 1 AND a.status = 'failed'
)
SELECT attempt_id, shipment_id, hub_id, pincode, distance_km, attempt_date, failure_reason, reported_at,
       call_sec, departed_at,
       CASE WHEN call_sec IS NULL AND departed_at IS NULL THEN 'unsupported' ELSE 'weak' END AS evidence
FROM ev
WHERE call_sec IS NULL OR departed_at IS NULL
ORDER BY hub_id, evidence, distance_km DESC, attempt_date;
