# SwiftBasket – Smart Product Recommendations

An end-to-end Product Management project focused on improving product discovery and order conversion in a fictional quick-commerce grocery app.

The project covers the complete product lifecycle: analysing user behaviour with SQL, identifying problems, prioritising features, writing a PRD, building the feature, and evaluating its impact through an experiment.

> **Note:** All users, orders and events are synthetic. The 14-day A/B test is simulated using assumed treatment effects. Results are not from a real production experiment.

![Dashboard](docs/images/dashboard.png)

## 1. Problem Statement

New users often browse products without adding them to their carts. The goal was to understand why users drop off and identify improvements that could increase successful orders.

SQL analysis revealed:

- 53.6% of users dropped off between product view and add to cart.
- 83% of abandoned checkouts were linked to carts below the ₹99 minimum order value.
- Users showed strong interest in specific product categories.
- Returning users had higher conversion rates than new users.

## 2. Product Solution

After exploring and prioritising possible improvements using RICE, the project focused on:

**Smart Product Recommendations**

The feature suggests relevant products based on category preferences and product popularity.

A cart progress bar was also introduced to help users understand how much more they need to add to reach the minimum order value.

## 3. Product Management Work

The project includes:

- SQL-based funnel analysis and user segmentation.
- Feature ideation and RICE prioritisation.
- Product Requirements Document (PRD).
- User stories and acceptance criteria.
- User journey and feature design.
- Feature implementation and event tracking.
- Experiment planning and metric definition.
- Final product decision and rollout strategy.

## 4. Feature Implementation

Built a working web application with:

| Technology | Usage |
|---|---|
| React | Frontend |
| FastAPI | Backend APIs |
| PostgreSQL | Database |
| SQL | Product analytics |
| Python | Data generation and experiment analysis |

The recommendation system uses simple, rule-based logic based on category preferences and product popularity. It is not a machine learning model.

Other features include:
- Product search and browsing.
- Shopping cart and checkout.
- Recommendation tracking.
- Feature flags.
- Control and treatment assignment.
- Event logging.

## 5. Experiment and Results

A simulated 14-day A/B experiment was designed with a 50:50 control and treatment split.

| Metric | Control | Treatment |
|---|---:|---:|
| Product view to successful order | 16.44% | 19.96% |
| Successful orders per active user | 0.106 | 0.138 |
| Cancellation rate | 4.51% | 4.95% |
| Average order value | ₹397 | ₹389 |

The simulated experiment showed a 21.4% relative improvement in the primary conversion metric.

The analysis also included sample size calculations, confidence intervals, data-quality checks and sensitivity scenarios.

**Important:** These results are simulated, not actual product performance.

## 6. Metrics

- **North Star:** Successful orders per monthly active user.
- **Primary KPI:** Product-view-to-successful-order conversion.
- **Secondary:** Recommendation adoption, click-through rate and repeat orders.
- **Guardrails:** Cancellation rate, average order value and API latency.

## 7. Product Decision

The recommended approach is a gradual rollout while maintaining a 10% holdout group for continued monitoring.

The simulated results are promising, but cancellation and average order value need further monitoring. A real experiment would be required before making a full-launch decision.

## 8. Dashboard

The interactive dashboard includes:

- Conversion funnel.
- User segments.
- Cart value analysis.
- Recommendation adoption.
- Control vs treatment comparison.
- Daily conversion trends.
- Retention and repeat orders.
- Guardrail metrics.

Open `dashboard/swiftbasket_dashboard.html` in your browser.

## 9. Run Locally

### Requirements

- Python 3.11+
- Node.js 20+
- PostgreSQL 14+

### Setup

```bash
python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cd app/frontend
npm install
cd ../..

createdb swiftbasket

export SWIFTBASKET_DB_URL=postgresql://localhost:5432/swiftbasket

python -m analytics.bootstrap
```

Start the backend:

```bash
uvicorn app.backend.main:app --port 8000
```

Start the frontend in another terminal:

```bash
cd app/frontend
npm run dev
```

## 10. Project Structure

```text
SwiftBasket/
├── app/
│   ├── backend/
│   └── frontend/
├── analytics/
├── data/
├── sql/
├── experimentation/
├── dashboard/
├── docs/
├── outputs/
└── tests/
```

## Key Takeaway

This project demonstrates how product problems can be identified through data, translated into practical features, implemented in an existing application, and evaluated through structured experimentation.
