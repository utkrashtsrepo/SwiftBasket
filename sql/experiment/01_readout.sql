-- Phase 8. Experiment readout for smart_recs_v1.
-- Runs unchanged on any schema with the app's tables:
--   python -m analytics.run_sql sql/experiment/01_readout.sql --schema sim      (SIMULATED-EXPERIMENT)
--   python -m analytics.run_sql sql/experiment/01_readout.sql --schema public   (APP-GENERATED)
-- The window comes from experiment_registry (ends_at NULL means "until now").
-- Analysis is intent-to-treat: users are counted in the group they were assigned to,
-- whether or not they actually saw or used the list.

-- @name: per_user
-- One row per assigned user. Python uses this for confidence intervals.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at
    FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), assigned AS (
    SELECT a.user_id, a.variant, a.assigned_at, a.first_exposed_at
    FROM experiment_assignments a, params p
    WHERE a.experiment_id = 'smart_recs_v1' AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at
), views AS (
    SELECT e.user_id, e.event_timestamp
    FROM events e JOIN assigned a USING (user_id), params p
    WHERE e.event_name = 'product_viewed'
      AND e.event_timestamp >= a.assigned_at AND e.event_timestamp < p.ends_at
), win_orders AS (
    SELECT o.*
    FROM orders o JOIN assigned a USING (user_id), params p
    WHERE o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
), prior AS (
    SELECT a.user_id, COUNT(o.order_id) AS prior_successful_orders
    FROM assigned a LEFT JOIN orders o ON o.user_id = a.user_id AND o.final_status = 'delivered'
                                       AND o.order_placed_at < a.assigned_at
    GROUP BY a.user_id
), pre_period AS (
    -- Before the experiment started: used to check the two groups were alike (no selection bias).
    SELECT a.user_id, BOOL_OR(o.order_id IS NOT NULL) AS ordered_in_28d_before
    FROM assigned a, params p
    LEFT JOIN LATERAL (SELECT order_id FROM orders o WHERE o.user_id = a.user_id AND o.final_status = 'delivered'
                         AND o.order_placed_at >= p.starts_at - INTERVAL '28 days'
                         AND o.order_placed_at < p.starts_at LIMIT 1) o ON TRUE
    GROUP BY a.user_id
)
SELECT a.user_id,
       a.variant,
       a.assigned_at::date                                                      AS assigned_day,
       a.first_exposed_at IS NOT NULL                                           AS exposed,
       CASE WHEN u.first_seen_at >= p.starts_at THEN 'new' ELSE 'returning' END AS user_type,
       u.initial_city                                                           AS city,
       u.acquisition_channel                                                    AS channel,
       CASE WHEN pr.prior_successful_orders = 0 THEN '0 prior orders'
            WHEN pr.prior_successful_orders = 1 THEN '1 prior order'
            ELSE '2+ prior orders' END                                          AS order_history,
       EXISTS (SELECT 1 FROM views v WHERE v.user_id = a.user_id)               AS viewed,
       EXISTS (SELECT 1 FROM views v JOIN win_orders o ON o.user_id = v.user_id
               WHERE v.user_id = a.user_id AND o.final_status = 'delivered'
                 AND o.order_placed_at >= v.event_timestamp
                 AND o.order_placed_at < v.event_timestamp + INTERVAL '24 hours') AS converted_24h,
       (SELECT COUNT(*) FROM win_orders o WHERE o.user_id = a.user_id AND o.final_status = 'delivered') AS successful_orders,
       (SELECT COUNT(*) FROM win_orders o WHERE o.user_id = a.user_id)                                   AS all_orders,
       (SELECT COUNT(*) FROM win_orders o WHERE o.user_id = a.user_id AND o.final_status <> 'delivered') AS failed_orders,
       EXISTS (SELECT 1 FROM sessions s WHERE s.user_id = a.user_id
               AND s.session_started_at >= a.assigned_at + INTERVAL '7 days'
               AND s.session_started_at < p.ends_at)                            AS returned_after_7d,
       a.assigned_at < p.ends_at - INTERVAL '7 days'                           AS mature_for_d7,
       COALESCE(pp.ordered_in_28d_before, FALSE)                                AS ordered_in_28d_before
FROM assigned a
JOIN users u USING (user_id)
JOIN prior pr USING (user_id)
JOIN pre_period pp USING (user_id)
CROSS JOIN params p
WHERE NOT u.is_internal;   -- staff test accounts never count in the readout

