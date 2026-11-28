# PRD — Smart Product Recommendations

| | |
|---|---|
| **Author / PM** | Neha |
| **Status** | Approved for build |
| **Version** | 1.0 |
| **Feature flag** | `smart_recommendations` |
| **Experiment** | `smart_recs_v1` |
| **Related docs** | Discovery report (`docs/02`), prioritisation (`docs/03`), experiment design (`docs/06`), metrics (`docs/07`), engineering tasks (`docs/prd/engineering_tasks.md`) |

---

## 1. Product overview

Smart Product Recommendations adds two small, personalised product lists to the SwiftBasket app:

- **"Picked for you"** on the Home screen. It shows 8 products from the categories the user likes most, plus items that are popular in their city.
- **"Complete your basket"** in the Cart. It shows up to 6 products that help the user reach the ₹99 minimum order or the ₹399 free-handling threshold, usually in one tap.

The ranking uses simple, visible rules. It is **not** a machine learning model. Every item shows a short reason, such as "Because you like Snacks" or "Takes you past ₹99".

## 2. Problem statement

New users open SwiftBasket, look at one product and leave. **53.6% of new users who view a product never add anything to their cart.** This is the largest drop in the funnel, and it has not improved all year.

Users who do build a cart often build a very small one. **31% of checkouts are below the ₹99 minimum order and cannot be paid.** These account for **83% of all abandoned checkouts**.

We do not help users find the next relevant product, and we do not help them build a cart that can actually be ordered.

## 3. Background and research

All figures come from the HISTORICAL-SYNTHETIC dataset (seed 42, Jan–Aug 2026). See `docs/02_product_discovery_report.md`.

- New-user 7-day conversion: 10.8%. Successful orders per MAU fell from 0.123 (Jan) to 0.100 (Jul).
- Users see **only one product per session**. The first product they see matters a lot.
- **70%** of a user's product views fall in their favourite category (14% expected by chance). This is the signal we build on.
- **Only 1.5%** of repeat orders contain a product bought before, so "buy again" is not useful.
- Returning users are only **8%** of sessions. The feature must work for brand-new users.
- The average blocked cart is **₹52**. It is about ₹47 short of the minimum.
- Meta Ads users have the lowest view-to-cart rate (40.4% vs 50.8% for organic).

## 4. User personas

**Priya, first-time user (most common).** Installed the app from an Instagram ad. Looks at one snack, isn't sure, and closes the app. She has no order history. She needs to see something relevant quickly.

**Arjun, small-basket shopper.** Wants a ₹20 packet of chips and a ₹30 bottle of water. His cart is ₹50 and he can't check out. He doesn't know what else to add. He needs an easy way to reach ₹99.

**Meera, returning user.** Has ordered dairy and breakfast items twice. Comes back every two weeks. She wants her usual categories to be easy to reach, plus something new now and then.

## 5. Target audience

- **In scope:** users in a serviceable city who have completed signup. This includes new users (no orders) and returning users.
- **Out of scope:** users outside serviceable areas, and users who haven't finished signup.

## 6. Product goals

| Goal | Measure | Target |
|---|---|---|
| More users who view a product go on to order | Product-view-to-successful-order conversion | Relative lift of at least 10% (the smallest lift worth shipping; see `docs/06`) |
| Fewer carts stuck below the minimum | Share of checkouts below ₹99 | Down |
| More successful orders per active user | Successful orders per MAU (North Star) | Up |
| No harm to order quality or the app | Cancellation rate, AOV, API latency | Within guardrail limits (section 22) |

## 7. Non-goals

- No machine learning model in v1.
- No "frequently bought together" (co-purchase data is random in our dataset).
- No "buy again" list (same-product reorders are 1.5%).
- No discounts or fee waivers. Pricing is a separate decision.
- No change to search ranking or category pages.
- No push notifications or email.

## 8. User stories

1. As a **new user**, I want to see products related to what I just browsed, so I can find something I want without searching again.
2. As a **user with no history**, I want to see what is popular in my city, so I have a sensible place to start.
3. As a **user with a small cart**, I want to know how much more I need to add and get suggestions that fit, so I can place my order.
4. As a **user with a cart under ₹399**, I want to see how to avoid the handling fee, so I pay less per item.
5. As a **user**, I want to know why something is recommended, so I can trust the list.
6. As a **user**, I want to add a recommended item in one tap, so I don't have to leave the screen.
7. As a **PM**, I want every list we show to be logged, so I can measure what users saw and clicked.
8. As an **on-call engineer**, I want a kill switch, so I can turn the feature off instantly without a deploy.

