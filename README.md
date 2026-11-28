# SwiftBasket — Smart Product Recommendations: From Product Discovery to Feature Launch

**Author:** Neha

This is an end-to-end product management project for a quick-commerce grocery app. I used SQL to find the biggest problem in the funnel, chose a feature with RICE, wrote a PRD, built the feature into a working web app, designed and analysed a 14-day experiment, and made a ship decision.

> **Data disclosure.** SwiftBasket is fictional. All users, orders and events are synthetic (a seed-42 generator). The 14-day experiment is a **simulation with effect sizes assumed in advance**. Nothing here is a real company's data or a real production result. Every output is labelled with its data type (see [Data types](#data-types)).

![Dashboard](docs/images/dashboard.png)

---

## Contents

1. [Project overview](#1-project-overview)
2. [Business problem](#2-business-problem)
3. [Product discovery](#3-product-discovery)
4. [SQL analysis](#4-sql-analysis)
5. [User segmentation](#5-user-segmentation)
6. [Feature ideation](#6-feature-ideation)
7. [RICE prioritisation](#7-rice-prioritisation)
8. [PRD](#8-prd)
9. [Feature implementation](#9-feature-implementation)
10. [Experiment design](#10-experiment-design)
11. [Metrics framework](#11-metrics-framework)
12. [Experiment analysis](#12-experiment-analysis)
13. [Dashboard](#13-dashboard)
14. [Final product decision](#14-final-product-decision)
15. [Key learnings](#15-key-learnings)
16. [How to run the project](#16-how-to-run-the-project)

---

## 1. Project overview

| Phase | Output |
|---|---|
| Repository audit and integration plan | [docs/01_phase1_repository_audit.md](docs/01_phase1_repository_audit.md) |
| Product discovery with SQL | [docs/02_product_discovery_report.md](docs/02_product_discovery_report.md), `sql/discovery/` |
| Ideation and RICE | [docs/03_feature_prioritisation.md](docs/03_feature_prioritisation.md) |
| PRD and engineering tasks | [docs/prd/](docs/prd/) |
| Working feature (FastAPI + React + PostgreSQL) | `app/` |
| Experiment design and launch plan | [docs/06_experiment_design_and_launch.md](docs/06_experiment_design_and_launch.md) |
| Metrics framework with SQL | [docs/07_metrics_framework.md](docs/07_metrics_framework.md), `sql/metrics/` |
| 14-day experiment analysis | [docs/08_experiment_analysis.md](docs/08_experiment_analysis.md), `sql/experiment/` |
| Interactive dashboard | `dashboard/swiftbasket_dashboard.html` |
| Decision memo | [docs/decision_memo/decision_memo.md](docs/decision_memo/decision_memo.md) |

### Data types

| Label | Meaning |
|---|---|
| **HISTORICAL-SYNTHETIC** | 80,000 users, 913,788 events and 14,895 orders from the seed-42 generator (Jan–Aug 2026). Real SQL results on simulated behaviour. |
| **SIMULATED-EXPERIMENT** | 14 days of replayed traffic with assumed treatment effects. Stored in the `sim`, `sim_pessimistic` and `sim_null` schemas. |
| **APP-GENERATED** | Rows written by actually using the local app (`app_version = 'web-1.0'`). Proves tracking works. The sample is too small to say anything about impact. |

## 2. Business problem

Only **10.8%** of new users place a successful order within 7 days. Successful orders per monthly active user fell from **0.123 (Jan) to 0.100 (Jul)**. The question was where we lose users, and which problem is worth solving first.

The original brief asked for "restaurant recommendations". The data has no restaurants: SwiftBasket is a grocery app with 600 products in 8 categories, and stores are delivery hubs assigned by city. So the feature became **Smart Product Recommendations**, and "restaurant view" became "product view". Inventing a restaurant dataset would have meant inventing the findings too.

## 3. Product discovery

Key findings ([full report](docs/02_product_discovery_report.md)):

- **Biggest drop: product view to add to cart.** 53.6% of new users who view a product add nothing. The rate was flat all year (43.4% → 42.9%).
- **31% of checkouts are below the ₹99 minimum order** and cannot be paid. They cause **83% of all abandoned checkouts**. The average blocked cart is ₹52.
- Users see **one product per session** and never compare alternatives.
- **70% of a user's views fall in one category** (14% by chance), but only **1.5%** of repeat orders contain a product bought before. Category preference is a strong signal; "buy again" is not.
- Returning users convert better but are only **8% of sessions**.

## 4. SQL analysis

All SQL is PostgreSQL and runs against the real schema:

| Folder | Contents |
|---|---|
| `sql/schema/` | Original 12-table schema + app extensions (flags, recommendation log, latency log, experiment registry) |
| `sql/quality/` | Data-contract checks (all return 0 rows) |
| `sql/discovery/` | Ordered funnel (user and session level), funnel by period, segments, discovery paths, category view-to-cart, cart bands, repeat affinity, retention, North Star by month |
| `sql/experiment/` | Power baselines, intent-to-treat readout, daily trend, recommendation engagement, latency, data-quality checks |
| `sql/metrics/` | One query per metric in the framework |

The discovery SQL also runs with **no database** through DuckDB: `python -m analytics.run_sql sql/discovery --engine duckdb`.

While auditing the original repo, I found that its Python funnel and SQL funnel disagreed (4,911 vs 7,699 purchasers) because they defined "discovery" differently. Its conversion metric also used two definitions. This project uses one set of definitions everywhere.

## 5. User segmentation

| Dimension | Highest | Lowest |
|---|---|---|
| Acquisition channel | Organic 12.8% | Meta Ads 8.1% (weak view-to-cart) |
| City | Bengaluru 11.3% | Hyderabad 10.4% |
| Platform / device tier | No meaningful difference | |
| Order history (session conversion) | 2+ prior orders 13.4% | New 8.3% |

## 6. Feature ideation

Five ideas, each tied to a finding:

- Smart Product Recommendations
- a cart progress bar
- a first-order fee waiver
- smart reorder
- better search

## 7. RICE prioritisation

| Idea | RICE | Reach × Impact × Confidence |
|---|---:|---:|
| Cart progress bar | **2,560** | 2,560 |
| Smart Recommendations | 1,428 | **8,569** |
| Fee waiver | 695 | 1,390 |
| Better search | 108 | 323 |
| Smart reorder | 82 | 245 |

**Decision:** the progress bar has the best RICE score because it costs one week, so it **ships to everyone first**. Smart Recommendations has more than three times the expected value and works on the biggest drop, so it is the main feature, **tested on top of the bar**. That way the experiment measures only what the recommendations add. [Reasoning](docs/03_feature_prioritisation.md).

## 8. PRD

[docs/prd/smart_recommendations_prd.md](docs/prd/smart_recommendations_prd.md) covers all 22 sections:

- problem
- personas
- goals and non-goals
- user stories
- functional and non-functional requirements
- UI placement
- ranking rules
- API and database requirements
- event tracking spec
- edge cases
- acceptance criteria
- risks
- launch strategy
- success metrics

The task breakdown is in [engineering_tasks.md](docs/prd/engineering_tasks.md).

## 9. Feature implementation

| Layer | What was built |
|---|---|
| Backend (`app/backend/`) | FastAPI. Sessions, catalog and search, product pages, cart events, checkout (fees, ₹99 minimum), cancel, UI events, recommendations, admin flag API, latency middleware |
| Ranking (`app/backend/recommender.py`) | **`rules-v1`, a transparent rule-based ranking, not machine learning.** Score = 0.6 × category match + 0.4 × popularity percentile, plus a bonus in Cart for items that close the gap to ₹99 or ₹399. Removes duplicates by name, skips cart items, caps categories, and shows a reason label. |
| Experiment (`app/backend/experiments.py`) | SHA-256 hash assignment, saved on first visit, independent enrollment and variant salts, eligibility rules, kill switch |
| Front end (`app/frontend/`) | React + Vite + TypeScript mobile web app: Home, search, category, product, cart, order confirmation, admin flag page. Loading, empty and error states. The cart progress bar shows for everyone. |
| Logging | Every list in `recommendation_requests`. Every click and add carries `request_id`. Every API call is in `api_request_log`. |
| Tests | 28 backend tests (pytest, on a generated test database) and 7 front-end tests (Vitest) |

| Home (treatment) | Cart (treatment) | Home (control) | Error state |
|---|---|---|---|
| ![](docs/images/app_home_treatment.png) | ![](docs/images/app_cart_treatment.png) | ![](docs/images/app_home_control.png) | ![](docs/images/app_error_state.png) |

Load check: `/api/recommendations` p95 **6.4 ms**, p99 29.2 ms over 300 local calls (target: p95 < 150 ms).

## 10. Experiment design

- 50/50 split at the user level, saved assignment, intent-to-treat analysis.
- Eligible: serviceable city and signup completed. Internal accounts are excluded from readouts.
- **Power check:** baseline 16.05% and about 2,850 users per group in 14 days. That means 14 days can only detect a lift of about **17.5% or more**. The +10% decision bar needs about **7 weeks**. The 14-day readout counts only if the result is clear; otherwise we extend.
- Launch: internal → 5% beta → 14-day test → 75% → 90% with a 10% holdout → 100%. The flag and rollback conditions are listed in [docs/06](docs/06_experiment_design_and_launch.md).

## 11. Metrics framework

| Type | Metric |
|---|---|
| North Star | Successful orders per monthly active user |
| Primary | Product-view-to-successful-order conversion, 24-hour attribution |
| Secondary | Adoption, click-through, repeat buyers, orders per buyer |
| Guardrails | Cancellation rate, AOV, API latency |

Each has a definition, the reason it matters, its SQL, the expected direction and an alarm threshold. See [docs/07](docs/07_metrics_framework.md).

## 12. Experiment analysis

**SIMULATED.** [Full report](docs/08_experiment_analysis.md).

| Metric | Control | Treatment | Result |
|---|---:|---:|---|
| Primary: view → successful order (24h) | 16.44% | 19.96% | **+21.4%** (95% CI +8.1% to +34.7%), p = 0.0005 |
| North Star: successful orders per active user | 0.106 | 0.138 | +30.0%, p < 0.0001 |
| ITT check: converted users ÷ assigned | 10.32% | 13.16% | +27.5% |
| Cancellation rate | 4.51% | 4.95% | +0.44 pts (CI −2.0 to +2.9): not ruled out |
| AOV | ₹397 | ₹389 | −₹7 (CI −₹39 to +₹25): not ruled out |
| p95 latency (recommendations) | – | 12.8 ms | Pass |

**Checks:**
- No SRM (p = 0.17).
- Pre-test balance passed.
- Planted duplicate and missing events were caught.
- No assignment leaks.

**Sensitivity:**
- With pessimistic assumptions (effects × 0.25) the lift disappears (−0.1%, p = 0.99).
- With no effect (A/A) the pipeline correctly finds nothing.
- The analysis recovers the number of orders the simulation injected.

## 13. Dashboard

Open `dashboard/swiftbasket_dashboard.html` in any browser. It is one file and works offline; hover any chart for exact values. It shows:

- funnel and biggest drop
- segments
- cart value bands
- North Star trend
- retention and repeat orders
- control vs treatment table
- daily and cumulative trends
- adoption
- guardrails
- segment lifts
- sensitivity
- data-quality checks
- the final decision

## 14. Final product decision

**Gradually increase the rollout:** 50% → 75% → 90%, keeping a 10% holdout for 4 weeks before 100%.

The primary metric and North Star are clearly up. But the cancellation and AOV intervals still include the harm thresholds, and part of the lift came from more users viewing products. In a real setting, the first step would be to run the real experiment, because the simulated effect sizes are assumptions. [Decision memo](docs/decision_memo/decision_memo.md).

## 15. Key learnings

1. **Check the data before accepting the brief.** There were no restaurants. Building on what the data really contains made every later step defensible.
2. **The biggest drop is not always the most fixable.** View-to-cart is the biggest drop, but the ₹99 minimum was the most concrete, fixable cause of lost orders.
3. **RICE is a starting point, not the answer.** It favours cheap work. Looking at expected value before effort gave a better decision and a cleaner experiment.
4. **Plan power before the test.** 14 days could only detect large effects at this traffic. Knowing that up front sets the right decision rules.
5. **A primary metric can move for the wrong reason.** When the treatment changes who enters the denominator, check an intent-to-treat version.
6. **Test the analysis itself.** An A/A run and a check against the simulation's injected effects are the best proof that a pipeline does not invent results.
7. **Simulations show what you would conclude, not what is true.** The sensitivity scenarios make that visible.

## 16. How to run the project

### Option A — Docker (one command)

```bash
docker compose up --build
# first start generates the data and loads PostgreSQL (2–3 minutes)
# app:   http://localhost:8000
# admin: http://localhost:8000/admin   (token: local-admin)
```

*The Docker setup was written for this project but could not be tested in the build environment, which had no access to Docker Hub. Option B was fully tested.*

### Option B — local Python + Node + PostgreSQL

Requirements: Python 3.11+, Node 20+, PostgreSQL 14+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd app/frontend && npm install && cd ../..

createdb swiftbasket
export SWIFTBASKET_DB_URL=postgresql://localhost:5432/swiftbasket   # adjust user/password

python -m analytics.bootstrap                  # generate + load data (~2 min)
uvicorn app.backend.main:app --port 8000       # terminal 1: API
cd app/frontend && npm run dev                 # terminal 2: app at http://localhost:5173
```

Add `?fail=1` to the app URL to see the recommendation error state. This needs `SWIFTBASKET_ALLOW_FAULTS=1` set on the API.

### Reproduce every analysis

```bash
python -m analytics.run_sql sql/quality             # data contracts
python -m analytics.run_sql sql/discovery           # Phase 2 discovery (or add --engine duckdb)
python -m experimentation.power_analysis            # Phase 6 power analysis
python -m experimentation.simulate_experiment       # Phase 8 simulation (base, pessimistic, null)
python -m analytics.run_sql sql/metrics --schema sim --out outputs/metrics/sim   # Phase 7 metrics SQL
python -m experimentation.analyze_experiment        # Phase 8 readout + checks
python -m experimentation.latency_check             # needs the API running
python -m dashboard.build_dashboard                 # Phase 10 dashboard
pytest -q && (cd app/frontend && npm test)          # tests
```

`tasks.mk` has shortcuts: `make -f tasks.mk data`, `discovery`, `experiment`, `dashboard`, `test`.

### Folder structure

```text
app/
  backend/            FastAPI service: API, ranking, experiments, flags
  frontend/           React + Vite web app
analytics/            DB helpers, data loader, bootstrap, SQL runner
config/               Generator settings
data/
  generator/          Synthetic data generator (reused, see Credits)
  samples/            100-row samples of every table
  data_dictionary/    Tables and events
  generated/          Full dataset (created by bootstrap, not committed)
sql/
  schema/  quality/  discovery/  metrics/  experiment/
experimentation/      Power analysis, simulation + assumptions, readout, stats, latency check
dashboard/            Dashboard builder and the built HTML
outputs/              CSV/JSON results of every analysis
docs/
  01–08               Phase documents
  prd/                PRD and engineering tasks
  decision_memo/      Product decision memo
  benchmarks/         External reference (e-commerce GA dataset)
  prior_work/         Write-ups from the original SwiftBasket repo
  images/             Screenshots
tests/                Backend tests
```

## Credits

All product work, analysis, documentation, the web app, the ranking, the experiment system, the simulation and the dashboard in this repository are by **Neha**.

This project builds on two public portfolio repositories, used as starting material:

- **swiftbasket-product-analytics**: the synthetic data generator (`data/generator/`, with small fixes), the base 12-table schema, the data-contract checks and the earlier fee-transparency analysis (kept in `docs/prior_work/` for reference).
- **ecommerce-product-analytics** by Santhosh K M: analysis methods and memo structure only. No data or code was copied. See [docs/benchmarks/ecommerce_ga_reference.md](docs/benchmarks/ecommerce_ga_reference.md).
