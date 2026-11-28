-- Phase 2C. Product behaviour.
-- Data: HISTORICAL-SYNTHETIC.

-- @name: discovery_path
-- How users find products (search or category browse) and how each path performs.
WITH flags AS (
    SELECT e.session_id,
           BOOL_OR(e.event_name = 'search_submitted')  AS searched,
           BOOL_OR(e.event_name = 'category_viewed')   AS browsed,
           BOOL_OR(e.event_name = 'zero_results_seen') AS zero_results,
           BOOL_OR(e.event_name = 'product_viewed')    AS viewed,
           BOOL_OR(e.event_name = 'add_to_cart')       AS carted
    FROM events e
    GROUP BY e.session_id
)
SELECT CASE WHEN searched THEN 'search' WHEN browsed THEN 'category_browse' ELSE 'no_discovery' END AS path,
       COUNT(*)                                                                    AS sessions,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)                          AS share_pct,
       ROUND(100.0 * AVG(zero_results::int), 2)                                    AS zero_result_pct,
       ROUND(100.0 * AVG(viewed::int), 2)                                          AS reached_product_view_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE carted) / NULLIF(COUNT(*) FILTER (WHERE viewed), 0), 2) AS view_to_cart_pct
FROM flags
GROUP BY 1
ORDER BY sessions DESC;

-- @name: view_to_cart_by_category
-- For each product view: was that same product added to cart in the same session?
WITH views AS (
    SELECT e.session_id, e.product_id
    FROM events e WHERE e.event_name = 'product_viewed'
), carts AS (
    SELECT DISTINCT e.session_id, e.product_id
    FROM events e WHERE e.event_name = 'add_to_cart'
)
SELECT p.category,
       COUNT(*)                                                     AS product_views,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)           AS share_of_views_pct,
       ROUND(100.0 * AVG((c.session_id IS NOT NULL)::int), 2)       AS view_to_cart_pct
FROM views v
JOIN products p USING (product_id)
LEFT JOIN carts c ON c.session_id = v.session_id AND c.product_id = v.product_id
GROUP BY p.category
ORDER BY product_views DESC;

-- @name: top_viewed_products
WITH views AS (
    SELECT product_id, COUNT(*) AS views
    FROM events WHERE event_name = 'product_viewed'
    GROUP BY product_id
), ranked AS (
    SELECT v.*, ROW_NUMBER() OVER (ORDER BY views DESC, product_id) AS view_rank,
           SUM(views) OVER () AS total_views
    FROM views v
)
SELECT r.view_rank, p.product_name, p.category, r.views,
       ROUND(100.0 * r.views / r.total_views, 3) AS share_of_views_pct
FROM ranked r JOIN products p USING (product_id)
WHERE r.view_rank <= 10
ORDER BY r.view_rank;

-- @name: view_concentration
-- How concentrated is attention? If views are spread evenly, "most popular" lists carry little signal.
WITH views AS (
    SELECT product_id, COUNT(*) AS views FROM events WHERE event_name = 'product_viewed' GROUP BY product_id
), ranked AS (
    SELECT views, NTILE(10) OVER (ORDER BY views DESC) AS decile FROM views
)
SELECT (SELECT COUNT(*) FROM products WHERE is_active)               AS active_products,
       (SELECT COUNT(*) FROM views)                                   AS products_with_views,
       ROUND(100.0 * SUM(views) FILTER (WHERE decile = 1) / SUM(views), 2) AS top_10pct_products_share_of_views_pct,
       MAX(views)                                                     AS max_views_one_product,
       ROUND(AVG(views), 1)                                           AS avg_views_per_product
FROM ranked;

-- @name: views_per_session
SELECT views_in_session, COUNT(*) AS sessions
FROM (
    SELECT session_id, COUNT(*) FILTER (WHERE event_name = 'product_viewed') AS views_in_session
    FROM events GROUP BY session_id
) s
GROUP BY views_in_session
ORDER BY views_in_session;

-- @name: cart_abandonment_by_band
-- Cart value bands match the fee rules: delivery fee below Rs 199, handling fee below Rs 399.
SELECT CASE WHEN checkout_started_at < TIMESTAMPTZ '2026-04-15 00:00:00+00' THEN '1_pre_15_apr' ELSE '2_post_15_apr' END AS period,
       CASE WHEN subtotal < 199 THEN '1_below_199' WHEN subtotal < 399 THEN '2_199_to_398' ELSE '3_399_plus' END            AS cart_band,
       COUNT(*)                                                                         AS checkouts,
       ROUND(100.0 * AVG((checkout_outcome = 'abandoned')::int), 2)                     AS abandoned_pct,
       ROUND(100.0 * AVG((checkout_outcome = 'payment_failed')::int), 2)                AS payment_failed_pct,
       ROUND(100.0 * AVG((checkout_outcome = 'order_created')::int), 2)                 AS order_created_pct,
       ROUND(AVG(handling_fee + delivery_fee), 2)                                       AS avg_fees
