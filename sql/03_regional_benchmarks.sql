-- Regional benchmarking: revenue, customers, orders, avg order value and
-- net revenue retention (NRR) by region.
--
-- NRR = revenue in the last 12 months from customers who bought in that region
-- in the 12 months before, divided by what those same customers spent in the
-- earlier 12 months. Above 100% = existing customers grew their spend.
-- Windows are relative to the latest order date in the dataset.

WITH ref AS (
    SELECT MAX(order_date) AS ref_date FROM orders
),

customer_periods AS (
    SELECT
        o.region,
        o.customer_id,
        SUM(IF(o.order_date >  DATE_SUB(r.ref_date, INTERVAL 24 MONTH)
           AND o.order_date <= DATE_SUB(r.ref_date, INTERVAL 12 MONTH), o.sales, 0)) AS prev_sales,
        SUM(IF(o.order_date >  DATE_SUB(r.ref_date, INTERVAL 12 MONTH), o.sales, 0)) AS curr_sales
    FROM orders o
    CROSS JOIN ref r
    GROUP BY o.region, o.customer_id
),

nrr AS (
    SELECT
        region,
        ROUND(SAFE_DIVIDE(SUM(IF(prev_sales > 0, curr_sales, 0)) * 100.0,
                          SUM(prev_sales)), 1)                               AS nrr_pct
    FROM customer_periods
    GROUP BY region
),

region_stats AS (
    SELECT
        region,
        COUNT(DISTINCT customer_id)                                        AS total_customers,
        COUNT(DISTINCT order_id)                                           AS total_orders,
        ROUND(SUM(sales), 2)                                               AS total_revenue,
        ROUND(SUM(sales) / COUNT(DISTINCT order_id), 2)                    AS avg_order_value
    FROM orders
    GROUP BY region
)

SELECT
    s.region,
    s.total_customers,
    n.nrr_pct,
    s.total_revenue,
    s.avg_order_value,
    s.total_orders
FROM region_stats s
JOIN nrr n ON n.region = s.region
ORDER BY s.total_revenue DESC;
