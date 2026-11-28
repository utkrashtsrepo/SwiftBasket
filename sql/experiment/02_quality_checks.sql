-- Phase 8. Data quality checks for smart_recs_v1. Run before trusting any result.
-- Each query returns counts. The expected value for a healthy experiment is in the comment.

-- @name: qc_sample_ratio
-- Sample Ratio Mismatch. Expected: close to the planned 50/50 (chi-square test in Python).
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at, planned_treatment_share
    FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
)
SELECT a.variant, COUNT(*) AS users, MAX(p.planned_treatment_share) AS planned_treatment_share
FROM experiment_assignments a, params p
WHERE a.experiment_id = 'smart_recs_v1' AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at
GROUP BY a.variant ORDER BY a.variant;

-- @name: qc_duplicate_events
-- Same user, session, event, time, product and properties logged more than once. Expected: 0.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), d AS (
    SELECT e.event_name, COUNT(*) - 1 AS extra_copies
    FROM events e, params p
    WHERE e.event_timestamp >= p.starts_at AND e.event_timestamp < p.ends_at
    GROUP BY e.user_id, e.session_id, e.event_name, e.event_timestamp, e.product_id, e.event_properties::text
    HAVING COUNT(*) > 1
)
SELECT event_name, COUNT(*) AS duplicated_groups, SUM(extra_copies) AS extra_rows
FROM d GROUP BY event_name ORDER BY extra_rows DESC;

-- @name: qc_missing_events
-- Things we know happened but whose event is missing. Expected: 0 for each.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), served AS (
    SELECT r.request_id::text AS request_id FROM recommendation_requests r, params p
    WHERE r.status = 'ok' AND r.served_at >= p.starts_at AND r.served_at < p.ends_at
), viewed AS (
    SELECT DISTINCT e.event_properties->>'request_id' AS request_id FROM events e, params p
    WHERE e.event_name = 'recommendation_module_viewed' AND e.event_timestamp >= p.starts_at
)
SELECT 'served list with no module_viewed event' AS check_name,
       (SELECT COUNT(*) FROM served s WHERE NOT EXISTS (SELECT 1 FROM viewed v WHERE v.request_id = s.request_id)) AS problems,
       (SELECT COUNT(*) FROM served) AS checked
UNION ALL
SELECT 'order with no order_placed event',
       (SELECT COUNT(*) FROM orders o, params p WHERE o.order_placed_at >= p.starts_at AND o.order_placed_at < p.ends_at
          AND NOT EXISTS (SELECT 1 FROM events e WHERE e.event_name = 'order_placed' AND e.order_id = o.order_id)),
       (SELECT COUNT(*) FROM orders o, params p WHERE o.order_placed_at >= p.starts_at AND o.order_placed_at < p.ends_at)
UNION ALL
SELECT 'assigned user with no exposure event',
       (SELECT COUNT(*) FROM experiment_assignments a, params p
         WHERE a.experiment_id = 'smart_recs_v1' AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at
           AND a.first_exposed_at IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM events e WHERE e.user_id = a.user_id AND e.event_name = 'experiment_exposure'
                             AND e.event_properties->>'experiment_id' = 'smart_recs_v1')),
       (SELECT COUNT(*) FROM experiment_assignments a, params p
         WHERE a.experiment_id = 'smart_recs_v1' AND a.assigned_at >= p.starts_at AND a.assigned_at < p.ends_at);

-- @name: qc_assignment_consistency
-- Users seen in the wrong group, or in more than one group. Expected: 0 for each.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), a AS (
    SELECT * FROM experiment_assignments WHERE experiment_id = 'smart_recs_v1'
)
SELECT 'user with more than one assignment' AS check_name,
       (SELECT COUNT(*) FROM (SELECT user_id FROM a GROUP BY user_id HAVING COUNT(DISTINCT variant) > 1) x) AS problems
UNION ALL
SELECT 'exposure event variant differs from assignment',
       (SELECT COUNT(*) FROM events e JOIN a USING (user_id)
         WHERE e.event_name = 'experiment_exposure' AND e.event_properties->>'experiment_id' = 'smart_recs_v1'
           AND e.event_properties->>'variant' <> a.variant)
UNION ALL
SELECT 'control user served a recommendation list',
       (SELECT COUNT(*) FROM recommendation_requests r JOIN a USING (user_id), params p
         WHERE a.variant = 'control' AND r.served_at >= p.starts_at AND r.served_at < p.ends_at)
UNION ALL
SELECT 'control user with recommendation events',
       (SELECT COUNT(*) FROM events e JOIN a USING (user_id), params p
         WHERE a.variant = 'control' AND e.event_name IN ('recommendation_module_viewed', 'recommendation_clicked')
           AND e.event_timestamp >= p.starts_at)
UNION ALL
SELECT 'exposure logged before assignment',
       (SELECT COUNT(*) FROM events e JOIN a USING (user_id)
         WHERE e.event_name = 'experiment_exposure' AND e.event_properties->>'experiment_id' = 'smart_recs_v1'
           AND e.event_timestamp < a.assigned_at);

-- @name: qc_tracking_errors
-- Events that break the tracking spec (PRD section 17). Expected: 0 for each.
WITH params AS (
    SELECT starts_at, COALESCE(ends_at, NOW()) AS ends_at FROM experiment_registry WHERE experiment_id = 'smart_recs_v1'
), e AS (
    SELECT * FROM events, params p WHERE event_timestamp >= p.starts_at AND event_timestamp < p.ends_at
)
SELECT 'recommendation event without request_id' AS check_name,
       COUNT(*) FILTER (WHERE event_name LIKE 'recommendation_%' AND NOT (event_properties ? 'request_id')) AS problems
FROM e
UNION ALL
SELECT 'add_to_cart from a list without request_id',
       COUNT(*) FILTER (WHERE event_name = 'add_to_cart' AND event_properties->>'source' IN ('home_rec', 'cart_rec')
                          AND NOT (event_properties ? 'request_id'))
FROM e
UNION ALL
SELECT 'click whose request_id was never served',
       COUNT(*) FILTER (WHERE event_name = 'recommendation_clicked' AND NOT EXISTS (
           SELECT 1 FROM recommendation_requests r WHERE r.request_id::text = e.event_properties->>'request_id'))
FROM e;
