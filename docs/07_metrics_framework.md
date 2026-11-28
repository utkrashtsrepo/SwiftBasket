# Phase 7 — Metrics Framework

**Author:** Neha
**SQL:** `sql/metrics/01_metrics.sql` (one query per metric, by experiment group). Every query runs unchanged on the `sim` (simulation) and `public` (app) schemas.
**Cross-check:** the SQL results match the Python readout (`experimentation/analyze_experiment.py`) to 4 decimal places on the simulation data.

**Shared definitions**
- **Successful order:** an order with `final_status = 'delivered'`.
- **Product view:** a `product_viewed` event. It replaces "restaurant view" from the brief, because SwiftBasket is a grocery app.
- **Experiment window:** `experiment_registry.starts_at` to `ends_at` (an open window ends now).
- **Assigned user:** a row in `experiment_assignments` for `smart_recs_v1` with `assigned_at` inside the window. Internal accounts are excluded.

---

## North Star — Successful orders per monthly active user

| | |
|---|---|
| **Measures** | How many successful orders each active user generates. |
| **Why it matters** | It grows only when users both come back and complete orders. It ignores orders that are cancelled or fail. |
| **Numerator** | Delivered orders placed in the calendar month |
| **Denominator** | Distinct users with at least one session in that month (MAU) |
| **Reporting period** | Calendar month. For the 14-day test we use the same idea per group: delivered orders in the window ÷ active (assigned) users. |
| **SQL** | `m0_north_star_monthly`, `m1_north_star_by_variant` |
| **Expected direction** | Up |
| **Problem if** | Flat or down in treatment while the primary metric is up. That would mean we are moving orders around, not creating new ones. |
| **Baseline** | 0.123 (Jan) → 0.100 (Jul) |

## Primary — Product-view-to-successful-order conversion

| | |
|---|---|
| **Measures** | Of the users who looked at a product, how many placed a successful order soon after. |
| **Why it matters** | This is where we lose the most users (53.6% drop at view to cart), and both lists act on it. |
| **Product view** | Any `product_viewed` event after the user was assigned, inside the window, from any source (search, category, Home list, Cart list) |
| **Successful order** | Delivered order placed **within 24 hours after** one of those views |
| **Attribution window** | 24 hours. Quick-commerce orders are same-session or same-day, and the median gap to the next order is 15 days, so a longer window would mostly pick up unrelated orders. |
| **Calculation** | Users with a qualifying order ÷ users with at least one product view (user level) |
| **SQL** | `m2_primary_view_to_order` |
| **Expected direction** | Up. The decision bar is +10% relative. |
| **Problem if** | Not significant after the full planned duration, or down. Also a problem if the product-view rate differs a lot between groups: then the denominator has changed, so check the intent-to-treat version (converted users ÷ all assigned users). |
| **Baseline** | 16.05% |

## Secondary metrics

### Recommendation adoption rate

| | |
|---|---|
| **Measures** | Share of treatment users who added at least one item from a list |
| **Why it matters** | It shows whether people use the feature at all |
| **Calculation** | Users with `add_to_cart` where `source` is `home_rec` or `cart_rec` ÷ users served a list with `status = 'ok'` |
| **SQL** | `m3_recommendation_adoption` |
| **Expected direction** | Higher is better |
| **Problem if** | Below 5%. Users are ignoring the lists, and any lift must be coming from somewhere else. |

### Recommendation click-through rate (CTR)

| | |
|---|---|
| **Measures** | How often a list that was seen gets a click |
| **Why it matters** | Relevance of the ranking |
| **Calculation** | Distinct (request_id, product_id) clicks ÷ distinct request_ids with `recommendation_module_viewed`, per placement. Duplicate events are removed. |
| **SQL** | `m4_recommendation_ctr` |
| **Expected direction** | Higher is better |
| **Problem if** | Below 5% on Home (weak relevance), or falling fast from week 1 to week 2 (novelty) |

### Repeat orders

| | |
|---|---|
| **Measures** | Share of buyers with 2 or more successful orders in the window |
| **Why it matters** | It shows whether the feature builds a habit, not just one order |
| **SQL** | `m5_repeat_orders` |
| **Expected direction** | Up |
| **Problem if** | Down. The feature may be pulling forward orders rather than adding new ones. |

### Orders per buyer

| | |
|---|---|
| **Measures** | Successful orders per user who ordered at least once |
| **SQL** | `m5_repeat_orders` (column `successful_orders_per_buyer`) |
| **Expected direction** | Up or flat |
| **Problem if** | Down |

## Guardrail metrics

### Cancellation rate

| | |
|---|---|
| **Measures** | Orders that were not delivered (cancelled by user or store, or delivery failed) ÷ all orders placed |
| **Why it matters** | One-tap adds could lead to impulse orders that are later cancelled. Cancellations cost money and trust. |
| **SQL** | `m6_cancellation_rate` |
| **Expected direction** | Flat |
| **Problem if** | Treatment more than 1 pt above control with the 95% CI above 0 (rollback condition) |

### Average order value (AOV)

| | |
|---|---|
| **Measures** | Mean `order_value` of successful orders |
| **Why it matters** | Cheap suggested add-ons could pull basket size down, or tiny orders could replace bigger ones. |
| **SQL** | `m7_average_order_value` |
| **Expected direction** | Flat or up |
| **Problem if** | Down by more than 5% with the 95% CI below 0 |

### App latency

| | |
|---|---|
| **Measures** | p95 server time per request, from `api_request_log` (written by API middleware) and `recommendation_requests.latency_ms` |
| **Why it matters** | A slow Home screen loses users before they see anything |
| **SQL** | `m8_app_latency` |
| **Expected direction** | `/api/recommendations` p95 < 150 ms; other endpoints unchanged vs control |
| **Problem if** | p95 > 150 ms (PRD target), or > 300 ms for 30 minutes (rollback) |

## Metric tree

```
Successful orders per MAU (North Star)
├── Active users (MAU)                         – not targeted by this feature
└── Successful orders per active user
    ├── Product view rate                      – Home list can raise it
    ├── View → successful order (PRIMARY)      – Home list (relevance), Cart list (₹99 rescue)
    │   ├── View → cart
    │   ├── Cart → checkout
    │   └── Checkout → successful order        – blocked below ₹99 today
    └── Orders per buyer / repeat orders
Guardrails: cancellation rate · AOV · latency
```
