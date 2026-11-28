-- Phase 7. Metrics framework: one query per metric, by experiment group.
-- Runs on any schema with the app tables (sim, sim_pessimistic, sim_null, public).
-- Full definitions are in docs/07_metrics_framework.md.
-- Every query reads the experiment window from experiment_registry.

-- @name: m0_north_star_monthly
-- North Star (business view): successful orders per monthly active user, by calendar month.
-- Numerator: orders with final_status = 'delivered' placed in the month.
-- Denominator: distinct users with at least one session in the month.
WITH mau AS (
    SELECT DATE_TRUNC('month', session_started_at)::date AS month, COUNT(DISTINCT user_id) AS mau
    FROM sessions GROUP BY 1
), success AS (
    SELECT DATE_TRUNC('month', order_placed_at)::date AS month, COUNT(*) AS successful_orders
    FROM orders WHERE final_status = 'delivered' GROUP BY 1
)
SELECT m.month, m.mau, COALESCE(s.successful_orders, 0) AS successful_orders,
       ROUND(COALESCE(s.successful_orders, 0)::numeric / m.mau, 4) AS successful_orders_per_mau
FROM mau m LEFT JOIN success s USING (month)
ORDER BY m.month;

-- @name: m1_north_star_by_variant
-- North Star (experiment view): successful orders per active user during the window.
-- Every assigned user was active (assignment happens on their first session), so active users = assigned users.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
a AS (SELECT x.* FROM experiment_assignments x, p WHERE x.experiment_id = 'smart_recs_v1'
        AND x.assigned_at >= p.starts_at AND x.assigned_at < p.ends_at)
SELECT a.variant,
       COUNT(DISTINCT a.user_id)                                                           AS active_users,
       COUNT(o.order_id)                                                                   AS successful_orders,
       ROUND(COUNT(o.order_id)::numeric / COUNT(DISTINCT a.user_id), 4)                    AS successful_orders_per_active_user
FROM a CROSS JOIN p
LEFT JOIN orders o ON o.user_id = a.user_id AND o.final_status = 'delivered'
                  AND o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
GROUP BY a.variant ORDER BY a.variant;

-- @name: m2_primary_view_to_order
-- Primary: product-view-to-successful-order conversion, user level, 24-hour attribution.
-- Denominator: assigned users with at least one product_viewed event after assignment, inside the window.
-- Numerator: those users with a delivered order placed within 24 hours after any of those views.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
a AS (SELECT x.* FROM experiment_assignments x, p WHERE x.experiment_id = 'smart_recs_v1'
        AND x.assigned_at >= p.starts_at AND x.assigned_at < p.ends_at),
v AS (SELECT e.user_id, e.event_timestamp FROM events e JOIN a USING (user_id), p
      WHERE e.event_name = 'product_viewed' AND e.event_timestamp >= a.assigned_at AND e.event_timestamp < p.ends_at),
conv AS (SELECT DISTINCT v.user_id FROM v JOIN orders o ON o.user_id = v.user_id AND o.final_status = 'delivered'
         AND o.order_placed_at >= v.event_timestamp AND o.order_placed_at < v.event_timestamp + INTERVAL '24 hours')
SELECT a.variant,
       COUNT(DISTINCT v.user_id)                                                     AS viewers,
       COUNT(DISTINCT c.user_id)                                                     AS converted_viewers,
       ROUND(COUNT(DISTINCT c.user_id)::numeric / NULLIF(COUNT(DISTINCT v.user_id), 0), 4) AS view_to_order_conversion
FROM a
LEFT JOIN v ON v.user_id = a.user_id
LEFT JOIN conv c ON c.user_id = v.user_id
GROUP BY a.variant ORDER BY a.variant;

-- @name: m3_recommendation_adoption
-- Secondary: share of treatment users who were served a list and added at least one item from it.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
served AS (SELECT DISTINCT r.user_id FROM recommendation_requests r, p
           WHERE r.status = 'ok' AND r.served_at >= p.starts_at AND r.served_at < p.ends_at),
adopted AS (SELECT DISTINCT e.user_id FROM events e, p
            WHERE e.event_name = 'add_to_cart' AND e.event_properties->>'source' IN ('home_rec', 'cart_rec')
              AND e.event_timestamp >= p.starts_at AND e.event_timestamp < p.ends_at)