-- @name: delivered_orders
-- Every successful order in the window, for AOV.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
)
SELECT a.variant, o.order_id, o.order_placed_at::date AS order_day, o.order_value::float AS order_value
FROM orders o
JOIN experiment_assignments a ON a.user_id = o.user_id AND a.experiment_id = 'smart_recs_v1'
CROSS JOIN params p
WHERE o.final_status = 'delivered'
  AND o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
  AND a.assigned_at >= p.starts_at;

-- @name: daily
-- Daily control vs treatment: users who viewed a product that day, and how many converted within 24 hours.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), assigned AS (
    SELECT a.* FROM experiment_assignments a, params p
    WHERE a.experiment_id = 'smart_recs_v1' AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at
), day_views AS (
    SELECT a.variant, e.user_id, e.event_timestamp::date AS day, MIN(e.event_timestamp) AS first_view
    FROM events e JOIN assigned a USING (user_id), params p
    WHERE e.event_name = 'product_viewed' AND e.event_timestamp >= a.assigned_at AND e.event_timestamp < p.ends_at
    GROUP BY 1, 2, 3
)
SELECT dv.day, dv.variant,
       COUNT(*) AS viewers,
       COUNT(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM orders o WHERE o.user_id = dv.user_id AND o.final_status = 'delivered'
             AND o.order_placed_at >= dv.first_view AND o.order_placed_at < dv.first_view + INTERVAL '24 hours')) AS converted,
       (SELECT COUNT(*) FROM orders o JOIN assigned a2 USING (user_id)
         WHERE a2.variant = dv.variant AND o.final_status = 'delivered'
           AND o.order_placed_at::date = dv.day AND o.order_placed_at >= a2.assigned_at) AS successful_orders
FROM day_views dv
GROUP BY dv.day, dv.variant
ORDER BY dv.day, dv.variant;

-- @name: rec_engagement
-- Recommendation funnel for the treatment group. Duplicates are removed by request_id.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), t AS (
    SELECT a.user_id FROM experiment_assignments a, params p
    WHERE a.experiment_id = 'smart_recs_v1' AND a.variant = 'treatment'
      AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at
), served AS (
    SELECT r.* FROM recommendation_requests r JOIN t USING (user_id), params p
    WHERE r.served_at >= p.starts_at AND r.served_at < p.ends_at
), ev AS (
    SELECT DISTINCT e.user_id, e.event_name, e.event_properties->>'request_id' AS request_id,
           e.event_properties->>'placement' AS placement, e.event_properties->>'source' AS source, e.product_id
    FROM events e JOIN t USING (user_id), params p
    WHERE e.event_timestamp >= p.starts_at AND e.event_timestamp < p.ends_at
      AND e.event_name IN ('recommendation_module_viewed', 'recommendation_clicked', 'add_to_cart')
)
SELECT s.placement,
       COUNT(DISTINCT s.request_id)                                                         AS lists_served,
       COUNT(DISTINCT s.request_id) FILTER (WHERE s.status = 'ok')                          AS lists_with_items,
       COUNT(DISTINCT s.request_id) FILTER (WHERE s.status = 'error')                       AS lists_failed,
       COUNT(DISTINCT ev.request_id) FILTER (WHERE ev.event_name = 'recommendation_module_viewed') AS module_views,
       COUNT(DISTINCT (ev.request_id, ev.product_id)) FILTER (WHERE ev.event_name = 'recommendation_clicked') AS clicks,
       COUNT(DISTINCT (ev.request_id, ev.product_id)) FILTER (
           WHERE ev.event_name = 'add_to_cart' AND ev.source IN ('home_rec', 'cart_rec'))   AS adds_from_list,
       COUNT(DISTINCT s.user_id)                                                            AS users_served,
       COUNT(DISTINCT ev.user_id) FILTER (
           WHERE ev.event_name = 'add_to_cart' AND ev.source IN ('home_rec', 'cart_rec'))   AS users_who_added
FROM served s
LEFT JOIN ev ON ev.request_id = s.request_id::text
GROUP BY ROLLUP (s.placement)
ORDER BY s.placement NULLS LAST;

-- @name: latency
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
)
SELECT COALESCE(variant, 'not_assigned') AS variant,
       CASE WHEN path = '/api/recommendations' THEN 'recommendations' ELSE 'other' END AS endpoint,
       COUNT(*) AS requests,
       ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY latency_ms)::numeric, 2) AS p50_ms,
       ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric, 2) AS p95_ms,
       ROUND(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY latency_ms)::numeric, 2) AS p99_ms,
       ROUND(AVG((status_code >= 500)::int)::numeric * 100, 3)                     AS error_rate_pct
FROM api_request_log, params p
WHERE logged_at >= p.starts_at AND logged_at < p.ends_at
GROUP BY 1, 2
ORDER BY 1, 2;
