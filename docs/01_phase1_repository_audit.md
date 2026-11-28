# Phase 1 — Repository Audit & Integration Plan

**Project:** SwiftBasket – Smart Recommendations: From Product Discovery to Feature Launch
**Status:** Approved by Neha on 28 Nov 2026. Decisions taken:
1. Feature reframed as **Smart Product Recommendations** for grocery (no restaurant data exists).
2. If RICE favoured another idea, follow the data with clear reasoning. Result: the cart progress bar ships first, and recommendations are tested on top of it (see `docs/03`).
3. Stack: FastAPI + React/Vite + PostgreSQL, with DuckDB for running the discovery SQL without a database.
4. The original repos are not Neha's. Reused parts are credited in the README.
5. Defects D1–D3 are fixed by using one set of definitions everywhere (see `docs/02`).
6. The project is built in `~/Desktop/swiftbasket`.
**Audit date:** 28 Nov 2026

**How this was verified:** both repositories were unpacked. The SwiftBasket generator was re-run (seed 42, ~50 s), and its row counts and the 18 validation checks matched `generation_summary.json`. The smoke tests passed (2/2), `src/analyze.py` was re-run, and every analytical SQL file (`02`–`09`) was run against the generated data. All numbers below come from those runs.

---

## 1. Headline findings (read these first)

1. **SwiftBasket is not an application.** It's an analytics case study: a Python synthetic-data generator, PostgreSQL schema + queries, a matplotlib dashboard, and markdown write-ups. There is **no frontend, no backend, no API and no running app**. Phase 5 ("implement inside the existing application") means **building the app layer from scratch** on top of the existing schema and data.
2. **SwiftBasket is grocery quick-commerce, not food ordering.** It has 600 grocery SKUs in 8 categories (Snacks, Dairy, Baby care…) and 15 "stores" that are dark-store service zones. The store is **auto-assigned per session by city**, so users never choose a store. **There are no restaurants, menus or cuisines anywhere in the data.**
3. **The e-commerce analytics repo has no data and no code to integrate.** It contains 6 BigQuery queries against the public Google Merchandise Store GA sample (Jan–Jun 2017), two Amplitude screenshots and a Word memo. Its data comes from a different business, a different year and a different schema, and needs a GCP account to query. What it adds is **method and presentation**, not data.
4. **All SwiftBasket data is synthetic, including the "historical" data.** The generator decides behaviour from hidden variables (`purchase_intent`, `price_sensitivity`, `preferred_category`…) and was designed so that checkout fee friction after 15 Apr is the problem. Any Phase 2 finding is a true finding *about a simulation*. It has to be presented that way.
5. **Attribution check needed.** The e-commerce memo says *"Prepared by: Santhosh K M"*, and neither repo has a LICENSE file. If either repo isn't originally yours, the final README has to credit it, or you should rebuild those parts yourself. Interviewers will ask about it.

---

## 2. Repository audit

### 2.1 SwiftBasket (`swiftbasket-product-analytics-main`)

| Area | What exists |
|---|---|
| Structure | `config/` (YAML assumptions), `src/generator/` (7 modules, ~1,800 LOC), `src/analyze.py`, `sql/00–09`, `data/samples/` (100-row samples ×12), `data/analysis_outputs/` (CSV/JSON aggregates), `dashboard/` (matplotlib PNG builder), `insights/` (5 md docs), `tests/test_smoke.py` |
| Frontend / backend / API | **None** |
| Database | PostgreSQL schema with 12 tables, PKs/FKs, CHECK constraints and 6 indexes (`sql/01_create_schema.sql`); `\copy` loader (`00_load_data.sql`) |
| Data volume (regenerated) | 80,000 users · 193,269 sessions · 913,788 events · 25,690 checkouts · 16,879 payment attempts · 14,895 orders · 13,916 delivered · 600 products · 15 stores; timeline 1 Jan – 7 Aug 2026 |
| Event taxonomy | `app_open, home_view, serviceability_checked, signup_started, search_submitted, search_results_viewed, zero_results_seen, category_viewed, product_viewed, add_to_cart, cart_viewed, checkout_started, fee_breakdown_viewed, payment_attempted/failed/succeeded, order_placed, experiment_exposure` |
| User journey | Open → home → (serviceability/signup) → search **or** category → **one** product view → add to cart (+ random extra items) → cart → checkout → fee breakdown → payment (≤2 attempts) → order → fulfilment status history |
| SQL | Data-quality contracts (02), ordered 7-day funnel + segment conversion (03), exact-day cohort retention (04), DAU/WAU/MAU (05), segmentation & payment methods (06), GMV/AOV/contribution margin/repeat (07), cart-band & channel-mix root cause (08), ITT experiment readout (09) |
| Stats | Two-proportion z-test + 95% CI in `analyze.py` |
| Existing experiment | `early_fee_transparency_v1`: 9,807 July new users, ITT, +0.22 pp, p = 0.727, inconclusive |
| Tests | 2 smoke tests (small-scale generation, config validation) — pass |