## 9. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | Show a "Picked for you" list of up to 8 products on Home for users in the treatment group. | P0 |
| FR-2 | Show a "Complete your basket" list of up to 6 products in Cart for users in the treatment group. | P0 |
| FR-3 | Every item shows: name, price, a reason label and an "Add" button. | P0 |
| FR-4 | "Add" puts the item in the cart without leaving the screen, and logs `add_to_cart` with `source = recommendation`. | P0 |
| FR-5 | Tapping the item opens the product page and logs `recommendation_clicked`. | P0 |
| FR-6 | Never recommend inactive products, products already in the cart, or two products with the same name. | P0 |
| FR-7 | Rank by the rules in section 13. | P0 |
| FR-8 | Users in the control group see the app as it was. They get no list and no empty space where the list would be. | P0 |
| FR-9 | Assign each eligible user to control or treatment once, and keep that assignment for all later visits. | P0 |
| FR-10 | Log every recommendation response, including empty and failed ones, to `recommendation_requests`. | P0 |
| FR-11 | An admin can turn the feature off with one switch. Treatment users then see the control experience on their next request. | P0 |
| FR-12 | The cart progress bar ("Add ₹X more…") is shown to **all** users, in both groups (shipped separately, see `docs/03`). | P0 |
| FR-13 | The checkout button is disabled below ₹99 and the server also rejects such orders. | P0 |

## 10. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | `GET /api/recommendations` server time: p95 under 150 ms, p99 under 300 ms. |
| NFR-2 | If the recommendation call fails or times out (1.5 s client timeout), the rest of the page still works. |
| NFR-3 | The assignment is deterministic: the same user and experiment always give the same group. |
| NFR-4 | No new personal data is collected. Only existing user IDs, product IDs and events are used. |
| NFR-5 | Every recommendation and click can be traced back to one `request_id`. |
| NFR-6 | Turning the feature off needs no deploy and takes effect on the next request. |
| NFR-7 | The ranking rules are documented and easy to explain to a non-engineer. |

## 11. User journey

**Treatment user**
1. Opens the app. Home loads with "Picked for you" under the search bar.
2. Sees "Because you like Snacks" on a packet of namkeen and taps "Add".
3. Opens Cart. The progress bar says "Add ₹38 more to place your order".
4. "Complete your basket" shows a ₹45 juice tagged "Takes you past ₹99". Taps "Add".
5. The bar now says "Add ₹316 more to remove the ₹19 handling fee". The checkout button is enabled.
6. Places the order.

**Control user**
Same journey without the two lists. They still see the progress bar and must find extra items through search or categories.

## 12. Proposed UI placement

```
HOME (treatment)                     CART (treatment)
┌──────────────────────────┐         ┌──────────────────────────┐
│ SwiftBasket · Pune       │         │ Your cart                │
│ [ Search products...   ] │         │ Masala Chips 52 g   ₹20  │
│                          │         │ Water 1 L           ₹30  │
│ Picked for you           │         │──────────────────────────│
│ ┌────┐┌────┐┌────┐┌────┐ │         │ ▓▓▓▓▓░░░░ Add ₹49 more   │
│ │item││item││item││item│ │ ◀ scroll│ to place your order      │
│ └────┘└────┘└────┘└────┘ │         │──────────────────────────│
│ Because you like Snacks  │         │ Complete your basket     │
│                          │         │ [Juice ₹55 · Add]        │
│ Shop by category         │         │ Takes you past ₹99       │
│ [Snacks] [Dairy] [...]   │         │──────────────────────────│
└──────────────────────────┘         │ Subtotal / fees / total  │
                                     │ [ Place order ] disabled │
                                     └──────────────────────────┘
```

- Home: directly under the search bar, above categories. It is a horizontal scrolling row of cards.
- Cart: between the progress bar and the bill summary.
- **Loading:** grey placeholder cards in the same size, so the page doesn't jump.
- **Empty:** the section is hidden completely.
- **Error:** one line, "Suggestions are unavailable right now", with a Retry link. The rest of the page works.

## 13. Recommendation logic (`rules-v1`)

Simple, transparent rules. No model is trained.

**Inputs**
- The user's product views (weight 1), add-to-carts (weight 2) and ordered items (weight 3), using their most recent 100 actions.
- Popularity: units sold in the most recent 5,000 successful order lines (about 5 weeks at July volume). The raw score is city units + 0.5 × national units, so products with few city sales still get a fair score.
- Both windows count recent actions, not calendar days. The historical data ends on 7 Aug 2026, but the app runs today, so a "last 30 days" window would be empty.

**Step 1 — Category preference.** Add up the weighted actions per category. The user's top 2 categories are their "preferred categories". A user with no history has none (cold start).

