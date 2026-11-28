# Phase 3 — Feature Ideation and Prioritisation

**Author:** Neha
**Inputs:** `docs/02_product_discovery_report.md`. Reach numbers are July 2026 users from the HISTORICAL-SYNTHETIC data.

---

## 1. Ideas

Each idea is tied to a finding from discovery.

| # | Idea | What it does | Finding it addresses |
|---|---|---|---|
| A | **Smart Product Recommendations** | "Picked for you" on Home, based on the user's favourite categories and what is popular in their city. "Complete your basket" in Cart, suggesting low-cost items that take the cart past ₹99 and ₹399. | Biggest drop is view to cart (53.6%). 70% of views go to one category. 83% of abandoned checkouts are below ₹99. |
| B | **Cart progress bar** | Shows "Add ₹47 more to place your order" and "Add ₹111 more to remove the handling fee". No product suggestions. | Small carts below ₹99 and ₹399 |
| C | **First-order handling-fee waiver** | No handling fee on a user's first order below ₹399 | Fee friction in the ₹199–398 band after 15 April |
| D | **Smart reorder ("Buy again")** | List of products the user bought before | Returning users convert better |
| E | **Better search** | Fix zero-result searches with synonyms and suggestions | 5.4% of searches return nothing |

## 2. RICE scoring

**Scales used:**
- **Reach:** users per month who would see the feature (July data).
- **Impact:** 3 = massive, 2 = high, 1 = medium, 0.5 = low, 0.25 = minimal.
- **Confidence:** how sure we are about reach and impact.
- **Effort:** person-weeks for product, design, engineering and analytics.

| # | Idea | Reach / month | Impact | Confidence | Effort (pw) | RICE score | Reach × Impact × Confidence |
|---|---|---:|---:|---:|---:|---:|---:|
| B | Cart progress bar | 4,267 | 1 | 60% | 1 | **2,560** | 2,560 |
| A | Smart Product Recommendations | 17,137 | 1 | 50% | 6 | 1,428 | **8,569** |
| C | First-order fee waiver | 2,780 | 1 | 50% | 2 | 695 | 1,390 |
| E | Better search | 539 | 1 | 60% | 3 | 108 | 323 |
| D | Smart reorder | 1,633 | 0.5 | 30% | 3 | 82 | 245 |

### Why each score

**A. Smart Recommendations**
- *Reach 17,137:* every active, serviceable, signed-up user sees the Home screen.
- *Impact 1:* it works on the two largest losses: view to cart, and carts stuck below ₹99.
- *Confidence 50%:* the category signal is strong (70% vs 14% by chance). We do not know how users will react to the list itself, which is why it needs an experiment.
- *Effort 6:* new API, ranking logic, two UI placements, event tracking, feature flag and experiment set-up.

**B. Cart progress bar**
- *Reach 4,267:* users who viewed a cart below ₹399 in July.
- *Impact 1:* it tells users the gap, but they still have to go and find an item themselves.
- *Confidence 60%:* this is a common, well-understood pattern. The fix is simple.
- *Effort 1:* front-end only. The thresholds are already known.

**C. Fee waiver**
- *Reach 2,780:* users with a checkout below ₹399.
- *Confidence 50%:* the earlier fee-transparency test was inconclusive (p = 0.73), and a waiver has not been tested.
- It also costs about ₹19 of margin on every qualifying order. RICE does not show that cost.

**D. Smart reorder**
- Only 1.5% of repeat orders contain a product bought before. There is little to reorder.
- Returning users are only 8% of sessions.

**E. Better search**
- Real but small. Only 539 users a month hit a zero-result search.

## 3. Decision

**Ship B as a quick win for everyone. Build and test A as the main feature, on top of B.**

### Why not just pick the highest RICE score?

The RICE score divides by effort, so it rewards cheap work. B has the best score because it costs one week. But B has a ceiling: it only reaches users who already have a small cart, and it does nothing about the biggest drop (view to cart). A's expected value before effort (Reach × Impact × Confidence) is more than three times B's: 8,569 vs 2,560.

The two ideas also fit together. B tells the user how much more they need. A gives them a one-tap way to add it.

### Why ship B first, outside the experiment?

If B shipped only to the treatment group, we could not tell whether any lift came from the bar or from the recommendations. So B ships to everyone first. Both experiment groups then have the bar, and the experiment measures only what the recommendations add.

### Why not C (fee waiver)?

It may help, but it spends margin on every order it touches, and the earlier evidence on fees was weak. It is a pricing decision more than a product feature. It should be its own experiment, run after we know whether A and B fix the small-cart problem for free.

## 4. The chosen feature: Smart Product Recommendations

**Why this feature?**
It targets the largest drop in the funnel and the largest source of checkout failure at the same time, using the strongest signal in our data (category preference).

**Which user problem does it solve?**
"I opened the app, looked at one thing, and it was not quite what I wanted, so I left." And: "My cart is ₹52 and I can't check out."

**Who are the target users?**
- New users (92% of sessions). They have no history, so they get city-popular items within the categories they have browsed.
- Returning users. They get items from their favourite categories.
- Anyone with a cart below ₹99 or ₹399.
- Meta Ads users get the most benefit if relevance is the issue, since their view-to-cart is the lowest.

**Which business metric should improve?**
- Primary: product-view-to-successful-order conversion.
- North Star: successful orders per monthly active user.
- Supporting: view-to-cart rate, share of checkouts below ₹99.

**Why is it a better priority than the alternatives?**
It has the largest expected impact, it works for new users, it reuses the strongest data signal, and its cost is limited to engineering time. It does not give away margin the way a fee waiver would.

## 5. What we are not doing, and why

- **No "frequently bought together".** In the data, extra cart items are random, so co-purchase patterns would be noise.
- **No machine learning model.** The data has one product view per session and very little order history per user. A transparent rule-based ranking is honest and easy to explain. An ML model can come later, once the app collects impression and click data.
- **No "buy again" row.** Same-product reorders are 1.5% of repeat orders.
