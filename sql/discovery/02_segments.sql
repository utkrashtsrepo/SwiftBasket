-- Phase 2B. User segmentation.
-- Data: HISTORICAL-SYNTHETIC.
-- Part 1 uses eligible new users and their first 7 days (same rules as 01_funnel.sql).
-- Part 2 uses sessions, so it can compare new and returning users.

-- @name: segment_new_users_7d
WITH eligible AS (
    SELECT user_id, first_seen_at, initial_city, acquisition_channel, initial_platform, device_tier,
           CASE WHEN first_seen_at < TIMESTAMPTZ '2026-04-15 00:00:00+00'
                THEN 'pre_15_apr' ELSE 'post_15_apr' END AS cohort_period
    FROM users
    WHERE is_serviceable
      AND signup_completed_at IS NOT NULL
      AND first_seen_at < TIMESTAMPTZ '2026-08-01 00:00:00+00'
), user_flags AS (
    SELECT u.*,
           EXISTS (SELECT 1 FROM events e WHERE e.user_id = u.user_id AND e.event_name = 'product_viewed'
                     AND e.event_timestamp < u.first_seen_at + INTERVAL '7 days')   AS viewed,
           EXISTS (SELECT 1 FROM events e WHERE e.user_id = u.user_id AND e.event_name = 'add_to_cart'
                     AND e.event_timestamp < u.first_seen_at + INTERVAL '7 days')   AS carted,
           EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id AND o.final_status = 'delivered'
                     AND o.order_placed_at < u.first_seen_at + INTERVAL '7 days')   AS converted
    FROM eligible u
), long_form AS (
    SELECT 'city' AS dimension, initial_city AS segment, viewed, carted, converted FROM user_flags
    UNION ALL SELECT 'acquisition_channel', acquisition_channel, viewed, carted, converted FROM user_flags
    UNION ALL SELECT 'platform', initial_platform, viewed, carted, converted FROM user_flags
    UNION ALL SELECT 'device_tier', COALESCE(device_tier, 'unknown'), viewed, carted, converted FROM user_flags
    UNION ALL SELECT 'cohort_period', cohort_period, viewed, carted, converted FROM user_flags
    UNION ALL SELECT 'all', 'all_new_users', viewed, carted, converted FROM user_flags
)
SELECT dimension,
       segment,
       COUNT(*)                                                                       AS users,
       ROUND(100.0 * AVG(viewed::int), 2)                                             AS product_view_rate_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE carted) / NULLIF(COUNT(*) FILTER (WHERE viewed), 0), 2) AS view_to_cart_pct,
       ROUND(100.0 * AVG(converted::int), 2)                                          AS conversion_7d_pct
FROM long_form
GROUP BY dimension, segment
ORDER BY dimension, conversion_7d_pct DESC;

-- @name: segment_by_order_history
-- New vs returning, by number of successful orders the user had before the session started.
WITH eligible_sessions AS (
    SELECT s.session_id, s.user_id, s.session_started_at
    FROM sessions s
    JOIN users u USING (user_id)
    WHERE u.is_serviceable AND u.signup_completed_at IS NOT NULL
), history AS (
    SELECT es.session_id,
           (SELECT COUNT(*) FROM orders o
             WHERE o.user_id = es.user_id AND o.final_status = 'delivered'
               AND o.order_placed_at < es.session_started_at) AS prior_orders
    FROM eligible_sessions es
), flags AS (
    SELECT e.session_id,
           BOOL_OR(e.event_name = 'product_viewed')   AS viewed,
           BOOL_OR(e.event_name = 'add_to_cart')      AS carted,
           BOOL_OR(e.event_name = 'checkout_started') AS checked_out
    FROM events e JOIN eligible_sessions USING (session_id)
    GROUP BY e.session_id
), success AS (
    SELECT DISTINCT c.session_id
    FROM orders o JOIN checkout_attempts c USING (checkout_id)
    WHERE o.final_status = 'delivered'
)
SELECT CASE WHEN h.prior_orders = 0 THEN '0 prior orders (new)'
            WHEN h.prior_orders = 1 THEN '1 prior order'
            ELSE '2+ prior orders' END                                                    AS order_history,
       COUNT(*)                                                                           AS sessions,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)                                 AS share_of_sessions_pct,
       ROUND(100.0 * AVG(f.viewed::int), 2)                                               AS open_to_view_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.carted) / NULLIF(COUNT(*) FILTER (WHERE f.viewed), 0), 2)      AS view_to_cart_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.checked_out) / NULLIF(COUNT(*) FILTER (WHERE f.carted), 0), 2) AS cart_to_checkout_pct,
       ROUND(100.0 * COUNT(x.session_id) / NULLIF(COUNT(*) FILTER (WHERE f.checked_out), 0), 2)            AS checkout_to_success_pct,
       ROUND(100.0 * COUNT(x.session_id) / COUNT(*), 2)                                   AS session_conversion_pct
FROM history h
JOIN flags f USING (session_id)
LEFT JOIN success x USING (session_id)
GROUP BY 1
ORDER BY 1;