**SQL execution check:** every query in `02`–`09` ran without changes. The 5 data-quality checks return 0 violations. The SQL also runs unchanged on DuckDB, which gives us a zero-install way to run the analytics.

**Defects found in the existing code (none of these will be fixed until you approve):**

| # | Issue | Impact |
|---|---|---|
| D1 | `analyze.py` funnel counts only `search_submitted` as discovery and uses unordered set intersection. `sql/03` counts search **or** category browse, with ordering. | The two disagree badly: **4,911 vs 7,699** users reach purchase. The committed `funnel_summary.csv` and dashboard use the lower, incorrect number. |
| D2 | 7-day conversion is "first **delivered**" order in `analyze.py` but "first **placed**" order in `sql/03`/`06`/`08`. | The headline metric is defined two ways. |
| D3 | `sql/09` takes the minimum of **any** order; `analyze.py` takes the **first-ever** order. | Equivalent only because everyone in the test is a new user. Fragile. |
| D4 | The run instructions are Windows-only (`.venv\Scripts\activate`); `analyze.py` emits timezone warnings. | Minor reproducibility friction. |
| D5 | The experiment's treatment effect is hard-coded in the generator (`penalty *= 0.55`, `checkout_p -= 0.035·price_sensitivity`). | Fine for a simulation, but the README should say so explicitly. |

### 2.2 E-commerce Product Analytics (`ecommerce-product-analytics-main`)

| Area | What exists |
|---|---|
| Structure | `sql/01–06` (BigQuery Standard SQL), `screenshots/` (Amplitude funnel and retention), `memo/product_analytics_memo.docx`, README |
| Frontend / backend / DB | None. Data lives in `bigquery-public-data.google_analytics_sample` (not in the repo) |
| Analytics logic | Session funnel via `hits.eCommerceAction.action_type` (2 = product view, 3 = add to cart, 6 = purchase); funnel by device and by traffic medium; monthly cohort retention; mobile baseline for an A/B simulation |
| Experiment | Simulated mobile-checkout test: n = 315 per arm, χ² = 2.254, p = 0.133. Variant rate was **assumed** (+35%), not observed. Correctly not shipped. |
| Strengths | Cross-tool validation (SQL vs Amplitude) with a clear explanation of session vs user counting; device × channel breakdowns; a clean memo structure |
| Weaknesses | Not reproducible without GCP; different domain; tiny simulated test; BigQuery dialect (`UNNEST`, `_TABLE_SUFFIX`) is not Postgres |

### 2.3 Architecture comparison

| Dimension | SwiftBasket | E-commerce analytics |
|---|---|---|
| Domain | Quick-commerce grocery, India (INR) | Merchandise e-store (2017) |
| Data | Synthetic, reproducible, 12 relational tables | Real public GA sessions, nested BigQuery |
| Grain | User / session / event / order | Session / hit |
| SQL dialect | PostgreSQL | BigQuery |
| Stats | z-test, CIs, ITT, mix decomposition | χ² test |
| Viz | matplotlib PNG | Amplitude, Tableau Public |
| App | None | None |
| Reproducible locally | Yes | No (needs GCP) |

---

## 3. Data availability against the brief

| Brief asks for | Available? | Source / workaround |
|---|---|---|
| App opens | ✅ | `events.app_open` |
| **Restaurant** views | ❌ (no restaurants) | **Product views** (`product_viewed`) and category/search discovery |
| Add to cart / checkout / orders | ✅ | events + `checkout_attempts` + `orders` |
| City | ✅ | `users.initial_city`, `sessions.city` (5 cities) |
| Acquisition channel | ✅ | 5 channels + CAC |
| New vs returning, order history | ✅ (derived) | Prior orders before each session |
| Device | ✅ | platform (Android/iOS), `device_tier`, `network_type` |
| Frequently viewed items | ⚠️ thin | **At most 1 product view per session** (93,665 viewing sessions; 584 distinct products), so there is no browsing-depth signal |
| Cuisine preference | ❌ | Closest analog: **category affinity** from views and orders |
| Co-purchase signal | ⚠️ unusable | Extra cart items are drawn **uniformly at random**, so "frequently bought together" would be noise |
| Repeat orders | ✅ but small | 12,962 buyers: **87%** ordered once, 1,563 twice, 153 three or more times. Only **7.1%** of sessions (13,700) have a prior order. |
| Cancellation | ✅ | 979 cancelled or failed of 14,895 orders |
| AOV | ✅ | delivered ₹398.65 |
| App latency | ❌ (except search ~520 ms, payment processing) | Must come from new app instrumentation |
| Recommendation impressions/clicks | ❌ | Must be added: new events and tables |
| MAU | ✅ (derived) | ~19–20K monthly actives May–Jul |
| Real experiment data for recs | ❌ | Must be a **labelled simulation** plus small app-generated demo data |

