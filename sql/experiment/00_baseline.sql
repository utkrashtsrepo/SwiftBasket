-- Phase 6. Baselines for the power analysis.
-- Data: HISTORICAL-SYNTHETIC. Two recent 14-day windows, to check the baseline is stable.
-- Primary metric definition (see docs/07):
--   denominator = eligible users with at least one product view in the window
--   numerator   = those users with a successful (delivered) order placed within 24 hours after one of
--                 their product views in the window

-- @name: baseline_primary_metric
WITH windows AS (
    SELECT * FROM (VALUES
        ('2026-07-04', TIMESTAMPTZ '2026-07-04 00:00:00+00', TIMESTAMPTZ '2026-07-18 00:00:00+00'),
        ('2026-07-18', TIMESTAMPTZ '2026-07-18 00:00:00+00', TIMESTAMPTZ '2026-08-01 00:00:00+00')
    ) AS w(window_start, starts_at, ends_at)
), views AS (
    SELECT w.window_start, e.user_id, e.event_timestamp
    FROM windows w
    JOIN events e ON e.event_name = 'product_viewed'
                 AND e.event_timestamp >= w.starts_at AND e.event_timestamp < w.ends_at
    JOIN users u ON u.user_id = e.user_id
    WHERE u.is_serviceable AND u.signup_completed_at IS NOT NULL
), converted AS (
    SELECT DISTINCT v.window_start, v.user_id
    FROM views v
    JOIN orders o ON o.user_id = v.user_id
                 AND o.final_status = 'delivered'
                 AND o.order_placed_at >= v.event_timestamp
                 AND o.order_placed_at <  v.event_timestamp + INTERVAL '24 hours'
)
SELECT v.window_start,
       COUNT(DISTINCT v.user_id)                                               AS viewers,
       COUNT(DISTINCT c.user_id)                                               AS converted_users,
       ROUND(COUNT(DISTINCT c.user_id)::numeric / COUNT(DISTINCT v.user_id), 5) AS conversion_rate
FROM views v
LEFT JOIN converted c ON c.window_start = v.window_start AND c.user_id = v.user_id
GROUP BY v.window_start
ORDER BY v.window_start;

-- @name: baseline_daily_new_viewers
-- How fast do new distinct viewers arrive? Used to estimate how many users a test of N days collects.
WITH first_view AS (
    SELECT e.user_id, MIN(e.event_timestamp)::date AS first_day
    FROM events e JOIN users u USING (user_id)
    WHERE e.event_name = 'product_viewed'
      AND e.event_timestamp >= TIMESTAMPTZ '2026-07-04 00:00:00+00'
      AND e.event_timestamp <  TIMESTAMPTZ '2026-08-01 00:00:00+00'
      AND u.is_serviceable AND u.signup_completed_at IS NOT NULL
    GROUP BY e.user_id
)
SELECT first_day, COUNT(*) AS new_viewers,
       SUM(COUNT(*)) OVER (ORDER BY first_day) AS cumulative_viewers
FROM first_view GROUP BY first_day ORDER BY first_day;

-- @name: baseline_secondary
-- Other baselines over the most recent 14 days (18-31 Jul).
WITH active AS (
    SELECT DISTINCT s.user_id FROM sessions s JOIN users u USING (user_id)
    WHERE s.session_started_at >= TIMESTAMPTZ '2026-07-18 00:00:00+00'
      AND s.session_started_at <  TIMESTAMPTZ '2026-08-01 00:00:00+00'
      AND u.is_serviceable AND u.signup_completed_at IS NOT NULL
), o AS (
    SELECT * FROM orders
    WHERE order_placed_at >= TIMESTAMPTZ '2026-07-18 00:00:00+00'
      AND order_placed_at <  TIMESTAMPTZ '2026-08-01 00:00:00+00'
)
SELECT (SELECT COUNT(*) FROM active)                                               AS active_users,
       (SELECT COUNT(*) FROM o WHERE final_status = 'delivered')                    AS successful_orders,
       ROUND((SELECT COUNT(*) FROM o WHERE final_status = 'delivered')::numeric
             / (SELECT COUNT(*) FROM active), 5)                                    AS successful_orders_per_active_user,
       ROUND((SELECT AVG((final_status <> 'delivered')::int) FROM o), 5)            AS cancellation_rate,
       ROUND((SELECT AVG(order_value) FROM o WHERE final_status = 'delivered'), 2)  AS aov,
       ROUND((SELECT STDDEV(order_value) FROM o WHERE final_status = 'delivered'), 2) AS aov_sd;
