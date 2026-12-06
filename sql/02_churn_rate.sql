-- Implied churn rate by month.
--
-- For each month, look at every customer acquired by then (first order on or
-- before that month). A customer is "churned" in that month if their latest
-- order up to that month is more than @churn_months months earlier.
-- @churn_months comes from 00_churn_window.sql and is passed in as a parameter.
--
-- Only orders up to each month are used, so a customer who comes back later
-- still counts as churned during the gap.

WITH order_months AS (
    SELECT DISTINCT customer_id, DATE_TRUNC(order_date, MONTH) AS order_month
    FROM orders
),

months AS (
    SELECT DISTINCT order_month AS month_start
    FROM order_months
),

-- each customer's latest order month on or before each reporting month
last_seen AS (
    SELECT
        m.month_start,
        o.customer_id,
        MAX(o.order_month) AS last_order_month
    FROM months m
    JOIN order_months o ON o.order_month <= m.month_start
    GROUP BY m.month_start, o.customer_id
)

SELECT
    FORMAT_DATE('%Y-%m', month_start)                                              AS month,
    COUNT(*)                                                                       AS total_customers,
    COUNTIF(DATE_DIFF(month_start, last_order_month, MONTH) > @churn_months)       AS churned_customers,
    ROUND(COUNTIF(DATE_DIFF(month_start, last_order_month, MONTH) > @churn_months)
          * 100.0 / COUNT(*), 1)                                                   AS churn_rate_pct
FROM last_seen
GROUP BY month
ORDER BY month;