FROM checkout_attempts
GROUP BY 1, 2
ORDER BY 1, 2;

-- @name: cart_value_distribution
-- Minimum order value is Rs 99. A checkout below Rs 99 cannot be paid.
SELECT CASE WHEN subtotal < 99  THEN '0_below_99_minimum'
            WHEN subtotal < 199 THEN '1_99_to_198'
            WHEN subtotal < 399 THEN '2_199_to_398'
            ELSE '3_399_plus' END                                       AS cart_band,
       COUNT(*)                                                         AS checkouts,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)               AS share_of_checkouts_pct,
       ROUND(100.0 * AVG((checkout_outcome = 'order_created')::int), 2) AS order_created_pct,
       COUNT(*) FILTER (WHERE checkout_outcome = 'abandoned')           AS abandoned_checkouts,
       ROUND(100.0 * COUNT(*) FILTER (WHERE checkout_outcome = 'abandoned')
             / SUM(COUNT(*) FILTER (WHERE checkout_outcome = 'abandoned')) OVER (), 2) AS share_of_all_abandonment_pct,
       ROUND(AVG(subtotal), 2)                                          AS avg_subtotal,
       ROUND(AVG(item_count), 2)                                        AS avg_items
FROM checkout_attempts
GROUP BY 1 ORDER BY 1;

-- @name: duplicate_product_names
-- Data quality: several product IDs share the same display name.
SELECT COUNT(*) AS names_used_by_more_than_one_product,
       SUM(n)   AS products_affected
FROM (SELECT product_name, COUNT(*) AS n FROM products GROUP BY product_name HAVING COUNT(*) > 1) d;

-- @name: repeat_orders
WITH buyer AS (
    SELECT user_id, COUNT(*) AS delivered_orders,
           MIN(order_placed_at) AS first_at,
           (ARRAY_AGG(order_placed_at ORDER BY order_placed_at))[2] AS second_at
    FROM orders WHERE final_status = 'delivered'
    GROUP BY user_id
)
SELECT COUNT(*)                                                      AS buyers,
       COUNT(*) FILTER (WHERE delivered_orders = 1)                  AS one_order,
       COUNT(*) FILTER (WHERE delivered_orders = 2)                  AS two_orders,
       COUNT(*) FILTER (WHERE delivered_orders >= 3)                 AS three_plus_orders,
       ROUND(100.0 * AVG((delivered_orders >= 2)::int), 2)           AS repeat_rate_pct,
       ROUND(AVG(delivered_orders), 3)                               AS orders_per_buyer,
       PERCENTILE_CONT(0.5) WITHIN GROUP (
           ORDER BY EXTRACT(EPOCH FROM second_at - first_at) / 86400.0)  AS median_days_to_second_order
FROM buyer;

-- @name: repeat_affinity
-- For each repeat (2nd or later) delivered order: did it contain the same product or the
-- same category as any earlier delivered order by that user?
-- expected_*_if_random is what we would see if items were picked at random from the catalogue.
WITH items AS (
    SELECT o.user_id, o.order_id, o.order_placed_at, oi.product_id, p.category
    FROM orders o
    JOIN order_items oi USING (order_id)
    JOIN products p USING (product_id)
    WHERE o.final_status = 'delivered'
), repeat_orders AS (
    SELECT DISTINCT i.user_id, i.order_id, i.order_placed_at
    FROM items i
    WHERE EXISTS (SELECT 1 FROM items j WHERE j.user_id = i.user_id AND j.order_placed_at < i.order_placed_at)
), checks AS (
    SELECT r.order_id,
           EXISTS (SELECT 1 FROM items a JOIN items b ON b.user_id = a.user_id AND b.order_placed_at < a.order_placed_at
                    AND b.product_id = a.product_id
                   WHERE a.order_id = r.order_id) AS same_product,
           EXISTS (SELECT 1 FROM items a JOIN items b ON b.user_id = a.user_id AND b.order_placed_at < a.order_placed_at
                    AND b.category = a.category
                   WHERE a.order_id = r.order_id) AS same_category
    FROM repeat_orders r
)
SELECT COUNT(*)                                          AS repeat_orders,
       ROUND(100.0 * AVG(same_product::int), 2)          AS contains_previously_bought_product_pct,
       ROUND(100.0 * AVG(same_category::int), 2)         AS contains_previously_bought_category_pct
