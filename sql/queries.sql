-- EbolaGuard analysis queries. Run all of them with:  python sql/run_queries.py
-- Each query starts with a "-- name:" line so the runner (and the API) can find it.

-- name: latest_national
-- Most recent national totals and case fatality ratio (CFR)
SELECT report_date,
       cum_confirmed,
       cum_deaths,
       ROUND(100.0 * cum_deaths / cum_confirmed, 1) AS cfr_pct
FROM national_daily
WHERE cum_confirmed IS NOT NULL
ORDER BY report_date DESC
LIMIT 1;

-- name: top_zones
-- Ten worst-hit health zones on the latest date each zone reported
WITH latest AS (
    SELECT zone_id, MAX(report_date) AS d
    FROM zone_daily
    WHERE cum_confirmed IS NOT NULL
    GROUP BY zone_id
)
SELECT z.name AS zone, z.province, zd.cum_confirmed, zd.cum_deaths,
       ROUND(100.0 * zd.cum_deaths / NULLIF(zd.cum_confirmed, 0), 1) AS cfr_pct
FROM latest l
JOIN zone_daily zd ON zd.zone_id = l.zone_id AND zd.report_date = l.d
JOIN health_zones z ON z.zone_id = zd.zone_id
ORDER BY zd.cum_confirmed DESC
LIMIT 10;

-- name: by_province
-- Totals per province (latest value per zone, summed)
WITH latest AS (
    SELECT zone_id, MAX(report_date) AS d
    FROM zone_daily WHERE cum_confirmed IS NOT NULL GROUP BY zone_id
)
SELECT COALESCE(z.province, 'Unknown') AS province,
       COUNT(*)              AS zones_affected,
       SUM(zd.cum_confirmed) AS confirmed,
       SUM(zd.cum_deaths)    AS deaths
FROM latest l
JOIN zone_daily zd ON zd.zone_id = l.zone_id AND zd.report_date = l.d
JOIN health_zones z ON z.zone_id = zd.zone_id
WHERE zd.cum_confirmed > 0
GROUP BY 1
ORDER BY confirmed DESC;

-- name: weekly_new_cases
-- New confirmed cases per ISO week, from the national cumulative series (LAG window function)
WITH weekly AS (
    SELECT strftime('%Y-W%W', report_date) AS week,
           MAX(cum_confirmed)              AS cum_confirmed
    FROM national_daily
    WHERE cum_confirmed IS NOT NULL
    GROUP BY 1
)
SELECT week,
       cum_confirmed,
       cum_confirmed - LAG(cum_confirmed, 1, 0) OVER (ORDER BY week) AS new_cases
FROM weekly
ORDER BY week;

-- name: fastest_growing_zones
-- Zones with the most new cases in the last 14 days of data
WITH bounds AS (
    SELECT MAX(report_date) AS last_day, date(MAX(report_date), '-14 days') AS start_day
    FROM zone_daily
),
recent AS (
    SELECT zd.zone_id,
           MAX(zd.cum_confirmed) - MIN(zd.cum_confirmed) AS new_14d
    FROM zone_daily zd, bounds b
    WHERE zd.report_date BETWEEN b.start_day AND b.last_day
      AND zd.cum_confirmed IS NOT NULL
    GROUP BY zd.zone_id
)
SELECT z.name AS zone, z.province, r.new_14d
FROM recent r JOIN health_zones z USING (zone_id)
WHERE r.new_14d > 0
ORDER BY r.new_14d DESC
LIMIT 10;

-- name: device_fever_summary
-- Wearable side: per device, how many readings and how many were fevers
SELECT d.device_id, d.label,
       COUNT(r.reading_id)                 AS readings,
       COALESCE(SUM(r.is_fever), 0)        AS fever_readings,
       ROUND(MAX(r.adjusted_temp_c), 1)    AS max_temp_c,
       MAX(r.recorded_at)                  AS last_seen
FROM devices d
LEFT JOIN readings r USING (device_id)
GROUP BY d.device_id
ORDER BY fever_readings DESC;