**Step 2 — Candidates.** All active products, excluding items already in the cart. Keep one product per name (the most popular one).

**Step 3 — Score.**
```
score = 0.6 × category_match + 0.4 × popularity_percentile
category_match = 1.0 for the top category, 0.7 for the second, 0 otherwise
```

**Step 4a — Home list (8 items).**
- Up to 6 items from preferred categories, alternating between the two.
- Fill the rest with city-popular items from other categories, at most 2 per category, for variety.
- Cold start: all 8 slots are city-popular items, at most 2 per category.
- Reason labels: "Because you like {category}" or "Popular in {city}".

**Step 4b — Cart list (6 items).**
- Gap = ₹99 minus subtotal if under ₹99; otherwise ₹399 minus subtotal if under ₹399; otherwise no gap.
- With a gap, add a bonus of +0.5 if the price is between the gap and the gap + ₹60 (one tap closes the gap), and +0.2 if the price is below the gap (gets closer).
- Reason labels: "Takes you past ₹99", "Removes the handling fee" or "Because you like {category}".
- With no gap, rank by the normal score and use "Popular in {city}" or "Because you like {category}".

**Step 5 — Log** the request with its `request_id`, variant, items, ranks, reasons, scores, status and latency.

## 14. Technical dependencies

- PostgreSQL with the SwiftBasket schema and `sql/schema/10_app_extensions.sql` (sequences, flags, recommendation log, API log).
- The `events` table, with an index on `(user_id, event_timestamp)` for the preference lookup.
- `orders`, `order_items`, `products` and `stores` for popularity.
- FastAPI backend and React front end (`app/`).
- The cart progress bar (FR-12) must ship before the experiment starts.

## 15. API requirements

| Method & path | Purpose |
|---|---|
| `POST /api/sessions` | Start a session for a user. Returns `session_id`, store, city and the experiment group. Creates the assignment the first time. |
| `GET /api/recommendations?user_id=&session_id=&placement=home\|cart&cart=<id:qty,...>` | Returns the list for treatment users, or `{"enabled": false}` for control or when the flag is off. |
| `POST /api/events` | Logs UI events (module viewed, clicked, cart viewed). |
| `POST /api/cart/add` | Logs `add_to_cart` with `source`. |
| `POST /api/checkout` | Validates the minimum order, applies fees, creates the checkout, payment, order, items and events. |
| `GET/PUT /api/admin/flags/smart_recommendations` | Reads or changes the kill switch, audience and split. |

**Recommendation response**
```json
{
  "enabled": true,
  "request_id": "b6c1…",
  "variant": "treatment",
  "placement": "cart",
  "status": "ok",
  "title": "Complete your basket",
  "message": "Add ₹47 more to place your order",
  "items": [
    {"product_id": 412, "name": "DailyDrop Toned Milk 1 L", "category": "Dairy and breakfast",
     "price": 56.0, "rank": 1, "reason": "Takes you past ₹99", "score": 1.38}
  ]
}
```

## 16. Database requirements

- **`feature_flags`**: `flag_key`, `is_enabled` (kill switch), `audience` (internal/all), `enrollment_percent`, `treatment_percent`, `experiment_id`, `updated_at`, `updated_by`.
- **`recommendation_requests`**: `request_id`, `user_id`, `session_id`, `experiment_id`, `variant`, `placement`, `strategy_version`, `status` (ok/empty/error), `items` (JSON), `latency_ms`, `served_at`.
- **`api_request_log`**: method, path, status code, latency, user, variant, time.
- **`users.is_internal`**: marks staff test accounts.
- **Sequences** on all existing ID columns, so the app can insert rows above the historical IDs.
- **`experiment_assignments`**: reused as is. A new `experiment_id = 'smart_recs_v1'`. The unique key `(experiment_id, user_id)` guarantees one assignment per user.

No existing column or row is changed or deleted.

## 17. Event tracking specification

All events go into the existing `events` table. Properties go into `event_properties` (JSON).

| Event | When | Key properties |
|---|---|---|
| `experiment_exposure` | First Home view after assignment, **both groups** | `experiment_id`, `variant` |
| `home_view` | Home screen shown | – |
| `recommendation_module_viewed` | List rendered with at least 1 item | `request_id`, `placement`, `item_count`, `product_ids` |
| `recommendation_clicked` | Item card tapped | `request_id`, `placement`, `product_id`, `rank` |
| `product_viewed` | Product page opened | `source` = home_rec / cart_rec / search / category |
| `add_to_cart` | Item added | `source`, `request_id` (if from a list), `quantity`, `unit_price` |
| `cart_viewed` | Cart opened | `subtotal`, `item_count`, `gap_to_minimum`, `gap_to_free_handling` |
| `checkout_started`, `fee_breakdown_viewed`, `payment_attempted`, `payment_succeeded`, `order_placed` | Same as today | Same as today |

