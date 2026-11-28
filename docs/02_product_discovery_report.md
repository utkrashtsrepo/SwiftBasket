# Phase 2 — Product Discovery Report

**Author:** Neha
**Data:** HISTORICAL-SYNTHETIC. All numbers come from the seed-42 SwiftBasket generator (1 Jan to 7 Aug 2026). They are real results of running SQL on simulated data. They are not results from a real company.
**SQL:** `sql/discovery/01_funnel.sql`, `02_segments.sql`, `03_behaviour.sql`
**Outputs:** `outputs/discovery/*.csv`

---

## 1. Business problem

SwiftBasket gets plenty of users into the app, but few of them leave with a delivered order. Only **10.8%** of new users get a successful order in their first 7 days. Successful orders per monthly active user fell from **0.123 in January to 0.100 in July**.

The question for this phase is: **where in the journey do we lose the most users, and which problem is worth solving first?**

## 2. Definitions used

Earlier work used two different funnel definitions and two different conversion definitions, and they gave different answers. This project uses one set of definitions everywhere.

| Term | Definition |
|---|---|
| Eligible new user | Serviceable city, signup completed, first seen before 1 Aug 2026 (so everyone has 7 full days of data) |
| Product view | A `product_viewed` event. This replaces "restaurant view" from the brief, because SwiftBasket is a grocery app. |
| Successful order | An order with `final_status = 'delivered'` |
| Ordered funnel | A user counts at a step only if they reached it at or after the previous step |
| 7-day conversion | First successful order placed within 7 days of first app open |

## 3. Conversion funnel

### New users, first 7 days (66,813 users)

| Step | Users | Step conversion | Drop-off | Users lost | Overall |
|---|---:|---:|---:|---:|---:|
| App open | 66,813 | – | – | – | 100% |
| Product view | 43,529 | 65.2% | 34.8% | 23,284 | 65.2% |
| Add to cart | 20,207 | **46.4%** | **53.6%** | **23,322** | 30.2% |
| Checkout started | 12,972 | 64.2% | 35.8% | 7,235 | 19.4% |
| Successful order | 7,226 | 55.7% | 44.3% | 5,746 | **10.8%** |

### All sessions, new and returning (161,471 sessions)

| Step | Sessions | Step conversion | Drop-off |
|---|---:|---:|---:|
| App open | 161,471 | – | – |
| Product view | 93,665 | 58.0% | 42.0% |
| Add to cart | 40,402 | **43.1%** | **56.9%** |
| Checkout started | 25,690 | 63.6% | 36.4% |
| Successful order | 13,916 | 54.2% | 45.8% |

**Biggest drop-off:** product view to add to cart. More than half of the people who look at a product do not add anything. It is the largest drop in percentage terms at both user and session level, and the largest loss of users for new users.

**This drop is not new.** View-to-cart was 43.4% before 15 April and 42.9% after. It is a long-standing weakness, not something that broke recently.

**What did change after 15 April** is checkout to successful order: it fell from 55.8% to 53.0%. This matches the earlier handling-fee finding (see `docs/prior_work/`).

## 4. Where checkout really fails

Looking at checkouts by cart value showed something the earlier work did not report.

| Cart value | Checkouts | Share | Order created | Share of all abandoned checkouts |
|---|---:|---:|---:|---:|
| Below ₹99 (the minimum order) | 8,005 | 31.2% | **0%** | **82.7%** |
| ₹99–198 | 5,351 | 20.8% | 81.3% | 6.9% |
| ₹199–398 | 6,107 | 23.8% | 84.3% | 6.1% |
| ₹399+ | 6,227 | 24.2% | 86.6% | 4.3% |

- **About 1 in 3 checkouts is below the ₹99 minimum order, and none of them can be paid.** These carts make up **83% of all abandoned checkouts**.
- Their average cart is ₹52 with 1.3 items. The user is roughly **₹47 short** of being able to order.
- Above ₹99, checkout works reasonably well (81–87% create an order).
- The handling-fee change hurt the ₹199–398 band: abandonment there went from 6.1% to 12.1% after 15 April. Above ₹399 (no handling fee) nothing changed.

**Limitation:** the data does not tell us whether the app showed these users a "minimum order" message. In the simulation, a cart below ₹99 simply cannot reach payment.

## 5. User segments

### New users by segment (7-day conversion)

| Dimension | Highest | Lowest | Spread |
|---|---|---|---|
| Acquisition channel | Organic 12.8% | **Meta Ads 8.1%** | 4.6 pts |
| City | Bengaluru 11.3% | Hyderabad 10.4% | 0.9 pts |
| Platform | iOS 10.8% | Android 10.8% | none |
| Device tier | Mid 10.9% | High 10.7% | none |
| Cohort | Before 15 Apr 11.3% | After 15 Apr 10.4% | 0.9 pts |