SELECT COUNT(*) AS users_served, COUNT(ad.user_id) AS users_who_added,
       ROUND(COUNT(ad.user_id)::numeric / NULLIF(COUNT(*), 0), 4) AS adoption_rate
FROM served s LEFT JOIN adopted ad USING (user_id);

-- @name: m4_recommendation_ctr
-- Secondary: click-through rate = distinct clicked items / distinct lists viewed, by placement.
-- Duplicates are removed by (request_id, product_id).
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
e AS (SELECT DISTINCT event_name, event_properties->>'request_id' AS request_id,
             event_properties->>'placement' AS placement, product_id
      FROM events, p
      WHERE event_name IN ('recommendation_module_viewed', 'recommendation_clicked')
        AND event_timestamp >= p.starts_at AND event_timestamp < p.ends_at)
SELECT placement,
       COUNT(DISTINCT request_id) FILTER (WHERE event_name = 'recommendation_module_viewed')          AS lists_viewed,
       COUNT(DISTINCT (request_id, product_id)) FILTER (WHERE event_name = 'recommendation_clicked') AS clicks,
       ROUND(COUNT(DISTINCT (request_id, product_id)) FILTER (WHERE event_name = 'recommendation_clicked')::numeric
             / NULLIF(COUNT(DISTINCT request_id) FILTER (WHERE event_name = 'recommendation_module_viewed'), 0), 4) AS ctr
FROM e GROUP BY placement ORDER BY placement;

-- @name: m5_repeat_orders
-- Secondary: share of buyers with 2 or more successful orders in the window.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
a AS (SELECT x.* FROM experiment_assignments x, p WHERE x.experiment_id = 'smart_recs_v1'
        AND x.assigned_at >= p.starts_at AND x.assigned_at < p.ends_at),
b AS (SELECT a.variant, a.user_id, COUNT(*) AS n FROM a JOIN orders o ON o.user_id = a.user_id, p
      WHERE o.final_status = 'delivered' AND o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
      GROUP BY 1, 2)
SELECT variant, COUNT(*) AS buyers, COUNT(*) FILTER (WHERE n >= 2) AS repeat_buyers,
       ROUND(AVG((n >= 2)::int), 4) AS repeat_buyer_rate,
       ROUND(AVG(n), 4) AS successful_orders_per_buyer
FROM b GROUP BY variant ORDER BY variant;

-- @name: m6_cancellation_rate
-- Guardrail: orders not delivered (cancelled by user or store, or delivery failed) / all orders placed.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
a AS (SELECT x.* FROM experiment_assignments x, p WHERE x.experiment_id = 'smart_recs_v1'
        AND x.assigned_at >= p.starts_at AND x.assigned_at < p.ends_at)
SELECT a.variant, COUNT(*) AS orders, COUNT(*) FILTER (WHERE o.final_status <> 'delivered') AS not_delivered,
       ROUND(AVG((o.final_status <> 'delivered')::int), 4) AS cancellation_rate
FROM a JOIN orders o ON o.user_id = a.user_id, p
WHERE o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
GROUP BY a.variant ORDER BY a.variant;

-- @name: m7_average_order_value
-- Guardrail: mean order_value of successful orders.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'),
a AS (SELECT x.* FROM experiment_assignments x, p WHERE x.experiment_id = 'smart_recs_v1'
        AND x.assigned_at >= p.starts_at AND x.assigned_at < p.ends_at)
SELECT a.variant, COUNT(*) AS successful_orders, ROUND(AVG(o.order_value), 2) AS aov,
       ROUND(STDDEV(o.order_value), 2) AS sd
FROM a JOIN orders o ON o.user_id = a.user_id, p
WHERE o.final_status = 'delivered' AND o.order_placed_at >= a.assigned_at AND o.order_placed_at < p.ends_at
GROUP BY a.variant ORDER BY a.variant;

-- @name: m8_app_latency
-- Guardrail: p95 latency of /api/recommendations and of all other API calls, by group.
WITH p AS (SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1')
SELECT COALESCE(variant, 'not_assigned') AS variant,
       CASE WHEN path = '/api/recommendations' THEN 'recommendations' ELSE 'other' END AS endpoint,
       COUNT(*) AS requests,
       ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric, 2) AS p95_ms
FROM api_request_log, p
WHERE logged_at >= p.starts_at AND logged_at < p.ends_at
GROUP BY 1, 2 ORDER BY 1, 2;
