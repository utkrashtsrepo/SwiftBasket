# External Reference — Google Merchandise Store (2017)

**Source:** the `ecommerce-product-analytics` repository by Santhosh K M, which uses the public Google Analytics sample dataset in BigQuery (`bigquery-public-data.google_analytics_sample`, Jan–Jun 2017).

**How it is used here:** as context and as a source of methods only. Its data is **not** merged into SwiftBasket. It comes from a different business (a merchandise web store), a different year and a different schema.

## Methods reused in this project

| Method from that repo | Where it appears here |
|---|---|
| Funnel split by device and traffic source | `sql/discovery/02_segments.sql` (platform, device tier, acquisition channel) |
| Monthly cohort retention | Exact-day retention in `sql/discovery/03_behaviour.sql`, plus the D7 return check in the experiment |
| Reporting session-level and user-level funnels side by side, and explaining the difference | `funnel_new_users_7d` (user) and `funnel_sessions_all_users` (session) in `sql/discovery/01_funnel.sql` |
| "Do not ship on an inconclusive result; plan sample size up front" | `docs/06` power analysis and decision rules |
| Memo structure (summary, findings, recommendation) | `docs/decision_memo/decision_memo.md` |

## Their headline numbers (for context only, not comparable)

| Metric | Google Merchandise Store (Jan 2017) | SwiftBasket (synthetic) |
|---|---|---|
| Sessions that view a product | 14.2% | 58.0% |
| Session conversion | 1.1% | 8.6% |
| Largest drop | Session → product view (86%) | Product view → add to cart (57% of sessions, 54% of new users) |

The two businesses are very different. Users open a grocery app with intent to buy; a merchandise website gets a lot of browsing traffic. Do not compare these numbers as benchmarks.