**What the funnel looks like (sql/03 definition, eligible new users, 7-day window):**
app open 66,813 → discovery 53,450 (80.0%) → product view 43,529 (81.4%) → add to cart 20,207 (**46.4%, the biggest step drop**) → checkout 12,972 (64.2%) → payment 8,248 (63.6%) → order 7,699 (93.3%). Overall 11.5%.
This is a preview from the audit, not the Phase 2 analysis.

**Experiment feasibility, checked early because it affects the plan:**
Users with a product view in a 14-day window (18–31 Jul): **~5,720**. Their 7-day view→order conversion is **16.8%**.

| Absolute MDE (α = 0.05, power 0.8) | Needed per arm | Available per arm in 14 days |
|---|---|---|
| +1 pp | ~22,400 | ~2,860 |
| +2 pp | ~5,700 | ~2,860 |
| +3 pp | ~2,600 | ~2,860 |

At this traffic, a 14-day test can only reliably detect a lift of about **+3 pp absolute (~18% relative)**, which is unrealistically large for a recommendation rail. Phase 6 will have to say this plainly and propose a longer test, more traffic, or a more sensitive metric.

---

## 4. Integration plan

### Retain from SwiftBasket (unchanged)
- The generator, the config and the seed-42 determinism
- `sql/01` schema and the 12 tables
- Data-quality checks (`02`), retention (`04`), engagement (`05`), monetization (`07`), root cause (`08`)
- ITT methodology, two-proportion test and CI code
- The existing fee-transparency experiment and insights, kept as **prior work and history**

### Reuse from the e-commerce repo (method and presentation, not data)
- **Device × channel funnel breakdown pattern**, ported to Postgres on SwiftBasket tables
- **Monthly cohort retention framing**, alongside SwiftBasket's exact-day retention
- **Cross-definition validation note** (session- vs user-level funnel), used to reconcile D1
- **Memo structure** for the Phase 9 decision memo
- **"Don't ship on inconclusive results" discipline** and the pre-registered power analysis
- Optional: a `benchmarks/` note citing the GA results as **external context only**, never merged into SwiftBasket tables

### Modify (after approval)
- Fix D1–D3 so that one canonical funnel and conversion definition is shared by SQL and Python
- Make the run instructions cross-platform
- Extend `events` with recommendation event names. The `event_properties` JSONB already supports this.
- Extend the generator **only** in a separate, clearly labelled simulation module, so the original generator and its outputs stay reproducible

### Build new
| Component | Proposal |
|---|---|
| Backend | **FastAPI (Python)**, matching the existing Python stack. Endpoints: catalog/search, categories, product, cart, checkout, orders, `GET /recommendations`, `POST /events`, experiment assignment, feature flags, health/latency |
| Frontend | **React + Vite + TypeScript** mobile-web app: Home, Search, Category, Product, Cart, Checkout, Order confirmation, plus the recommendation module with loading, empty and error states |
| Database | **PostgreSQL** (existing schema) via Docker Compose, seeded from generated data. New tables: `recommendation_impressions`, `recommendation_clicks` (or events with properties), `feature_flags`, and a generalised `experiment_assignments` with a new experiment ID |
| Recommendation engine | Transparent baseline, explicitly **not ML**: (1) *Buy again*, from prior delivered orders ranked by frequency × recency; (2) *Popular in your city*, from trailing 30-day orders; (3) *Category affinity*, top sellers in the user's most viewed/ordered categories; (4) cold-start fallback to city popularity; exclude inactive SKUs; reason labels shown in the UI ("Because you ordered…") |
| Experiment infra | Deterministic hash(user_id, experiment_id) → 50/50, persisted at first eligible request, flag-gated, kill switch |
| Analytics | `sql/discovery/`, `sql/metrics/`, `sql/experiment/` (Postgres; also verified on DuckDB) |
| Simulation | `experimentation/simulate_recs_experiment.py`: 14 days, assumed effect sizes stated up front, SRM and duplicate checks, every output tagged `SIMULATED` |
| Dashboard | Interactive **Plotly HTML** built by Python from analysis outputs (no server; can be hosted on GitHub Pages). Each panel labelled *Historical-synthetic*, *Simulated experiment* or *App-generated*. |
| Tests | pytest for recommendation logic, assignment stability, the API and the event schema; a frontend component test for the UI states |

