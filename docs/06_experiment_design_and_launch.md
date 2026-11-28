# Phase 6 — Experiment Design and Launch Plan

**Author:** Neha
**Experiment:** `smart_recs_v1`
**Feature flag:** `smart_recommendations`
**Baselines:** HISTORICAL-SYNTHETIC data, 18–31 Jul 2026 (`sql/experiment/00_baseline.sql`, `experimentation/power_analysis.py`)

---

## 1. Hypothesis

If we show users relevant products on Home and one-tap items in Cart that help them reach ₹99 and ₹399, then **more users who view a product will place a successful order**, because they find something they want faster and fewer carts get stuck below the minimum.

## 2. Groups

| Group | What users see |
|---|---|
| **Control** | The app as it is today, including the cart progress bar. No recommendation lists. |
| **Treatment** | Same app plus "Picked for you" on Home and "Complete your basket" in Cart. |

The cart progress bar ships to everyone before the test (see `docs/03`). The test therefore measures only what the lists add.

## 3. Who is in the test

**Eligible**
- Users in a serviceable city.
- Users who have completed signup.

**Not eligible (never assigned)**
- Users outside serviceable areas.
- Users who have not finished signup.

**Excluded from the readout**
- Internal staff accounts (`users.is_internal = true`). They can see the feature during internal testing, but they never count in results.

## 4. Assignment

- **Unit:** user (not session or device). The same person sees the same experience everywhere.
- **Method:** `sha256(experiment_id : salt : user_id)` gives a stable bucket from 0 to 99. One salt decides enrollment and a separate salt decides the group, so the two are independent.
- **Split:** 50% control, 50% treatment.
- **Persistence:** the first assignment is saved in `experiment_assignments` (one row per user per experiment, enforced by a unique key). Later visits always reuse the saved group, even if the split percentage changes. Tested in `tests/test_assignment.py` and `tests/test_api.py`.
- **When:** at the user's first session after the test starts.
- **Exposure:** logged once per user, for both groups, the first time they reach Home or Cart (the screens where the two groups differ).
- **Analysis:** intent-to-treat. Every assigned user counts in their assigned group, whether or not they saw or used the list.

## 5. Is 14 days enough?

**Primary metric baseline:** 16.05% of users who view a product place a successful order within 24 hours (18–31 Jul). The previous two weeks gave 16.02%, so the baseline is stable.

**Traffic:** 5,706 eligible users viewed a product in a 14-day window, which gives **about 2,850 per group**.

**Settings:** two-sided test, significance level α = 0.05, power = 80%.

| Smallest lift we want to detect (relative) | Absolute | Users per group | Days needed (estimate) |
|---|---:|---:|---:|
| 5% | 0.80 pts | 33,495 | ~193 |
| **10% (decision bar)** | **1.61 pts** | **8,536** | **~48** |
| 15% | 2.41 pts | 3,865 | ~21 |
| 20% | 3.21 pts | 2,214 | ~11 |

**With 14 days we can only reliably detect a lift of about 17.5% or more** (2.8 points). A smaller real effect would probably look like "no significant difference".

**What we decided**
- The smallest lift worth shipping (the decision bar) is **10% relative**. That needs about **7 weeks** at current traffic.
- We still run the **14-day readout** as planned. It serves as a safety check on the guardrails and a first look at the effect.
- We decide at day 14 only if the result is clearly positive (lower confidence limit above zero) or clearly harmful (a guardrail breached). Otherwise we **extend the test** to the full 7 weeks rather than ship or kill on a weak signal.
- We do not stop early because a daily chart looks good. Peeking raises the false-positive rate.

## 6. Metrics

Full definitions and SQL are in `docs/07_metrics_framework.md`.

- **North Star:** successful orders per monthly active user.
- **Primary:** product-view-to-successful-order conversion (24-hour attribution).
- **Secondary:** recommendation adoption, click-through rate, repeat orders, orders per buyer.
- **Guardrails:** cancellation rate, average order value, API latency.

## 7. Feature flag

One row in `feature_flags`, key `smart_recommendations`.

| Field | Meaning |
|---|---|
| `is_enabled` | Kill switch. Off = everyone sees control on their next request. Saved assignments are kept, so the analysis stays intent-to-treat. |
| `audience` | `internal` (staff only) or `all` |
| `enrollment_percent` | Share of eligible users who enter the test (0–100) |
| `treatment_percent` | Share of enrolled users who get treatment (50 for the test) |
| `updated_by`, `updated_at` | Audit trail |

It is changed from the admin page (`/admin`) or `PUT /api/admin/flags/smart_recommendations`. No deploy is needed.

## 8. Launch plan

| Stage | Flag settings | Length | Go to next stage if |
|---|---|---|---|
| 1. Internal testing | audience = internal, enrollment 100%, treatment 100% | 3 days | All events fire (checked with `sql/experiment/02_quality_checks.sql`); no errors; p95 latency < 150 ms |
| 2. Small beta | audience = all, enrollment 5%, treatment 50% | 3 days | Error rate < 0.5%; no SRM; no tracking errors |
| 3. Controlled experiment | enrollment 100%, treatment 50% | 14 days (extend to ~7 weeks if not clear) | See section 5 |
| 4. Monitoring | Daily dashboard: primary, guardrails, data quality | During stage 3 | No rollback condition met |
| 5. Gradual rollout | treatment 75%, then 90% (keep a 10% holdout) | 1 week per step | Guardrails stay within limits |
| 6. Full rollout or rollback | treatment 100%, or kill switch | – | Decision memo |

Beta users stay in their group when the test widens, because assignment is saved. Beta days are excluded from the readout window.

## 9. Rollback conditions

Turn the kill switch off immediately if any of these happen:

| Condition | Threshold |
|---|---|
| API errors on `/api/recommendations` | > 2% of requests for 30 minutes |
| Latency | p95 of `/api/recommendations` > 300 ms for 30 minutes, or Home p95 up > 20% vs control |
| Cancellation rate | Treatment higher than control by > 1 pt, with the 95% CI above 0 |
| Average order value | Treatment lower than control by > 5%, with the 95% CI below 0 |
| Data quality | SRM p < 0.001, or control users receiving recommendation lists |

## 10. Risks to the experiment itself

| Risk | How we handle it |
|---|---|
| **Selection bias in the primary metric.** The lists can make more people view a product, which changes who is in the denominator. | Also report an intent-to-treat version (converted users ÷ all assigned users) and compare product-view rates between groups. |
| **Novelty effect** | Compare week 1 with week 2. |
| **Peeking** | Fixed readout day; no early stop on the primary metric. |
| **Interference from other tests** | No other test on Home or Cart during the window. |
| **Too little data for guardrails** | Guardrails are judged by confidence intervals, not just p-values. A wide interval means "not proven safe" and is a reason to keep a holdout. |
