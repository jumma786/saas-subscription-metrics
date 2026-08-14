-- =============================================================================
-- SaaS Subscription Metrics — SQL reference queries
-- Run against data/subscription_metrics.db (SQLite dialect, portable to most
-- warehouse SQL with minor syntax changes e.g. STRFTIME -> DATE_TRUNC).
--
-- Table: subscription_events(customer_id, month, event_type, mrr_before,
--        mrr_after, plan, segment)
-- event_type IN ('new','reactivation','expansion','contraction','churn','no_change')
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Monthly MRR movement (New / Expansion / Reactivation / Contraction / Churn)
-- -----------------------------------------------------------------------------
SELECT
    month,
    ROUND(SUM(CASE WHEN event_type = 'new'          THEN mrr_after ELSE 0 END), 2) AS new_mrr,
    ROUND(SUM(CASE WHEN event_type = 'reactivation'  THEN mrr_after ELSE 0 END), 2) AS reactivation_mrr,
    ROUND(SUM(CASE WHEN event_type = 'expansion'     THEN mrr_after - mrr_before ELSE 0 END), 2) AS expansion_mrr,
    ROUND(SUM(CASE WHEN event_type = 'contraction'   THEN mrr_before - mrr_after ELSE 0 END), 2) AS contraction_mrr,
    ROUND(SUM(CASE WHEN event_type = 'churn'         THEN mrr_before ELSE 0 END), 2) AS churned_mrr
FROM subscription_events
GROUP BY month
ORDER BY month;

-- -----------------------------------------------------------------------------
-- 2. Ending MRR and ARR by month, via a running-total window function over the
--    net MRR delta of every event (new - churn + expansion - contraction).
-- -----------------------------------------------------------------------------
WITH monthly_delta AS (
    SELECT
        month,
        SUM(mrr_after - mrr_before) AS net_mrr_delta
    FROM subscription_events
    GROUP BY month
)
SELECT
    month,
    ROUND(SUM(net_mrr_delta) OVER (ORDER BY month), 2)              AS ending_mrr,
    ROUND(SUM(net_mrr_delta) OVER (ORDER BY month) * 12, 2)         AS arr
FROM monthly_delta
ORDER BY month;

-- -----------------------------------------------------------------------------
-- 3. Net Revenue Retention (NRR) and Gross Revenue Retention (GRR) by month
--    NRR = (Starting MRR + Expansion + Reactivation - Contraction - Churn) / Starting MRR
--    GRR = (Starting MRR - Contraction - Churn) / Starting MRR   (capped at 100%)
-- -----------------------------------------------------------------------------
WITH monthly_delta AS (
    SELECT month, SUM(mrr_after - mrr_before) AS net_mrr_delta
    FROM subscription_events GROUP BY month
),
running_mrr AS (
    SELECT month, SUM(net_mrr_delta) OVER (ORDER BY month) AS ending_mrr
    FROM monthly_delta
),
mrr_by_month AS (
    SELECT month, ending_mrr, LAG(ending_mrr) OVER (ORDER BY month) AS starting_mrr
    FROM running_mrr
),
movements AS (
    SELECT
        month,
        SUM(CASE WHEN event_type = 'expansion'    THEN mrr_after - mrr_before ELSE 0 END) AS expansion_mrr,
        SUM(CASE WHEN event_type = 'reactivation' THEN mrr_after ELSE 0 END)              AS reactivation_mrr,
        SUM(CASE WHEN event_type = 'contraction'  THEN mrr_before - mrr_after ELSE 0 END) AS contraction_mrr,
        SUM(CASE WHEN event_type = 'churn'        THEN mrr_before ELSE 0 END)             AS churned_mrr
    FROM subscription_events GROUP BY month
)
SELECT
    m.month,
    ROUND(b.starting_mrr, 2) AS starting_mrr,
    ROUND(b.ending_mrr, 2)   AS ending_mrr,
    ROUND(100.0 * (b.starting_mrr + m.expansion_mrr + m.reactivation_mrr - m.contraction_mrr - m.churned_mrr)
          / NULLIF(b.starting_mrr, 0), 1) AS nrr_pct,
    ROUND(100.0 * (b.starting_mrr - m.contraction_mrr - m.churned_mrr)
          / NULLIF(b.starting_mrr, 0), 1) AS grr_pct
