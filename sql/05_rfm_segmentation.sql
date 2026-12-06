-- RFM segmentation: score each customer 1–5 on Frequency and Monetary, use
-- Recency against the churn window, then map to a named segment.
--
-- Recency   = months since last order (checked against @churn_months)
-- Frequency = number of distinct orders (not order lines)
-- Monetary  = total sales
--
-- Reference date = the latest order date in the dataset (not real "today"),
-- so recency is measured relative to the data, not the calendar.
-- @churn_months comes from 00_churn_window.sql and is passed in as a parameter.

WITH ref AS (
    SELECT MAX(order_date) AS ref_date FROM orders
),

customer_rfm AS (
    SELECT
        o.customer_id,
        DATE_DIFF(r.ref_date, MAX(o.order_date), DAY)       AS recency_days,
        DATE_DIFF(r.ref_date, MAX(o.order_date), MONTH)     AS months_since_last_order,
        COUNT(DISTINCT o.order_id)                          AS frequency,
        ROUND(SUM(o.sales), 2)                              AS monetary
    FROM orders o
    CROSS JOIN ref r
    GROUP BY o.customer_id, r.ref_date
),

scored AS (
    SELECT
        *,
        -- customer_id breaks ties so scores are stable between runs
        NTILE(5) OVER (ORDER BY frequency ASC, customer_id)  AS f_score,
        NTILE(5) OVER (ORDER BY monetary ASC, customer_id)   AS m_score
    FROM customer_rfm
),

segmented AS (
    SELECT
        *,
        CASE
            WHEN months_since_last_order > @churn_months THEN 'Lost'      -- churned by our own definition
            WHEN months_since_last_order >= 1            THEN 'At Risk'   -- missed the latest month
            WHEN f_score >= 4 AND m_score >= 4           THEN 'Champions'
            WHEN f_score >= 4 OR m_score >= 4            THEN 'Loyal'
            ELSE 'Regular'
        END AS segment
    FROM scored
)

SELECT
    customer_id,
    recency_days,
    months_since_last_order,
    frequency,
    monetary,
    f_score,
    m_score,
    segment
FROM segmented
ORDER BY monetary DESC;