Channel is the only dimension that matters much, and the difference shows up mainly at **view to cart** (Meta Ads 40.4% vs Organic 50.8%). City, platform and device tier make almost no difference.

### New vs returning (by orders before the session)

| Order history | Share of sessions | View to cart | Session conversion |
|---|---:|---:|---:|
| 0 prior orders (new) | **92.0%** | 42.3% | 8.3% |
| 1 prior order | 7.4% | 51.4% | 12.7% |
| 2+ prior orders | 0.6% | 52.6% | 13.4% |

Returning users add to cart much more often, but they are only **8% of sessions**. Any feature that only helps returning users reaches very few people.

## 6. Product behaviour

**Discovery.** 38% of sessions never search or browse a category. Of those that do, 35% search and 27% browse. Search returns zero results 5.4% of the time. Search and browse lead to similar view-to-cart rates (about 43%).

**Browsing depth.** Every session has **at most one product view**. Users look at one product and then either add it or leave. They never compare alternatives. This makes the single product they land on very important.

**Category interest is strong and stable.** For users with 3 or more product views, **70% of their views fall in their favourite category**. If views were random we would expect about 14%. This is a strong, usable signal.

**Same-product reordering is almost absent.** Only **1.5%** of repeat orders contain a product the user bought before, but **65%** contain a category they bought before. Users come back to categories, not to specific products. A "buy it again" list would have very little to show.

**View-to-cart is flat across categories** (42–44% for every category). No single category is broken.

**Popularity is spread out.** The top 10% of products get only 12% of views. A plain "most popular" list would not be very different from a random list.

**Repeat orders and retention.**
- 12.3% of buyers order more than once. The median gap to the second order is 15 days.
- Exact-day retention: D1 10.6%, D7 9.2%, D14 7.6%, D30 6.0%.

**Order value.** AOV is about ₹399 (first order ₹397, repeat ₹409). About 64% of delivered orders are below ₹399, so they pay a handling fee.

**Data quality.** 151 product names are shared by more than one product ID (479 products). Any list we show users must remove duplicates by name.

## 7. Key findings

1. The biggest funnel drop is **product view to add to cart (53.6% of new users lost at this step)**. It has been stable all year.
2. The biggest checkout problem is **carts below the ₹99 minimum**: 31% of checkouts and 83% of abandonment.
3. Users show **strong category preference** (70% of views in one category) but **almost no same-product reordering** (1.5%).
4. Users see only **one product per session**, so what we show first matters a lot.
5. **Meta Ads users** convert worst, mainly because of low view-to-cart.
6. Returning users behave better but are only **8% of sessions**.

## 8. Users affected

- **New users** (92% of sessions) who view one product and leave. This group is the core problem.
- **Users with small carts** (below ₹99 and below ₹399), who stop at checkout.
- **Meta Ads users**, the weakest segment at view-to-cart.

## 9. Potential business impact (scenario, not a forecast)

These are simple "what if" numbers to size the opportunity. They are not predictions.

- **Small carts.** In July, 1,250 checkouts were blocked below ₹99. If 20% of them added enough to reach ₹99, and then converted like the ₹99–198 band (81% order created, about 93% delivered), we would gain about **190 extra successful orders per month**. That is roughly **+9%** on the July base of 2,056.
- **View to cart.** In July, 14,342 sessions reached a product view. Each +1 point of view-to-cart adds about 143 carts. At the current cart-to-successful-order rate (about 34%), that is about **49 extra successful orders per month per point**.

## 10. Recommended product opportunity

Help users find a relevant product faster and build a cart that can actually be ordered.

The data supports a solution that:

- uses **category preference** (strong signal) rather than "buy again" (weak signal);
- works for **new users** (92% of sessions), not only returning users;
- helps users with small carts **reach ₹99 and ₹399** in one tap.

Phase 3 compares this against other options using RICE.

## 11. Limitations

- **All data is synthetic.** The generator was designed by a person, and its rules shape these findings. For example, view-to-cart is the same in every category because the generator does not vary it by category.
- **There are no restaurants or cuisines.** Product and category replace restaurant and cuisine.
- **No impression data.** We cannot see what users were shown before they viewed a product.
- **No app latency data** except search response time and payment processing time.
- **One product view per session** limits browsing analysis.
- Historical data cannot tell us how users would react to recommendations. That needs an experiment.