### Proposed final structure
```
swiftbasket/
├── app/
│   ├── backend/          FastAPI service (recs, cart, checkout, events, flags, experiments)
│   └── frontend/         React + Vite mobile-web app
├── data/
│   ├── generator/        retained synthetic pipeline (moved from src/generator)
│   ├── samples/          ·  data_dictionary/
│   └── generated/        (git-ignored)
├── sql/
│   ├── schema/           01_create_schema + 10_recommendations_schema
│   ├── quality/  discovery/  metrics/  experiment/
├── analytics/            analyze.py (fixed), segment + metric scripts
├── experimentation/      power analysis, 14-day simulation, SRM/quality checks
├── dashboard/            Plotly HTML builder + output
├── docs/
│   ├── discovery_report.md  rice_prioritisation.md
│   ├── prd/  decision_memo/  prior_work/ (fee-transparency study)
│   └── benchmarks/       e-commerce GA reference (external context)
├── tests/
├── docker-compose.yml   ·  Makefile   ·  README.md
```

### Data labelling contract (applies to every phase)
| Label | Meaning |
|---|---|
| `HISTORICAL-SYNTHETIC` | Output of the seed-42 generator (Jan–Aug 2026). Real analysis of simulated behaviour. |
| `SIMULATED-EXPERIMENT` | 14-day rec experiment whose treatment effect is an **input assumption** |
| `APP-GENERATED` | Events produced by actually using the local app (small n; proves instrumentation, not impact) |

---

## 5. Implementation strategy (after approval)

1. **Phase 2:** fix D1–D3 first, then run discovery SQL on canonical definitions. Report what the data shows, even if it points to fees rather than discovery.
2. **Phase 3:** RICE using real reach numbers from Phase 2. The data strongly encodes checkout fee friction, so a **fee/threshold intervention may win on RICE**. If it does, the plan is to say so honestly. Two options: pick recommendations for a stated strategic reason, or design recommendations as a **basket builder** ("add ₹X to unlock free handling") that targets both the add-to-cart drop and the sub-₹399 fee problem.
3. **Phases 4–5:** PRD → task breakdown → backend → frontend → instrumentation → tests → `docker compose up` run guide.
4. **Phases 6–8:** power analysis on real baselines → simulation → SQL readout with SRM, duplicate, missing-event and assignment checks.
5. **Phases 9–11:** decision memo, dashboard, README.

---

## 6. Risks & limitations

| Risk | Mitigation |
|---|---|
| "Restaurant" framing has no data behind it | Reframe as product recommendations for grocery (see Decision 1) |
| Everything is synthetic; findings reflect generator design | State it in every artefact; frame the project as "methods on a realistic simulation" |
| Recommendation impact can't be measured from history | Labelled simulation with assumptions declared before results; app data proves only instrumentation |
| Personalisation reaches few users (7% of sessions returning) | Cold-start fallback; segment the analysis by order history; size the reach honestly in RICE |
| No co-purchase or browsing-depth signal | Don't build "frequently bought together"; say why in the PRD |
| 14-day test underpowered | Report the MDE; recommend duration and traffic changes in Phase 6 |
| Discovery may favour fee fix over recs | Keep the Phase 3 decision open (Decision 2) |
| Repo authorship / no licenses | Confirm ownership; add attribution (Decision 4) |
| Scope (full-stack app + analytics + docs) | Build a thin vertical slice of the app, not a full Blinkit clone |
| Local setup needs Docker | Also provide a DuckDB path for the analytics so SQL runs without Postgres |

---

## 7. Decisions needed before Phase 2

1. **Domain framing.** (a) *Recommended:* rename the feature to **Smart Product Recommendations** in grocery quick-commerce, true to the data. (b) Add a synthetic restaurant/menu layer to the generator, making SwiftBasket a food-delivery app. That is a new data domain I'd be inventing, and the discovery findings would be manufactured. (c) Rename stores to "restaurants". **Not advised:** users never choose stores, so the label would be misleading.
2. **If Phase 3 RICE favours a fee/checkout fix over recommendations:** follow the data, build recs as a basket-builder hybrid, or build recs anyway and document why.
3. **Stack:** FastAPI + React/Vite + PostgreSQL (Docker), with a DuckDB fallback for the analytics. OK?
4. **Ownership/attribution** of both repos, especially the memo credited to Santhosh K M.
5. **Existing-code fixes D1–D3.** OK to correct them (originals kept in git history and the prior-work docs)?
6. **Workspace:** the target folder `~/Desktop/swiftbasket` is currently empty. OK to scaffold the final repo there?