FROM checks;

-- @name: category_affinity_first_view
-- Do users keep coming back to the same category? Share of a user's product views that fall in
-- their single most-viewed category, versus what a random spread across categories would give.
WITH v AS (
    SELECT e.user_id, p.category
    FROM events e JOIN products p USING (product_id)
    WHERE e.event_name = 'product_viewed'
), per_user AS (
    SELECT user_id, category, COUNT(*) AS n,
           SUM(COUNT(*)) OVER (PARTITION BY user_id) AS total,
           ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY COUNT(*) DESC, category) AS rk
    FROM v GROUP BY user_id, category
), global_mix AS (
    SELECT SUM(share * share) AS hhi FROM (
        SELECT COUNT(*)::numeric / SUM(COUNT(*)) OVER () AS share FROM v GROUP BY category) g
)
SELECT COUNT(*)                                                   AS users_with_3plus_views,
       ROUND(100.0 * AVG(n::numeric / total), 2)                  AS top_category_share_of_views_pct,
       ROUND(100.0 * (SELECT hhi FROM global_mix), 2)             AS expected_same_category_if_random_pct
FROM per_user
WHERE rk = 1 AND total >= 3;

-- @name: retention_exact_day
-- Exact-day retention: share of users active on day N after first open. Only mature cohorts count.
WITH acquired AS (
    SELECT user_id, first_seen_at::date AS cohort_date FROM users
), active_days AS (
    SELECT DISTINCT user_id, session_started_at::date AS activity_date FROM sessions
), days AS (
    SELECT * FROM (VALUES (1), (7), (14), (30)) AS d(day_number)
)
SELECT 'D' || d.day_number                                       AS retention_day,
       COUNT(DISTINCT a.user_id)                                 AS eligible_users,
       COUNT(DISTINCT ad.user_id)                                AS retained_users,
       ROUND(100.0 * COUNT(DISTINCT ad.user_id) / COUNT(DISTINCT a.user_id), 2) AS retention_pct
FROM acquired a
CROSS JOIN days d
LEFT JOIN active_days ad ON ad.user_id = a.user_id AND ad.activity_date = a.cohort_date + d.day_number
WHERE a.cohort_date <= DATE '2026-08-07' - d.day_number
GROUP BY d.day_number
ORDER BY d.day_number;

-- @name: monthly_orders_aov_nsm
-- North Star baseline: successful (delivered) orders per monthly active user.
WITH mau AS (
    SELECT DATE_TRUNC('month', session_started_at)::date AS month, COUNT(DISTINCT user_id) AS mau
    FROM sessions GROUP BY 1
), delivered AS (
    SELECT DATE_TRUNC('month', order_placed_at)::date AS month,
           COUNT(*) AS successful_orders, AVG(order_value) AS aov,
           AVG((subtotal < 399)::int) AS share_below_399
    FROM orders WHERE final_status = 'delivered' GROUP BY 1
), all_orders AS (
    SELECT DATE_TRUNC('month', order_placed_at)::date AS month,
           AVG((final_status <> 'delivered')::int) AS cancel_or_fail_rate
    FROM orders GROUP BY 1
)
SELECT m.month, m.mau, d.successful_orders,
       ROUND(d.successful_orders::numeric / m.mau, 4)  AS successful_orders_per_mau,
       ROUND(d.aov, 2)                                 AS aov,
       ROUND(100.0 * d.share_below_399, 2)             AS orders_below_399_pct,
       ROUND(100.0 * a.cancel_or_fail_rate, 2)         AS cancel_or_fail_pct
FROM mau m
JOIN delivered d USING (month)
JOIN all_orders a USING (month)
WHERE m.month < DATE '2026-08-01'      -- August has only 7 days of data
ORDER BY m.month;

-- @name: aov_new_vs_repeat
WITH ranked AS (
    SELECT o.*, ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY order_placed_at) AS order_number
    FROM orders o WHERE final_status = 'delivered'
)
SELECT CASE WHEN order_number = 1 THEN 'first order' ELSE 'repeat order' END AS order_type,
       COUNT(*) AS orders, ROUND(AVG(order_value), 2) AS aov, ROUND(AVG(item_count), 2) AS avg_items
FROM ranked GROUP BY 1 ORDER BY 1;
