# Product Decision Memo — Smart Product Recommendations

| | |
|---|---|
| **From** | Neha, Product Manager |
| **To** | Head of Product, Engineering Lead, Growth, Finance |
| **Experiment** | `smart_recs_v1`, 14 days (8–21 Aug 2026) |
| **Decision** | **Gradually increase the rollout.** Do not ship to 100% yet. |

> **Important.** The experiment results below come from a **simulation** with assumed effect sizes (`experimentation/simulation_assumptions.yaml`). This memo shows the decision I would make if these were the real results, and the reasoning behind it. In a real setting, the first step is to run the real experiment.

---

## 1. The decision in one paragraph

Move treatment from 50% to 75% for one week, then to 90%. Keep a **10% holdout for 4 more weeks** before going to 100%. The feature clearly lifted the primary metric and the North Star, with no sign of tracking or assignment problems. But two guardrails (cancellations and order value) are **not yet proven safe**: their confidence intervals still include the harm thresholds. A gradual ramp with a holdout gets most of the benefit now, while we collect enough orders to rule out the harm.

## 2. Options considered

| Option | Verdict | Why |
|---|---|---|
| 1. Ship to all eligible users | Not yet | The primary metric is clear. But with 510 vs 647 orders, the cancellation interval (−2.0 to +2.9 pts) still includes our +1 pt limit. AOV (−₹39 to +₹25) still includes −5%. Shipping to 100% would remove the comparison we need to settle this. |
| **2. Gradually increase rollout** | **Chosen** | Captures most of the benefit, keeps a control group to measure guardrails, and can be rolled back with one switch. |
| 3. Iterate on the feature | In parallel | The Cart list and referral users need work (section 6), but nothing here blocks the rollout. |
| 4. Extend the experiment at 50/50 | Not needed for the primary metric | The lower confidence limit (+8.1%) is above zero, and the observed lift (+21.4%) is above the 14-day detectable size (~17.5%). Extending at 50/50 would give up benefit with no gain in clarity on the primary metric. The holdout in option 2 covers the guardrails. |
| 5. Roll back | No | No guardrail was breached and the quality checks passed. |

## 3. Evidence

### North Star

Successful orders per active user: **0.106 → 0.138 (+30.0%, p < 0.0001)**.

### Primary metric

View-to-successful-order conversion (24h): **16.44% → 19.96%**
- **+3.52 pts** (95% CI +1.54 to +5.50); **+21.4%** relative (+8.1% to +34.7%); p = 0.0005
- This clears the +10% decision bar on the point estimate. The lower limit (+8.1%) is just below the bar. So the lift is real, but it could be smaller than it looks.

### Is the primary lift a denominator effect?

The Home list made more users view a product (62.8% → 65.9%). The intent-to-treat check, which counts every assigned user, shows **+27.5%** (p < 0.0001). The lift does not come from who was counted.

### Secondary metrics

| Metric | Result | Note |
|---|---|---|
| Recommendation adoption | 8.0% of treatment users | Above the 5% bar |
| Home click-through | 6.8% | Above the 5% bar |
| Repeat buyers, orders per buyer | No change | Not modelled in the simulation, so no conclusion |

### Guardrails

| Guardrail | Result | Status |
|---|---|---|
| Cancellation | +0.44 pts (−2.02 to +2.89) | Not breached, not ruled out |
| AOV | −₹7.4 (−₹39 to +₹25) | Not breached, not ruled out |
| Latency | p95 12.8 ms for recommendations; other calls unchanged | Pass |

### Statistical confidence

- No SRM (p = 0.17).
- Pre-test balance passed.
- The no-effect (A/A) run of the same pipeline found nothing.
- The analysis recovered the number of orders the simulation injected.

### Segments

The lift appears for both new users (+3.3 pts) and returning users (+3.8 pts), and for Meta Ads (+4.4 pts), our weakest channel. Referral is the only negative segment (−2.2 pts, CI −7.9 to +3.5). That is not significant, but we should watch it.

### Engineering

- Ranking takes ~1–2 ms with caching; the endpoint p95 is about 6 ms locally.
- Every list is logged with a `request_id`.
- The kill switch works without a deploy.
- The main operational risk is the popularity cache going stale, which is low impact.

## 4. What worked

- Helping users past the **₹99 minimum**. In the simulation, the Cart list rescued 82 blocked checkouts into orders. This is the single biggest source of the lift. It also matches the discovery finding that 83% of abandoned checkouts were below ₹99.
- **Category-based picks for new users.** The lift was as large for new users as for returning ones, even though new users have little history.
- **Measurement design.** The `request_id` on every event made duplicates and missing events easy to find and remove.

## 5. What did not work, or is not proven

- **Guardrails are under-powered.** 14 days gives only about 500–650 orders per group. That is too few to rule out a 1 pt cancellation increase.
- **Novelty.** The relative lift fell from +25% in week 1 to +20% in week 2. Is the effect settling or still falling? We don't know yet.
- **Cart list clicks were not measured** in the simulation. Users added items directly, so we cannot judge Cart relevance separately.
- **The result depends on the assumptions.** With effects at a quarter of the assumed size, the 14-day test shows nothing (−0.1%, p = 0.99).

## 6. Business impact (estimate, simulation-based)

- **+0.032 successful orders per active user per 14 days.**
- At July scale (~20,500 MAU, all eligible), that is roughly **+1,400 successful orders per month, or +68%**. This is almost certainly too high to expect in reality. It is the simulation's assumptions talking.
- A more cautious planning number uses the **lower confidence limit** of the primary metric (+8.1%). Applied to July's 2,056 successful orders, that gives about **+165 orders per month**. I would use this number for planning.
- Cost: no discounts or fee waivers. The cost is engineering time (about 6 person-weeks) plus a small increase in Home API calls.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Cancellations rise as more users get one-tap add-ons | 10% holdout for 4 weeks; rollback if +1 pt with CI above 0 |
| AOV falls because suggestions are cheap | Holdout; review the price mix of suggested items weekly |
| Novelty fades and the lift shrinks | Track week-over-week lift in the holdout comparison |
| Popularity feedback loop | Volume window and diversity cap are already in place; review the item mix monthly |
| Real users differ from the simulation | Run the real experiment before committing roadmap capacity based on these numbers |

## 8. Next steps

| When | Action | Owner |
|---|---|---|
| Week 1 | Treatment 75% (`treatment_percent = 75`). Existing users keep their group. | PM + Eng |
| Week 2 | Treatment 90%, holdout 10% | PM + Eng |
| Weeks 2–5 | Holdout readout on cancellations, AOV, retention and repeat orders. Ship to 100% only if guardrails are clear. | PM + Analytics |
| Weeks 1–4 | Iterate: track Cart list clicks separately; test a Cart list for carts just above ₹399; look into referral users. | PM + Design |
| Later | Use the logged impressions and clicks to train a learned ranking, then A/B test it against `rules-v1`. | Data Science |
