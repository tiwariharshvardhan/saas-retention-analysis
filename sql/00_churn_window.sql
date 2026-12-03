-- Churn window N = ceil(median repurchase interval × 2), in months.
--
-- Repurchase interval = months between a customer's consecutive order-months.
-- Only customers with more than one order-month contribute. If nobody has
-- repurchased, this returns no rows and the dashboard falls back to 3 months.

WITH order_months AS (
    SELECT DISTINCT customer_id, DATE_TRUNC(order_date, MONTH) AS order_month
    FROM orders
),

gaps AS (
    SELECT
        DATE_DIFF(
            order_month,
            LAG(order_month) OVER (PARTITION BY customer_id ORDER BY order_month),
            MONTH
        ) AS gap_months
    FROM order_months
)

SELECT CAST(CEIL(PERCENTILE_CONT(gap_months, 0.5) OVER () * 2) AS INT64) AS churn_months
FROM gaps
WHERE gap_months IS NOT NULL
LIMIT 1;
