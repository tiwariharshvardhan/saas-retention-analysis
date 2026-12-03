-- Implied churn rate by month.
--
-- A customer is "churned" if they have no order within @churn_months months
-- after their last purchase. @churn_months comes from 00_churn_window.sql
-- (ceil(median_repurchase_interval * 2)) and is passed in as a query parameter.
--
-- Active customers in a given month = placed at least one order in that month
-- OR placed an order within the last @churn_months months.
-- Churned customers = last order was more than @churn_months months ago
-- relative to the reporting month.

WITH last_order_per_customer AS (
    SELECT customer_id, MAX(order_date) AS last_order_date
    FROM orders
    GROUP BY customer_id
),

-- All months in the dataset range
months AS (
    SELECT DISTINCT DATE_TRUNC(order_date, MONTH) AS month_start
    FROM orders
),

customer_months AS (
    SELECT
        m.month_start,
        l.customer_id,
        -- calendar months between last order and reporting month
        DATE_DIFF(m.month_start, l.last_order_date, MONTH) AS months_since_last_order
    FROM months m
    CROSS JOIN last_order_per_customer l
    WHERE m.month_start >= DATE_TRUNC(l.last_order_date, MONTH)
),

monthly_status AS (
    SELECT
        month_start,
        customer_id,
        CASE WHEN months_since_last_order > @churn_months THEN 1 ELSE 0 END AS is_churned
    FROM customer_months
)

SELECT
    FORMAT_DATE('%Y-%m', month_start)                                    AS month,
    COUNT(DISTINCT customer_id)                                          AS total_customers,
    SUM(is_churned)                                                      AS churned_customers,
    ROUND(SUM(is_churned) * 100.0 / COUNT(DISTINCT customer_id), 1)     AS churn_rate_pct
FROM monthly_status
GROUP BY month
ORDER BY month;