FROM movements m
JOIN mrr_by_month b USING (month)
WHERE b.starting_mrr IS NOT NULL
ORDER BY m.month;

-- -----------------------------------------------------------------------------
-- 4. Logo churn rate by month = customers churned / customers active at
--    the start of the month
-- -----------------------------------------------------------------------------
WITH active_flags AS (
    SELECT customer_id, month,
           CASE WHEN event_type = 'churn' THEN 0 ELSE 1 END AS is_active
    FROM subscription_events
),
starting_active AS (
    SELECT month, COUNT(*) AS active_customers
    FROM active_flags
    WHERE is_active = 1
    GROUP BY month
),
churn_counts AS (
    SELECT month, COUNT(*) AS churned_customers
    FROM subscription_events
    WHERE event_type = 'churn'
    GROUP BY month
)
SELECT
    s.month,
    s.active_customers,
    COALESCE(c.churned_customers, 0) AS churned_customers,
    ROUND(100.0 * COALESCE(c.churned_customers, 0) / s.active_customers, 2) AS logo_churn_pct
FROM starting_active s
LEFT JOIN churn_counts c USING (month)
ORDER BY s.month;

-- -----------------------------------------------------------------------------
-- 5. ARR by customer segment, latest month
-- -----------------------------------------------------------------------------
WITH latest_month AS (SELECT MAX(month) AS m FROM subscription_events),
running_state AS (
    SELECT
        customer_id, segment, month, event_type, mrr_after,
        ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY month DESC) AS rn
    FROM subscription_events
    WHERE month <= (SELECT m FROM latest_month)
)
SELECT
    segment,
    COUNT(DISTINCT customer_id) AS active_customers,
    ROUND(SUM(mrr_after), 2) AS mrr,
    ROUND(SUM(mrr_after) * 12, 2) AS arr
FROM running_state
WHERE rn = 1 AND event_type != 'churn'
GROUP BY segment
ORDER BY arr DESC;

-- -----------------------------------------------------------------------------
-- 6. Cohort MRR retention: % of month-0 MRR still present at month N, by
--    signup cohort (first 6 months shown)
-- -----------------------------------------------------------------------------
WITH cohorts AS (
    SELECT customer_id, month AS cohort_month, mrr_after AS start_mrr
    FROM subscription_events WHERE event_type = 'new'
),
customer_months AS (
    SELECT DISTINCT month FROM subscription_events
),
customer_mrr_timeline AS (
    SELECT customer_id, month,
           SUM(CASE WHEN event_type = 'churn' THEN -mrr_before ELSE mrr_after - mrr_before END)
               OVER (PARTITION BY customer_id ORDER BY month) AS running_mrr
    FROM subscription_events
)
SELECT
    c.cohort_month,
    CAST((STRFTIME('%Y', t.month || '-01') - STRFTIME('%Y', c.cohort_month || '-01')) * 12 +
         (STRFTIME('%m', t.month || '-01') - STRFTIME('%m', c.cohort_month || '-01')) AS INTEGER) AS months_since_signup,
    ROUND(100.0 * SUM(MAX(t.running_mrr, 0)) / SUM(c.start_mrr), 1) AS pct_mrr_retained
FROM cohorts c
JOIN customer_mrr_timeline t ON t.customer_id = c.customer_id
WHERE t.month >= c.cohort_month
GROUP BY c.cohort_month, months_since_signup
HAVING months_since_signup <= 6
ORDER BY c.cohort_month, months_since_signup;
