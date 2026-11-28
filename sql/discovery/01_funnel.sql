-- Phase 2A. Conversion funnel.
-- Data: HISTORICAL-SYNTHETIC (seed-42 generator, 1 Jan - 7 Aug 2026).
--
-- Canonical definitions used across the project:
--   Eligible new user : serviceable city, signup completed, first seen before 1 Aug 2026
--                       (so every user has a full 7 days of data).
--   Successful order  : an order whose final_status is 'delivered'.
--   Ordered funnel    : a user reaches a stage only if the first time they reached it
--                       is at or after the first time they reached the previous stage.
-- "Restaurant view" in the original brief maps to "product view" here, because
-- SwiftBasket is a grocery app and has no restaurants.

-- @name: funnel_new_users_7d
WITH eligible AS (
    SELECT user_id, first_seen_at
    FROM users
    WHERE is_serviceable
      AND signup_completed_at IS NOT NULL
      AND first_seen_at < TIMESTAMPTZ '2026-08-01 00:00:00+00'
), stage_times AS (
    SELECT e.user_id,
           MIN(e.event_timestamp) FILTER (WHERE e.event_name = 'app_open')         AS app_open_at,
           MIN(e.event_timestamp) FILTER (WHERE e.event_name = 'product_viewed')   AS product_view_at,
           MIN(e.event_timestamp) FILTER (WHERE e.event_name = 'add_to_cart')      AS add_to_cart_at,
           MIN(e.event_timestamp) FILTER (WHERE e.event_name = 'checkout_started') AS checkout_at
    FROM events e
    JOIN eligible u USING (user_id)
    WHERE e.event_timestamp < u.first_seen_at + INTERVAL '7 days'
    GROUP BY e.user_id
), successful AS (
    SELECT o.user_id, MIN(o.order_placed_at) AS success_at
    FROM orders o
    JOIN eligible u USING (user_id)
    WHERE o.final_status = 'delivered'
      AND o.order_placed_at < u.first_seen_at + INTERVAL '7 days'
    GROUP BY o.user_id
), reached AS (
    SELECT s.user_id,
           s.app_open_at IS NOT NULL                              AS r1,
           COALESCE(s.product_view_at >= s.app_open_at, FALSE)    AS r2,
           COALESCE(s.add_to_cart_at  >= s.product_view_at, FALSE) AS r3,
           COALESCE(s.checkout_at     >= s.add_to_cart_at, FALSE)  AS r4,
           COALESCE(x.success_at      >= s.checkout_at, FALSE)     AS r5
    FROM stage_times s
    LEFT JOIN successful x USING (user_id)
), counts AS (
    SELECT 1 AS step_no, 'app_open' AS stage, COUNT(*) FILTER (WHERE r1) AS users FROM reached
    UNION ALL SELECT 2, 'product_view',      COUNT(*) FILTER (WHERE r1 AND r2) FROM reached
    UNION ALL SELECT 3, 'add_to_cart',       COUNT(*) FILTER (WHERE r1 AND r2 AND r3) FROM reached
    UNION ALL SELECT 4, 'checkout_started',  COUNT(*) FILTER (WHERE r1 AND r2 AND r3 AND r4) FROM reached
    UNION ALL SELECT 5, 'successful_order',  COUNT(*) FILTER (WHERE r1 AND r2 AND r3 AND r4 AND r5) FROM reached
)
SELECT step_no,
       stage,
       users,
       LAG(users) OVER (ORDER BY step_no) - users                            AS users_lost,
       ROUND(100.0 * users / LAG(users) OVER (ORDER BY step_no), 2)            AS step_conversion_pct,
       ROUND(100.0 - 100.0 * users / LAG(users) OVER (ORDER BY step_no), 2)    AS drop_off_pct,
       ROUND(100.0 * users / FIRST_VALUE(users) OVER (ORDER BY step_no), 2)    AS overall_conversion_pct
FROM counts
ORDER BY step_no;

