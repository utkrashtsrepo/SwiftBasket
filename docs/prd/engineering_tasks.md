# Engineering Task Breakdown — Smart Product Recommendations

**Author:** Neha
P0 = must have for the experiment. P1 = needed before full rollout. P2 = nice to have.

| ID | Task | Priority | Depends on | Acceptance criteria |
|---|---|---|---|---|
| T1 | Schema extension: ID sequences, `users.is_internal`, `feature_flags`, `recommendation_requests`, `api_request_log`, new indexes (`sql/schema/10_app_extensions.sql`) | P0 | – | Runs after the historical load; no existing rows change; app inserts get new IDs above historical ones |
| T2 | Data loader that works with the generated CSVs (fixes float IDs) | P0 | T1 | All 12 tables load; 5 data-contract checks return 0 rows |
| T3 | FastAPI app skeleton: config, DB pool, health check, CORS, request logging middleware writing to `api_request_log` | P0 | T1 | `/api/health` is OK; every API call creates one log row with latency |
| T4 | Catalog APIs: categories, product list and search, product detail, all with event logging | P0 | T3 | Search logs `searches` + `search_submitted`; product page logs `product_viewed` with `source` |
| T5 | Session API + experiment assignment service (hash-based, persisted, eligibility rules, flag-aware) | P0 | T3 | Same user always gets the same variant; 50/50 split within ±2% on 10k IDs; ineligible users are not assigned |
| T6 | Feature flag service + admin endpoints (read and update) | P0 | T3 | Turning the flag off makes `/api/recommendations` return `enabled: false` on the next call |
| T7 | Recommendation engine `rules-v1`: preference, popularity cache, home and cart ranking, dedupe, exclusions, reasons | P0 | T3 | Unit tests cover cold start, one category, gap bonus, exclusions, dedupe |
| T8 | Recommendation API + request logging (ok / empty / error) | P0 | T5, T6, T7 | Every call creates one `recommendation_requests` row; response matches the PRD shape |
| T9 | Cart and checkout APIs: fees, ₹99 minimum, checkout / payment / order / items / status rows and events | P0 | T4 | Below ₹99 returns 400; totals match the fee rules; all rows pass the schema CHECK constraints |
| T10 | Generic event API for UI events | P0 | T3 | Unknown event names are rejected; `request_id` is stored in properties |
| T11 | Front end: app shell, user picker, Home, Category, Search, Product, Cart, Order confirmation | P0 | T4, T9 | Full order can be placed in the browser |
| T12 | Front end: cart progress bar for all users (FR-12) and disabled checkout below ₹99 | P0 | T11 | Bar text matches the gap; button disabled below ₹99 |
| T13 | Front end: recommendation rail with loading, empty and error states; one-tap add; click tracking | P0 | T8, T11 | Matches AC-1 to AC-10 |
| T14 | Front end: admin page for the kill switch | P1 | T6 | Toggle changes the flag and shows who changed it |
| T15 | Backend tests (unit + API) on a small generated test database | P0 | T5–T10 | `pytest` passes |
| T16 | Front-end tests for rail states and progress bar | P1 | T12, T13 | `npm test` passes |
| T17 | Docker Compose (Postgres + API + web) and a Makefile | P1 | T3, T11 | `docker compose up` gives a working app |
| T18 | Metrics and experiment SQL (`sql/metrics`, `sql/experiment`) | P0 | T1, T17 | Runs on both the `public` (app) and `sim` (simulation) schemas |
| T19 | Load check for p95 latency of `/api/recommendations` | P1 | T8 | p95 < 150 ms locally |
| T20 | Dashboard build from analysis outputs | P1 | T18 | HTML opens with no server |
