# SaaS Subscription Metrics — ARR / NRR / GRR Analysis

A self-contained analysis of subscription revenue health for a simulated B2B
SaaS company: 24 months of customer-level MRR activity, analysed in both
**Python (pandas)** and **SQL (SQLite, window functions/CTEs)** to produce
the metrics investors and RevOps teams track — ARR, Net Revenue Retention,
Gross Revenue Retention, logo churn, and cohort retention.

## Why this project

Several data analyst / BI roles I've applied to (subscription and
marketplace businesses) list ARR/MRR, NRR/GRR and cohort retention as
day-to-day metrics. I hadn't worked with subscription revenue data
professionally, so I built this to learn the metric definitions properly —
by implementing them twice, once in pandas and once in raw SQL, and
confirming both give the same numbers — rather than just reading about them.

**Honesty note:** the underlying subscription data is synthetic
(seeded random simulation, not a real company's numbers). The metric
*definitions*, SQL logic, and analysis approach are the real, portfolio-worthy
part of this project.

## Data

`scripts/generate_data.py` simulates 419 customers across 3 segments
(SMB / Mid-Market / Enterprise) and 3 plans (Starter / Growth / Enterprise)
over Jan 2024 – Dec 2025, with realistic month-to-month behaviour:
new signups, expansions (upsell), contractions (downgrade), churn, and
reactivation — with segment-specific probabilities (Enterprise churns less
and expands more than SMB, matching typical SaaS benchmarks).

Output: `data/customers.csv`, `data/subscription_events.csv`, and (after
`load_sqlite.py`) `data/subscription_metrics.db`.

## Metrics computed

| Metric | Definition |
|---|---|
| **MRR waterfall** | Starting MRR + New + Expansion + Reactivation − Contraction − Churn = Ending MRR |
| **ARR** | Ending MRR × 12 |
| **NRR** (Net Revenue Retention) | (Starting MRR + Expansion + Reactivation − Contraction − Churn) / Starting MRR |
| **GRR** (Gross Revenue Retention) | (Starting MRR − Contraction − Churn) / Starting MRR — never counts expansion, so it's always ≤ 100% |
| **Logo churn rate** | Customers churned ÷ customers active at start of month |
| **Cohort MRR retention** | For each signup-month cohort, % of month-0 MRR still present at month N |

## How to reproduce

```bash
python scripts/generate_data.py      # writes data/customers.csv, data/subscription_events.csv
python scripts/load_sqlite.py        # writes data/subscription_metrics.db
python scripts/analyze_metrics.py    # writes output/*.csv and output/charts/*.png
```

The same metrics can also be reproduced directly in SQL — see
[`sql/metrics_queries.sql`](sql/metrics_queries.sql), 6 queries covering the
MRR waterfall, running-total ARR (window functions), NRR/GRR, logo churn,
segment ARR, and cohort retention. Every query was executed against
`data/subscription_metrics.db` and returns matching results to the Python
version.

## Results (latest simulated month, Dec 2025)

- **Ending MRR:** ~£423k → **ARR ~£5.08m**
- **Active customers:** 364
- **Trailing 6-month average NRR:** ~102% (expansion revenue is slightly
  outpacing churn + contraction — a healthy sign for a SaaS business)
- **Trailing 6-month average GRR:** ~98%

Charts in `output/charts/`:
- `mrr_trend.png` — Ending MRR over time
- `nrr_grr_trend.png` — NRR vs GRR by month (NRR is more volatile in the
  first few months because the customer base — and so the denominator — is
  still small; it stabilises as the base grows, which is worth calling out
  in any real reporting on early-stage cohorts)
- `mrr_movement.png` — stacked bar of New/Expansion/Reactivation/
  Contraction/Churn MRR each month
- `segment_mrr.png` — MRR by customer segment over time

## What I'd do differently with real data

- Validate the churn/expansion probability assumptions against actual
  billing events rather than hand-picked benchmarks.
- Add a proper significance/confidence view on NRR when the customer base
  (and therefore the denominator) is small, instead of reporting a raw
  percentage that can swing 20+ points on a handful of accounts.
- Layer in ARR by acquisition channel if that data were available, to see
  which channels bring in customers that expand vs. churn.

## Tech

Python (pandas, numpy, matplotlib), SQLite (CTEs, window functions).