-- @name: funnel_sessions_all_users
-- Session-level funnel for every session of an eligible (serviceable, signed-up) user,
-- new and returning. A successful order is linked to its session through checkout_attempts.
WITH eligible_sessions AS (
    SELECT s.session_id
    FROM sessions s
    JOIN users u USING (user_id)
    WHERE u.is_serviceable AND u.signup_completed_at IS NOT NULL
), flags AS (
    SELECT e.session_id,
           BOOL_OR(e.event_name = 'product_viewed')   AS viewed,
           BOOL_OR(e.event_name = 'add_to_cart')      AS carted,
           BOOL_OR(e.event_name = 'checkout_started') AS checked_out
    FROM events e
    JOIN eligible_sessions USING (session_id)
    GROUP BY e.session_id
), success AS (
    SELECT DISTINCT c.session_id
    FROM orders o
    JOIN checkout_attempts c USING (checkout_id)
    WHERE o.final_status = 'delivered'
), counts AS (
    SELECT 1 AS step_no, 'app_open' AS stage, COUNT(*) AS sessions FROM flags
    UNION ALL SELECT 2, 'product_view',     COUNT(*) FILTER (WHERE viewed) FROM flags
    UNION ALL SELECT 3, 'add_to_cart',      COUNT(*) FILTER (WHERE carted) FROM flags
    UNION ALL SELECT 4, 'checkout_started', COUNT(*) FILTER (WHERE checked_out) FROM flags
    UNION ALL SELECT 5, 'successful_order', COUNT(*) FROM flags f JOIN success x USING (session_id)
)
SELECT step_no,
       stage,
       sessions,
       LAG(sessions) OVER (ORDER BY step_no) - sessions                         AS sessions_lost,
       ROUND(100.0 * sessions / LAG(sessions) OVER (ORDER BY step_no), 2)         AS step_conversion_pct,
       ROUND(100.0 - 100.0 * sessions / LAG(sessions) OVER (ORDER BY step_no), 2) AS drop_off_pct,
       ROUND(100.0 * sessions / FIRST_VALUE(sessions) OVER (ORDER BY step_no), 2) AS overall_conversion_pct
FROM counts
ORDER BY step_no;

-- @name: funnel_by_period
-- Did any step change after the 15 April handling-fee change? Session-level step rates by period.
WITH base AS (
    SELECT s.session_id,
           CASE WHEN s.session_started_at < TIMESTAMPTZ '2026-04-15 00:00:00+00'
                THEN '1_pre_15_apr' ELSE '2_post_15_apr' END AS period
    FROM sessions s
    JOIN users u USING (user_id)
    WHERE u.is_serviceable AND u.signup_completed_at IS NOT NULL
), flags AS (
    SELECT b.period, b.session_id,
           BOOL_OR(e.event_name = 'product_viewed')   AS viewed,
           BOOL_OR(e.event_name = 'add_to_cart')      AS carted,
           BOOL_OR(e.event_name = 'checkout_started') AS checked_out
    FROM base b
    JOIN events e USING (session_id)
    GROUP BY b.period, b.session_id
), success AS (
    SELECT DISTINCT c.session_id
    FROM orders o JOIN checkout_attempts c USING (checkout_id)
    WHERE o.final_status = 'delivered'
)
SELECT f.period,
       COUNT(*) AS sessions,
       ROUND(100.0 * AVG(f.viewed::int), 2)                                                   AS open_to_view_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.carted) / NULLIF(COUNT(*) FILTER (WHERE f.viewed), 0), 2)      AS view_to_cart_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.checked_out) / NULLIF(COUNT(*) FILTER (WHERE f.carted), 0), 2) AS cart_to_checkout_pct,
       ROUND(100.0 * COUNT(x.session_id) / NULLIF(COUNT(*) FILTER (WHERE f.checked_out), 0), 2)            AS checkout_to_success_pct,
       ROUND(100.0 * COUNT(x.session_id) / COUNT(*), 2)                                       AS session_conversion_pct
FROM flags f
LEFT JOIN success x USING (session_id)
GROUP BY f.period
ORDER BY f.period;
