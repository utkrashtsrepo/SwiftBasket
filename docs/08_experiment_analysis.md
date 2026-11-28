# Phase 8 — 14-Day Experiment Analysis

**Author:** Neha
**Experiment:** `smart_recs_v1`, 8–21 Aug 2026
**SQL:** `sql/experiment/01_readout.sql`, `sql/experiment/02_quality_checks.sql`, `sql/metrics/01_metrics.sql`
**Code:** `experimentation/simulate_experiment.py`, `experimentation/analyze_experiment.py`
**Outputs:** `outputs/experiment/<schema>/` (results, segments, daily, summary) and `outputs/experiment/sensitivity.csv`

---

## 0. What kind of data this is

The repositories had no real experiment, so this phase uses a **clearly labelled simulation**. Three kinds of data appear in this project and are never mixed:

| Label | Where | What it is | What it can prove |
|---|---|---|---|
| **HISTORICAL-SYNTHETIC** | `public` schema, rows from the generator | Seed-42 generator output, Jan–Aug 2026 | Baselines and discovery findings, inside the simulation |
| **SIMULATED-EXPERIMENT** | `sim`, `sim_pessimistic`, `sim_null` schemas | 14 days of replayed traffic with **assumed** treatment effects | That the analysis pipeline works, and what we would conclude *if* users behaved as assumed |
| **APP-GENERATED** | `public` schema, sessions with `app_version = 'web-1.0'` | Rows written by actually using the local app | That tracking, assignment and logging work end to end. The sample is tiny, so it says nothing about impact. |

**None of these are real production results.**

### How the simulation was built

1. Real traffic from 18–31 Jul 2026 (historical-synthetic) was replayed as 8–21 Aug 2026.
2. Users were split with **the app's own hash function**, so the split is exactly what the live app would produce.
3. Control sessions were replayed unchanged.
4. Treatment sessions were replayed and then given the effects listed in `experimentation/simulation_assumptions.yaml`. The list items came from the **real rules-v1 ranking code**, fed only data from before the window.
5. The effect sizes were **fixed before the first run and never tuned**. Key assumptions:
   - 8% Home click-through in week 1, falling 25% in week 2;
   - clicked items added to cart at the normal 43% rate;
   - 25% of carts below ₹99 rescued by the Cart list;
   - +1 pt cancellation on orders that contain a suggested item.
6. The same code ran two more scenarios: **pessimistic** (every effect × 0.25) and **null** (every effect × 0, an A/A test).

## 1. Data quality checks (run first)

| Check | Result | Status |
|---|---|---|
| Sample Ratio Mismatch | 4,593 control / 4,461 treatment, treatment share 49.3%, χ² p = 0.165 | Pass (alarm level is p < 0.001) |
| Duplicate events | 9 extra `recommendation_clicked` rows | Found. These were client retries. CTR counts distinct (request_id, product_id), so they are removed. |
| Missing events: served list with no `recommendation_module_viewed` | 67 of 6,549 (1.0%) | Found. This is tracking loss. It only affects CTR slightly, not the primary metric. |
| Missing events: order with no `order_placed` | 0 of 1,157 | Pass |
| Missing events: assigned user with no exposure | 0 of 9,054 | Pass |
| Inconsistent assignment: user in two groups | 0 | Pass |
| Inconsistent assignment: exposure variant ≠ assignment | 0 | Pass |
| Inconsistent assignment: control user served a list or sent list events | 0 / 0 | Pass |
| Tracking errors: list events without `request_id` | 0 | Pass |
| Tracking errors: clicks whose `request_id` was never served | 0 | Pass |
| Selection bias: balance before the test (ordered in previous 28 days) | 3.74% vs 4.30%, p = 0.18 | Pass. Groups were similar before the test. |
| Selection bias: product view rate | 62.8% vs 65.9%, p = 0.002 | **Flag.** The Home list makes more people view a product, which changes the primary metric's denominator. See section 3. |

The duplicate and missing events were planted on purpose (declared in the assumptions file) to check that the quality queries catch them. They did, and the counts match what was planted.

## 2. Overall results (SIMULATED, base assumptions)

Intent-to-treat. 95% confidence intervals. p-values from a two-sided z-test (proportions) or a Welch test (means).