Rule: **every recommendation event carries `request_id`**, so clicks and adds join back to exactly what was shown.

## 18. Edge cases

| Case | Behaviour |
|---|---|
| Brand-new user, no history | City-popular items, at most 2 per category |
| User history in only 1 category | One preferred category; the rest is filled with city-popular items |
| All candidates already in the cart | Status `empty`; the section is hidden |
| Cart ≥ ₹399 | No gap message; normal ranking |
| Cart is empty | Cart list hidden; progress bar shows "Add ₹99 to place your order" |
| Product becomes inactive | Excluded at request time |
| Duplicate product names | One kept per name |
| Recommendation API error or timeout | Error state on screen; logged with status `error`; the rest of the page works |
| Flag turned off mid-session | Next request returns `enabled: false`; the list disappears |
| User not eligible (not serviceable or no signup) | No assignment; control experience |
| Internal users when audience = internal | Only they are enrolled |
| Same user on two devices | Same assignment (keyed by user ID) |

## 19. Acceptance criteria

- **AC-1** Given a treatment user, when Home loads, a list of 1–8 items appears with a reason on each.
- **AC-2** Given a control user, when Home loads, no list appears and the layout matches the old Home.
- **AC-3** Given a cart of ₹52, when Cart loads for a treatment user, the message is "Add ₹47 more to place your order" and at least one item priced ₹47–107 appears if one exists.
- **AC-4** Given a cart of ₹250, the message mentions removing the handling fee.
- **AC-5** No list ever contains an inactive product, an item already in the cart, or two items with the same name.
- **AC-6** The same user gets the same group on every visit, even after the split percentage changes.
- **AC-7** With the flag off, `GET /api/recommendations` returns `enabled: false` for everyone.
- **AC-8** Every list served, including empty and failed ones, creates one row in `recommendation_requests`.
- **AC-9** Every click and add from a list stores the matching `request_id`.
- **AC-10** If the API returns an error, the Home and Cart pages still work, and the error state is shown.
- **AC-11** The checkout button is disabled below ₹99, and `POST /api/checkout` returns 400 below ₹99.
- **AC-12** p95 server latency for recommendations stays below 150 ms in the load check.

## 20. Risks and mitigation

| Risk | Mitigation |
|---|---|
| Lists feel random to new users (no history) | City popularity fallback; diversity cap; reason labels |
| Cart suggestions push users to add things they don't need, raising cancellations | Cancellation rate is a guardrail; suggestions are relevance-weighted, not price-only |
| Suggestions pull AOV down (cheap add-ons) | AOV is a guardrail |
| Slower Home load | 150 ms p95 budget; popularity cached in memory; the list loads after the page |
| The experiment can't detect a small effect in 14 days | Power analysis in `docs/06`; extend the test if needed |
| Novelty effect | Look at the daily trend and at week 1 vs week 2 |
| Popularity loop (popular items get more popular) | 30-day window; diversity cap; review the item mix each week |
| Data is synthetic | All results are labelled; no claim of real-world impact |

## 21. Launch strategy

1. **Internal** (`audience = internal`): staff test accounts only, 3 days. Check events, logs and latency.
2. **Beta**: 5% enrollment, 3 days. Watch error rate and latency.
3. **Controlled experiment**: 100% of eligible users enrolled, 50/50 split, 14 days (see `docs/06`).
4. **Decision**: ship, ramp up, iterate, extend or roll back (see `docs/decision_memo/`).
5. **Gradual rollout**: treatment share 50% → 75% → 100%, with guardrails checked at each step.

Rollback: switch `is_enabled` off. It takes effect on the next request.

## 22. Success metrics

Full definitions and SQL are in `docs/07_metrics_framework.md`.

| Type | Metric | Expected direction | Problem if |
|---|---|---|---|
| North Star | Successful orders per MAU | Up | Down vs control |
| Primary | Product-view-to-successful-order conversion (24-hour attribution) | Up | Not significant, or down |
| Secondary | Recommendation click-through rate | – | Below 5% (list not relevant) |
| Secondary | Recommendation adoption (share of treatment users who add from a list) | – | Below 5% |
| Secondary | Repeat orders | Up | Down |
| Secondary | Orders per user | Up | Down |
| Guardrail | Cancellation rate | Flat | Up by more than 1 pt |
| Guardrail | AOV | Flat or up | Down by more than 5% |
| Guardrail | API latency p95 (`/api/recommendations`) | Below 150 ms | Above 150 ms |