| Type | Metric | Control | Treatment | Difference (95% CI) | Relative | p |
|---|---|---:|---:|---|---:|---:|
| **Primary** | View-to-successful-order conversion (24h) | 16.44% | 19.96% | **+3.52 pts (+1.54 to +5.50)** | **+21.4%** (+8.1% to +34.7%) | 0.0005 |
| **North Star** | Successful orders per active user (14 days) | 0.106 | 0.138 | +0.032 (+0.018 to +0.046) | +30.0% | <0.0001 |
| Secondary | Converted users ÷ all assigned (ITT check) | 10.32% | 13.16% | +2.84 pts (+1.51 to +4.16) | +27.5% | <0.0001 |
| Secondary | Recommendation adoption (treatment) | – | 8.0% | – | – | – |
| Secondary | Home click-through rate (treatment) | – | 6.8% | – | – | – |
| Secondary | Repeat buyers (2+ orders in window) | 2.74% | 2.67% | −0.07 pts (−2.03 to +1.89) | – | 0.94 |
| Secondary | Successful orders per buyer | 1.027 | 1.027 | −0.001 | −0.1% | 0.94 |
| Secondary | Returned 7+ days after assignment | 11.53% | 12.44% | +0.91 pts (−0.89 to +2.71) | +7.9% | 0.32 |
| Guardrail | Cancellation / failed-order rate | 4.51% | 4.95% | +0.44 pts (−2.02 to +2.89) | – | 0.73 |
| Guardrail | Average order value | ₹396.7 | ₹389.3 | −₹7.4 (−₹39.3 to +₹24.6) | −1.9% | 0.65 |
| Guardrail | p95 latency, `/api/recommendations` | 3.8 ms (disabled reply) | 12.8 ms | – | – | – |
| Guardrail | p95 latency, other API calls | 19.4 ms | 18.9 ms | – | – | – |

**Notes**
- Retention and repeat buying were **not modelled** in the simulation (sessions are replayed as they were). Their differences are noise by construction and should not be read as findings.
- The simulated latencies are sampled from the local load check (`outputs/metrics/latency_check.json`: endpoint p95 6.4 ms, p99 29.2 ms over 300 calls). They say nothing about production.
- The SQL in `sql/metrics/01_metrics.sql` reproduces the Python numbers exactly. This is a cross-check that the two implementations agree.

## 3. Is the primary lift real, or a denominator effect?

The Home list raised the share of users who viewed any product from 62.8% to 65.9%. So the treatment group's "viewers" include some people who would not have viewed anything in control. That is a post-treatment change in who is counted.

Two checks address this:

1. **The intent-to-treat version** counts every assigned user, so the denominator cannot shift: **+27.5%** (p < 0.0001).
2. **The North Star per user** also counts everyone: **+30.0%**.

Both agree with the primary metric's direction and are larger. The lift is not an artefact of who got counted.

## 4. Daily trend and novelty

| Week | Control | Treatment | Relative lift |
|---|---:|---:|---:|
| Week 1 (8–14 Aug) | 14.6% | 18.3% | +25.3% |
| Week 2 (15–21 Aug) | 14.9% | 17.9% | +20.1% |

*Daily rates use viewers per day, so they are lower than the 14-day user-level rate.*

The lift is smaller in week 2. This matches the assumed 25% drop in clicks (novelty). With real data, a steady decline like this would be the first thing to watch after launch. The cumulative chart in the dashboard settles after about day 6, but we do not decide from it (no peeking).

## 5. Segments

Primary metric, users who viewed a product. Exploratory only: with 13 segments, about one could look significant by chance.

| Segment | Control | Treatment | Difference (95% CI) | p |
|---|---:|---:|---|---:|
| New users (first seen during the test) | 16.6% | 19.9% | +3.3 pts (+0.5 to +6.1) | 0.022 |
| Returning users | 16.2% | 20.0% | +3.8 pts (+1.0 to +6.5) | 0.009 |
| 0 prior orders | 16.3% | 19.3% | +3.0 pts (+1.0 to +5.0) | 0.004 |
| 1 prior order | 18.4% | 27.8% | +9.4 pts (+1.5 to +17.3) | 0.021 |
| Meta Ads | 12.6% | 17.0% | +4.4 pts (+0.9 to +7.9) | 0.014 |
| Organic | 18.2% | 23.9% | +5.8 pts (+2.0 to +9.5) | 0.003 |
| Google Ads | 16.1% | 19.5% | +3.4 pts (−1.0 to +7.7) | 0.13 |
| Affiliate | 14.5% | 15.9% | +1.4 pts (−5.3 to +8.1) | 0.68 |
| Referral | 22.0% | 19.8% | −2.2 pts (−7.9 to +3.5) | 0.44 |
| Bengaluru / Delhi NCR / Hyderabad / Mumbai / Pune | – | – | +4.3 / +1.0 / +2.0 / +6.0 / +4.2 pts | 0.06 / 0.68 / 0.41 / 0.007 / 0.06 |

**Reading:**
- The lift shows up for both new and returning users. That matters, because 92% of sessions are new users.
- Meta Ads, the weakest channel, gains about as much as the others.
- Referral is the only negative segment, and its interval is wide and crosses zero. It is a lead for follow-up, not a finding.
- "2+ prior orders" had too few users per group (<30) to report.

## 6. Sensitivity: how much does the conclusion depend on the assumptions?

| Scenario | Primary relative lift (95% CI) | p | North Star relative |
|---|---|---:|---:|
| Base (assumptions as written) | +21.4% (+8.1% to +34.7%) | 0.0005 | +30.0% |
| Pessimistic (effects × 0.25) | −0.1% (−11.7% to +11.6%) | 0.99 | +3.0% (p = 0.64) |
| Null (no effect, A/A) | −5.2% (−16.4% to +6.1%) | 0.38 | −5.1% (p = 0.41) |

- **The null run finds nothing**, as it should. The pipeline does not invent lifts.
- In the null run, treatment sits about 5% below control by pure chance. The base estimate therefore slightly *understates* the injected effect, not overstates it.
- **Under pessimistic assumptions the 14-day test cannot see the effect.** This matches the power analysis: 14 days only detects lifts of about 17.5% or more.
- **Ground-truth check:** the simulation log shows treatment created 175 extra orders, of which about 162 would be expected to be delivered. The analysis estimates +0.032 successful orders per treatment user × 4,461 users ≈ 142, plus the chance gap seen in the null run (≈ +24), which gives ≈ 166. The analysis recovers what was injected.

## 7. APP-GENERATED data

The same SQL runs on the `public` schema for rows created by using the local app. That covers two kinds of traffic: 24 scripted browser journeys through the real React app, and a 300-request latency check against the API. There are 84 assigned users. The sample is tiny and not random, so **the impact numbers mean nothing**. Its value is in what the checks show:

- **Assignment and tracking work end to end.** Assignment, exposure, list, add-to-cart and order events are written with the right `request_id`. Control users never received a list. There are no assignment leaks and no tracking errors. Every API call is latency-logged.
- **The SRM check fires correctly.** 78 treatment vs 6 control, p < 0.001. The latency-check script deliberately picks treatment users only, so this traffic is not randomly split. This is exactly the kind of problem SRM exists to catch. In a real test, an SRM alarm stops the analysis until the cause is found.
- **The missing-event check fires correctly.** 303 lists served with no `module_viewed` event. These come from the latency check, which calls the API with no browser, so nothing renders the lists.
- **A slow endpoint shows up in the latency table.** p95 for "not assigned" calls is high (~0.6 s). That is the demo-user list on the login page (`/api/users/demo`), which scans all orders. It is not on the user journey, but it would be worth caching.

## 8. Summary

- **What worked (in the simulation):** a clear, significant lift on the primary metric, the intent-to-treat check and the North Star; a lift for both new and returning users; no SRM; no assignment leaks; latency far under budget.
- **What did not:** no change in repeat buying or orders per buyer (not modelled). Guardrail intervals for cancellations and AOV are too wide to rule out the harm thresholds.
- **Biggest caveat:** the result depends on assumed effect sizes. With pessimistic assumptions it vanishes, and a 14-day test would be inconclusive.

See `docs/decision_memo/decision_memo.md` for the decision.
